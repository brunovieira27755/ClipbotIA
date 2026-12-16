"""Offline tests use the real worker entrypoint and simulated model/storage."""
import copy
import importlib
import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from worker import editorial, gpt_editorial_director as director, studio

_TEST_ENV = {
    'RABBIT_EDITORIAL_V2_ENABLED':'1', 'RABBIT_GPT_ENABLED':'1',
    'SUPABASE_URL':'https://example.invalid', 'SUPABASE_SERVICE_ROLE_KEY':'fixture-only',
    'OPENAI_API_KEY':'fixture-only', 'RABBIT_INFINITEPAY_STUDIO_ENABLED':'0',
}
with patch.dict(os.environ, _TEST_ENV):
    runner = importlib.import_module('worker.runner')


def speech_fixture(offset=0):
    segments = [{'start':offset+i*2,'end':offset+i*2+1.9,
                 'text':f'O visitante contou outro detalhe {i}.'} for i in range(45)]
    segments[2]['text']='Eu entrei na casa para acalmar a discussão.'
    segments[34]['text']='Descobri que o motivo da briga era o jogo.'
    segments[43]['text']='No final os dois pediram desculpas.'
    return segments


def options_fixture(rows=None, duration=90, count=1):
    rows = speech_fixture() if rows is None else rows
    alternatives = []
    clips = editorial.select_contextual_clips(rows, duration, count, 80,
                                               continuous_alternatives=alternatives)
    return {'clips':clips,'segments':rows,'instruction':'Priorize a história completa.'},alternatives


def answer(payload, variant=1):
    answers=[]
    for candidate in payload['candidatos']:
        chosen=candidate['variantes'][min(variant,len(candidate['variantes'])-1)]
        a, z = chosen['abertura_id'], chosen['ultima_fala_id']
        answers.append({'candidato_id':candidate['id'],'variante_id':chosen['id'],
                  'abertura_id':a,'virada_id':z,'desfecho_id':z,'proteger_ids':[z],
                  'acao':'escolher_continuo','promessa':'Como a situação acabou?',
                  'motivo':'Preserva a abertura completa e o desfecho mostrado.', 'revisar':False})
    return {'versao':2,'catalogo_id':payload['catalogo_id'],'escolhas':answers}


