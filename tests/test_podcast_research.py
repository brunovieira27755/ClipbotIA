from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import parse_qs, urlparse

from worker.research import ResearchEngine, approved_topic, matching_cues


def commons_file(title, filename, *, license_name='CC BY 4.0',
                 license_url='https://creativecommons.org/licenses/by/4.0/',
                 author='Pessoa fotógrafa', width=1920, height=1080, description=''):
    return {
        'title': 'File:' + title,
        'imageinfo': [{
            'url': 'https://upload.wikimedia.org/wikipedia/commons/a/ab/' + filename,
            'descriptionurl': 'https://commons.wikimedia.org/wiki/File:' + filename,
            'height': height, 'width': width,
            'extmetadata': {
                'LicenseShortName': {'value': license_name},
                'LicenseUrl': {'value': license_url},
                'Artist': {'value': author},
                'ImageDescription': {'value': description},
            },
        }],
    }


class PodcastResearchTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.tmp_path = Path(folder)

    def test_research_never_sends_instruction_or_transcript_without_approved_topic(self):
        tmp_path = self.tmp_path
        def forbidden(url):
            raise AssertionError(f'unexpected request: {url}')

        research = ResearchEngine(tmp_path, fetch_json=forbidden)
        out = research.research(instruction='Cliente Interno', segments=[
            {'start': 4.0, 'end': 6.0, 'text': 'Pessoa Confidencial falou.'},
        ])
        assert research.calls == 0
        assert out['queries'] == out['cues'] == out['assets'] == []
        assert out['warnings']


    def test_approval_preserves_full_topic_and_finds_only_local_exact_cues(self):
        tmp_path = self.tmp_path
        target = 'São João da Boa Vista no interior de São Paulo'
        queries = []

        def fake(url):
            queries.append(parse_qs(urlparse(url).query)['gsrsearch'][0])
            return {'query': {'pages': []}}

        research = ResearchEngine(tmp_path, fetch_json=fake)
        research.min_gap = 0
        out = research.research('Texto privado', [
            {'start': 2.0, 'end': 4.0, 'text': 'Não é São João do Rio.'},
            {'start': 5.5, 'end': 7.0, 'text': 'Quero visitar Sao Joao da Boa'},
            {'start': 7.2, 'end': 10.0, 'text': 'Vista no interior de Sao Paulo com Pessoa Confidencial.'},
        ], topic=target)
        assert queries == [target, target]
        assert [(x['start'], x['end']) for x in out['cues']] == [(5.5, 10.0)]
        assert 'Pessoa Confidencial' in out['cues'][0]['text']
        assert not out['images_inserted']


    def test_rejects_malformed_topic_and_cues(self):
        assert approved_topic('x' * 181) == ''
        assert approved_topic('crase\nsegunda linha') == ''
        assert approved_topic('{nome}') == ''
        assert matching_cues([{'start': 1, 'end': float('nan'), 'text': 'Rio'}], 'Rio') == []
        assert matching_cues([{'start': 1, 'end': 2, 'text': 'Riozinho'}], 'Rio') == []
        assert matching_cues([
            {'start': 1, 'end': 2, 'text': 'Rio de'},
            {'start': 7, 'end': 8, 'text': 'Janeiro'},
        ], 'Rio de Janeiro') == []


    def test_assets_keep_credits_and_uncertain_media_never_auto_place(self):
        tmp_path = self.tmp_path
        entries = [
            commons_file('Uma paisagem genérica.webm', 'paisagem.webm', width=1080, height=1920),
            commons_file('Ponte Rio Niterói.jpg', 'ponte.jpg', description='Vista da ponte Rio Niterói'),
            commons_file('Ponte Rio Niterói curta.ogv', 'curta.ogv', license_name='CC BY-NC 4.0'),
            commons_file('Ponte Rio Niterói equipe.jpg', 'equipe.jpg', author='unknown'),
            commons_file('Ponte Rio Niterói falsa.jpg', 'falsa.jpg',
                         license_url='https://creativecommons.org/licenses/by-nc/4.0/'),
        ]
        engine = ResearchEngine(tmp_path, fetch_json=lambda _: {'query': {'pages': entries}})
        assets, _ = engine.search_assets('Ponte Rio Niterói')
        assert assets[0]['title'] == 'Ponte Rio Niterói.jpg'
        assert assets[0]['license_status'] == 'metadata_present'
        assert assets[0]['author'] == 'Pessoa fotógrafa'
        assert assets[0]['page_url'].endswith('/wiki/File:ponte.jpg')
        assert assets[0]['usage'] == 'unverified_match'  # never treated as proof
        assert assets[1]['kind'] == 'video'
        assert assets[1]['potential_crop_height'] == 1920
        assert assets[1]['usage'] == 'illustration_only'
        assert {a['license_status'] for a in assets[2:]} == {'uncertain'}
        assert all(a['requires_review'] and not a['automatic_placement'] for a in assets)


    def test_provider_error_does_not_expose_content_or_block_podcast(self):
        tmp_path = self.tmp_path
        def unavailable(url):
            raise OSError(url)

        research = ResearchEngine(tmp_path, fetch_json=unavailable)
        research.min_gap = 0
        out = research.research(topic='Ponte Rio Niterói')
        assert not out['assets'] and not out['images_inserted']
        assert len(out['warnings']) == 2
        assert all('http' not in w and 'Ponte' not in w for w in out['warnings'])


    def test_cue_uses_word_time_instead_of_start_of_long_turn(self):
        seg = {'start': 1.0, 'end': 9.0, 'text': 'Veja a Ponte Rio-Niterói.', 'words': [
            {'start': 1.0, 'end': 2.0, 'text': 'Veja'},
            {'start': 2.1, 'end': 2.3, 'text': 'a'},
            {'start': 4.6, 'end': 4.9, 'text': 'Ponte'},
            {'start': 5.0, 'end': 5.9, 'text': 'Rio-Niterói.'},
        ]}
        cue = matching_cues([seg], 'Ponte Rio Niteroi')[0]
        assert (cue['start'], cue['end'], cue['timing']) == (4.6, 5.9, 'word')
        seg['words'][2]['text'] = 'não consta'
        cue = matching_cues([seg], 'Ponte Rio Niteroi')[0]
        assert (cue['start'], cue['end'], cue['timing']) == (1.0, 9.0, 'segment')


class LocalTopicTests(unittest.TestCase):
    def test_private_mention_detected_at_measured_word_inside_clip(self):
        from worker.research import local_topics
        phrase=[{"start":0.0,"end":5.0,"text":"Hoje falei sobre Aurora Solar.",
                 "words":[{"text":text,"start":a,"end":b} for text,a,b in
                          [("Hoje",0.0,0.4),("falei",0.5,1.0),("sobre",1.2,1.4),
                           ("Aurora",3.0,3.3),("Solar.",3.4,3.8)]]}]
        matches=local_topics(phrase,0,5)
        self.assertEqual([(r["topic"],r["start"],r["end"]) for r in matches],[("Aurora Solar",3.0,3.8)])
        self.assertEqual(local_topics(phrase,6,10),[])
