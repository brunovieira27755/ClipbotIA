from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from worker.ai_visual_editor import plan_visual_actions, write_highlight_ass
from worker.editorial import select_contextual_clips
from worker.titles import (complete_quotes, generate_title, make_title_ass,
                           quote_passages)


def seg(start, end, text):
    return {"start": start, "end": end, "text": text}


class CompleteTitleTests(unittest.TestCase):
    def test_fragments_are_not_titles_or_highlight_cards(self):
        fragments = (
            "e eu acho que ela foi uma pessoa muito",
            "MAS SE ELE FICAR TAMBÉM NO CANTO",
            "Mas se ele ficar também no canto.",
            "A nossa conversa foi muito.",
            "Uma frase independente pode ter tantas palavras que passa do tamanho máximo e não deve ser truncada.",
        )
        for text in fragments:
            with self.subTest(text=text):
                self.assertEqual(generate_title(text), "")
                self.assertFalse(any(a["type"]=="speech_highlight" for a in plan_visual_actions(
                    {"start":0,"end":12},[seg(1,4,text)],1920,1080)))

    def test_adjacent_segments_can_form_one_exact_quote(self):
        speech = [seg(1,2.4,"Descobri que a câmera"),seg(2.5,4.2,"estava desligada.")]
        groups = list(quote_passages(speech,0,5))
        self.assertEqual(groups,[(1,4.2,"Descobri que a câmera estava desligada.")])
        quote = list(complete_quotes(groups[0][2]))[0]
        self.assertEqual(generate_title(quote),"DESCOBRI QUE A CÂMERA ESTAVA DESLIGADA")
        action, = plan_visual_actions({"start":0,"end":8},speech,1920,1080)
        self.assertEqual(action["text"],quote)
        self.assertEqual(action["start"],1)
        separated = [speech[0],seg(3.4,4.6,"estava desligada.")]
        self.assertEqual(len(list(quote_passages(separated,0,5))),2)
        self.assertEqual(list(quote_passages(speech,0,3)),[(1,2.4,"Descobri que a câmera")])

    def test_only_opening_title_red_and_visible_from_zero(self):
        with tempfile.TemporaryDirectory() as folder:
            title = Path(folder)/"title.ass"
            highlight = Path(folder)/"highlight.ass"
            make_title_ass("Descobri que a câmera estava desligada.",3,title)
            write_highlight_ass([{"type":"speech_highlight","text":"Descobri que a câmera estava desligada.","start":3,"end":6}],highlight)
            self.assertIn("&H006B70FF",title.read_text("utf-8-sig"))
            self.assertIn("Dialogue: 0,0:00:00.00,0:00:03.00",title.read_text("utf-8-sig"))
            self.assertIn("&H0000FFFF",highlight.read_text("utf-8-sig"))
            self.assertNotIn("&H006B70FF",highlight.read_text("utf-8-sig"))

    def test_long_wide_title_scales_without_cutting_words(self):
        with tempfile.TemporaryDirectory() as folder:
            title = Path(folder)/"title.ass"
            make_title_ass("O público descobriu como o novo treinamento funcionou",3,title)
            styles = title.read_text("utf-8-sig")
            size = int(styles.split("Style: Headline,DejaVu Sans,")[1].split(",")[0])
            self.assertLess(size,36)
            self.assertIn("FUNCIONOU",styles)
            self.assertIn(r"\N",styles)

    def test_prefers_topic_to_seven_second_greeting(self):
        speech = [seg(0,6.9,"Olá pessoal, sejam todos bem-vindos ao episódio de hoje."),
                  seg(7,18,"Descobri que a câmera estava desligada."),seg(18.1,38,"Gravei de novo toda a entrevista."),
                  seg(38.1,63,"O público acompanhou a conversa."),seg(63.1,87,"No fim a entrevista deu certo.")]
        cut, = select_contextual_clips(speech,87)
        self.assertEqual((cut["start"],cut["end"]),(7,87))

    def test_skips_empty_repetition_but_keeps_first_topic_sentence(self):
        speech = [seg(0,3.08,"Nada, nada"),seg(3.08,3.48,"mesmo."),
                  seg(4.18,6.38,"Eu tava na merda, na merda, mas profundo, eu"),
                  seg(6.39,18,"não via como sair daquela fase."),seg(18.1,38,"Pedi ajuda a um amigo."),
                  seg(38.1,63,"O apoio dele fez a diferença."),seg(63.1,87,"No final a situação melhorou.")]
        cut, = select_contextual_clips(speech,87)
        self.assertEqual((cut["start"],cut["end"]),(4.18,87))
        self.assertTrue(cut["text"].startswith("Eu tava na merda"))
        self.assertIn("não via como sair daquela fase",cut["text"])
        # Even with model ranking, the same valid ending cannot be proposed
        # with the already recognized empty prefix.
        with patch("worker.editorial._gpt_enabled", return_value=True), \
             patch("worker.editorial._ranked_windows", side_effect=lambda items: sorted(items,key=lambda item:item["start"])):
            ranked, = select_contextual_clips(speech,87,use_gpt=True)
        self.assertEqual((ranked["start"],ranked["end"]),(4.18,87))

    def test_does_not_skip_short_reaction_if_next_line_depends_on_it(self):
        speech = [seg(0,2,"Nada mesmo."),seg(2.1,18,"Eu estava nisso desde o começo."),
                  seg(18.1,38,"Depois voltei para casa."),seg(38.1,63,"A minha família ouviu a história."),
                  seg(63.1,80,"No fim a situação melhorou.")]
        cut, = select_contextual_clips(speech,80)
        self.assertEqual(cut["start"],0)

    def test_keeps_interview_question_needed_for_answer(self):
        speech = [seg(0,6.9,"Como você descobriu que a câmera estava desligada?"),
                  seg(7,18,"Descobri isso quando fui abrir o arquivo."),seg(18.1,38,"Gravei de novo toda a entrevista."),
                  seg(38.1,63,"O público acompanhou a conversa."),seg(63.1,87,"No fim a entrevista deu certo.")]
        cut, = select_contextual_clips(speech,87)
        self.assertEqual(cut["start"],0)