class StudioDirectionV2(unittest.TestCase):
    @patch.dict(os.environ, _TEST_ENV | {'OPENAI_API_KEY':''})
    def test_local_direction_improves_clear_boundary_without_inference(self):
        rows = [{'start':0.,'end':2.,'text':'Isso aí.'},
                {'start':2.,'end':9.,'text':'Vamos testar o que aconteceu.'},
                {'start':73.,'end':80.,'text':'No final deu certo.'}]
        baseline = {'start':0.,'end':80.,'score':40,'reason':'Base'}
        preferred = {'start':2.,'end':80.,'score':39,'reason':'Alternativa'}
        plan = {'clips':[baseline],'segments':rows}
        with patch.object(director,'query_openai') as model:
            result = director.apply_local_direction(plan,[[baseline,preferred]],80)
            model.assert_not_called()
        self.assertEqual(result['clips'][0]['start'],2.)
        self.assertEqual(result['clips'][0]['end'],80.)
        self.assertEqual(result['gpt_editorial']['status'],'local')
        rows[0]['text']='Isso explica por que o começo foi importante?'
        self.assertEqual(director.apply_local_direction(plan,[[baseline,preferred]],80)['clips'],[baseline])

    @patch.dict(os.environ, _TEST_ENV)
    def test_preserves_broll_and_whole_video_controls(self):
        self.assertFalse(director.continuous_layout_enabled({'layout':'broll'}))
        self.assertFalse(director.continuous_layout_enabled({'layout':'solo','keep_whole':True}))
        self.assertTrue(director.continuous_layout_enabled({'layout':'solo'}))

    def test_late_payoff_in_sample_even_when_first_24_are_irrelevant(self):
        plan, opts = options_fixture()
        payload, _ = director.make_continuous_catalog(plan,opts,90)
        sample = payload['candidatos'][0]['falas']
        self.assertLessEqual(len(sample),24)
        self.assertGreater(len(payload['candidatos'][0]['variantes']),1)
        self.assertIn('No final os dois pediram desculpas.',[s['texto'] for s in sample if s['id'] >= 24])
        self.assertTrue(any((s['lacuna_antes'] or 0)>0 for s in sample))
        self.assertNotIn('start',json.dumps(payload))
        self.assertNotIn('end"',json.dumps(payload))

    @patch.dict(os.environ, _TEST_ENV)
    def test_catalog_changes_window_not_cardinality_or_source_transcription(self):
        plan, opts = options_fixture()
        original = copy.deepcopy(plan)
        calls = []
        def transport(body):
            calls.append(body)
            return {'output':[{'content':[{'type':'output_text','text':
                      json.dumps(answer(json.loads(body['input'])))}]}]}
        result = director.apply_continuous_to_plan(plan,opts,90,transport)
        self.assertEqual(plan, original)
        self.assertEqual(result['gpt_editorial'], {'status':'applied','version':2})
        self.assertEqual(len(result['clips']),1)
        self.assertEqual(result['clips'][0]['start'],opts[0][1]['start'])
        self.assertNotEqual(result['clips'][0]['start'],original['clips'][0]['start'])
        self.assertEqual(len(calls),1)
        self.assertFalse(calls[0]['store'])
        self.assertTrue(calls[0]['text']['format']['strict'])
        self.assertEqual(calls[0]['text']['format']['name'],'clipbot_editorial_v2')

    @patch.dict(os.environ, _TEST_ENV)
    def test_model_errors_retain_exact_local_batch(self):
        plan, opts = options_fixture()
        mutations = [
            lambda x: x.update(catalogo_id='stale'),
            lambda x: x['escolhas'][0].update(acao='inserir_arquivo'),
            lambda x: x['escolhas'][0].update(start=1),
            lambda x: x['escolhas'][0].update(variante_id=True),
            lambda x: x['escolhas'][0].update(desfecho_id=999),
            lambda x: x['escolhas'][0].update(proteger_ids=[]),
            lambda x: x['escolhas'][0].update(abertura_id=999),
            lambda x: x['escolhas'][0].update(virada_id=-1),
        ]
        for mutate in mutations:
            def invalid(payload, **kwargs):
                out=answer(payload); mutate(out); return out
            with self.subTest(mutation=mutate), patch.object(director,'query_openai',side_effect=invalid):
                result=director.apply_continuous_to_plan(plan,opts,90)
                self.assertEqual(result['clips'],plan['clips'])
                self.assertEqual(result['gpt_editorial']['status'],'fallback_local')
        with patch.object(director,'query_openai',side_effect=RuntimeError('transcrição privada')):
            result=director.apply_continuous_to_plan(plan,opts,90)
            self.assertEqual(result['clips'],plan['clips'])
            self.assertNotIn('transcrição privada',str(result['gpt_editorial']))

    @patch.dict(os.environ, _TEST_ENV)
    def test_inconclusive_story_uses_local_not_selected_alternative(self):
        plan, opts = options_fixture()
        def inconclusive(payload, **kwargs):
            out=answer(payload)
            out['escolhas'][0].update(revisar=True,virada_id=-1,desfecho_id=-1,proteger_ids=[])
            return out
        with patch.object(director,'query_openai',side_effect=inconclusive):
            result=director.apply_continuous_to_plan(plan,opts,90)
        self.assertEqual(result['gpt_editorial']['status'],'fallback_local')
        self.assertEqual(result['clips'][0]['start'],plan['clips'][0]['start'])
        self.assertIn('revisão',result['clips'][0]['gpt_editorial_note']['reason'])

    @patch.dict(os.environ, _TEST_ENV | {'RABBIT_EDITORIAL_V2_ENABLED':'0'})
    def test_disabled_has_no_call_or_mutation(self):
        plan, opts = options_fixture()
        with patch.object(director,'query_openai') as mock:
            self.assertIs(director.apply_continuous_to_plan(plan,opts,90),plan)
            mock.assert_not_called()

    @patch.dict(os.environ, _TEST_ENV)
    def test_ten_distinct_candidates_allow_one_choice_each(self):
        rows = [s for i in range(10) for s in speech_fixture(i * 120)]
        plan, opts = options_fixture(rows,1200,10)
        with patch.object(director,'query_openai',side_effect=lambda payload,**k:answer(payload)):
            final=director.apply_continuous_to_plan(plan,opts,1200)['clips']
        self.assertEqual(len(final),10)
        self.assertTrue(all(a['end']<=b['start'] for a,b in zip(final,final[1:])))

    @patch.dict(os.environ, _TEST_ENV)
    def test_review_and_resume_render_the_same_window_and_effective_caption(self):
        job = {'id':'j','project_id':'p','user_id':'u','requested_clips':1}
        settings = {'review_first':True,'layout':'smart_face','caption':'adaptive',
                    'focus':'podcast','instruction':'Conte a história inteira'}
        stored = {}
        calls = []
        mode = ['clean']
        def store(table, params):
            if table=='projects':
                self.assertEqual(params['user_id'],'eq.u')
                return [{'source_path':'u/p/video.mp4','studio_settings':settings}]
            if table=='studio_edit_plans':
                self.assertEqual((params['user_id'],params['job_id']),('eq.u','eq.j'))
                return [stored['approved']] if 'approved' in stored else []
            if table=='video_outputs':
                return [{'editorial_feedback':{'next_caption':mode[0]}}]
            self.fail(table)
        def rpc(name, args):
            calls.append(name)
            if name=='studio_hold_for_review':
                stored['plan']=args
            if name=='studio_resume_plan':
                return True
            if name=='complete_editorial_job':
                start, end = stored['approved']['approved'][0]['start'],stored['approved']['approved'][0]['end']
                self.assertEqual(args['p_outputs'][0]['duration_seconds'],round(end-start,3))
                return {'status':'completed'}
        def render(source, lower, audio, out, clip, segments, settings, meta, method, research):
            self.assertEqual(method,'applied')
            self.assertEqual(settings['caption'],'clean')
            self.assertEqual(clip,stored['approved']['approved'][0])
            self.assertEqual(segments,stored['plan']['p_segments'])
            Path(out).write_bytes(b'fixture')
            return {'caption_mode':settings['caption']}
        with (patch.object(runner,'table',side_effect=store), patch.object(runner,'rpc',side_effect=rpc),
               patch.object(runner,'download_storage'), patch.object(runner,'duration',return_value=90),
               patch.object(runner,'update',return_value=[{}]), patch.object(runner,'request'),
               patch.object(editorial,'transcribe',return_value=speech_fixture()) as transcribe,
               patch.object(director,'query_openai',side_effect=lambda p,**k:answer(p)) as model,
               patch.object(studio,'probe_source',return_value={}), patch.object(studio,'render',side_effect=render) as dst):
            runner.process(job)
            candidates = stored['plan']['p_candidates']
            self.assertEqual(candidates[0]['caption_resolved'],'clean')
            self.assertEqual(candidates[0]['gpt_editorial_note']['direction_version'],2)
            dst.assert_not_called()
            mode[0]='dynamic'  # Later feedback must not change the approved plan.
            stored['approved']={'approved':candidates,'transcript':stored['plan']['p_segments']}
            runner.process(job)
            dst.assert_called_once()
            model.assert_called_once()
            transcribe.assert_called_once()
        self.assertEqual(calls,['reserve_job_minutes','studio_hold_for_review',
                                'studio_resume_plan','complete_editorial_job'])


if __name__=='__main__':
    unittest.main()
