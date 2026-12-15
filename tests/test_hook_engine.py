"""Synthetic, timed PT-BR comparison of the old and new editorial path."""
import unittest

from worker.editorial import select_contextual_clips
from worker.hooks import analyze_openings, evaluate_opening


def segment(start, end, text, step=.32):
    return {"start": start, "end": end, "text": text, "words": [
        {"start": start + i * step, "end": start + (i + 1) * step, "text": word}
        for i, word in enumerate(text.split())
    ]}


class HookEngineTests(unittest.TestCase):
    def test_prefix_does_not_use_words_that_finish_later(self):
        text = segment(0, 12, "Hoje eu descobri uma falha enorme no teste.", .55)
        windows = analyze_openings([text])[0]
        self.assertEqual(list(windows), ["1", "3", "5", "10"])
        self.assertNotIn("virada ou revelação", windows["1"]["sinais"])
        self.assertIn("virada ou revelação", windows["3"]["sinais"])

    def test_missing_word_timing_is_not_invented(self):
        raw = {"start": 0, "end": 80, "text": "Hoje eu descobri uma falha enorme."}
        windows = analyze_openings([raw])[0]
        self.assertTrue(all(v["status"] == "sem evidência suficiente" for v in windows.values()))
        self.assertEqual(evaluate_opening(windows, has_payoff=True), 0)

    def test_greeting_is_not_redeemed_by_later_word_cues(self):
        text = segment(0, 15, "Olá, pessoal! Tudo bem? Eu descobri uma falha enorme.")
        windows = analyze_openings([text])[0]
        self.assertIn("cumprimento", windows["3"]["sinais"])
        self.assertLess(evaluate_opening(windows, has_payoff=True), 0)

    def test_unanswered_question_does_not_get_a_bonus(self):
        text = segment(0, 10, "Por que seu vídeo trava sempre aqui?")
        windows = analyze_openings([text])[0]
        self.assertEqual(evaluate_opening(windows, has_payoff=False), 0)
        self.assertGreater(evaluate_opening(windows, has_payoff=True), 0)

    def test_quality_prefers_self_contained_source_opening(self):
        source = [
            segment(0, 12, "Olá, pessoal! Vamos conversar hoje sobre o teste."),
            segment(12, 40, "Eu descobri uma falha enorme no teste da escola."),
            segment(40, 78, "Finalmente saiu o resultado: a bateria estava solta."),
            segment(78, 90, "A turma trocou a bateria e o teste terminou."),
        ]
        old = select_contextual_clips(source, 90, target=90)[0]
        new = select_contextual_clips(source, 90, target=90, hook_engine=True)[0]
        self.assertEqual((old["start"], old["end"]), (0, 90))
        self.assertEqual((new["start"], new["end"]), (12, 90))
        self.assertNotIn("opening_analysis", old)
        self.assertGreater(new["opening_analysis"]["ranking_adjustment"], 0)
        self.assertIn("a bateria estava solta", new["text"])

    def test_keeps_requested_cardinality_without_overlap(self):
        source = [segment(i*80, (i+1)*80, "Hoje eu descobri uma falha no teste.") for i in range(10)]
        result = select_contextual_clips(source, 800, count=10, hook_engine=True)
        self.assertEqual([(c["start"], c["end"]) for c in result],
                         [(i*80, (i+1)*80) for i in range(10)])
