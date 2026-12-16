"""Caption export regressions for the opt-in test pipeline; no customer media."""
import re
import tempfile
import unittest
from pathlib import Path

from worker.captions import portrait_cues, write_portrait_caption_ass
from worker.editorial import write_srt


def _row(a, b, words):
    return {"start": a, "end": b, "text": " ".join(x[2] for x in words),
            "words": [{"start": i, "end": j, "text": token} for i, j, token in words]}


def _millis(stamp):
    h, m, s, ms = map(int, re.split(r"[:,.]", stamp))
    return h * 3600000 + m * 60000 + s * 1000 + (ms * 10 if "." in stamp else ms)


class EditorialCaptionTests(unittest.TestCase):
    def test_keep_negation_joined_when_chunk_is_already_long(self):
        tokens = "Aí o cara falou sério não é possível mesmo".split()
        words = [(10 + i * .32, 10 + i * .32 + .29, w) for i, w in enumerate(tokens)]
        cues = portrait_cues([_row(10, 14, words)], 10, 14, editorial=True)
        self.assertTrue(any("não é possível" in line for cue in cues for line in cue["lines"]))
        self.assertEqual([cue["text"] for cue in cues], ["Aí o cara falou sério", "não é possível mesmo"])
        self.assertTrue(all(len(cue["lines"]) <= 2 for cue in cues))
        self.assertEqual(" ".join(cue["text"] for cue in cues), " ".join(tokens))

    def test_reveal_matches_a_measured_onset_not_an_estimate(self):
        row = _row(7, 9, [(7.003, 7.12, "A"), (7.13, 7.38, "briga"),
                          (7.45, 7.72, "foi"), (7.73, 7.81, "por"),
                          (7.835, 8.30, "truco.")])
        cues = portrait_cues([row], 7, 9, editorial=True, reveal_times=(7.835, 7.66))
        self.assertEqual([cue["text"] for cue in cues], ["A briga foi por", "truco."])
        self.assertAlmostEqual(cues[1]["start"], 7.84)
        self.assertLessEqual(cues[0]["end"], cues[1]["start"])

    def test_export_formats_share_identical_text_and_quantized_boundaries(self):
        pieces = [_row(7, 8, [(7.003, 7.42, "Não"), (7.421, 7.52, "é"),
                               (7.524, 7.876, "possível!")]),
                  _row(8, 10, [(8.177, 9.012, "Acabou."), (9.014, 9.018, "Ah.")])]
        cues = portrait_cues(pieces, 7, 10, editorial=True)
        self.assertTrue(cues)
        with tempfile.TemporaryDirectory() as tmp:
            ass, srt = Path(tmp) / "caption.ass", Path(tmp) / "caption.srt"
            self.assertTrue(write_portrait_caption_ass(cues, 7, 10, ass))
            write_srt(cues, 7, 10, srt)
            ass_rows = [row.split(",", 9) for row in ass.read_text("utf-8-sig").splitlines()
                        if row.startswith("Dialogue:")]
            srt_blocks = [block.splitlines() for block in srt.read_text().strip().split("\n\n")]
            self.assertEqual(len(ass_rows), len(srt_blocks))
            for ass_row, srt_block in zip(ass_rows, srt_blocks):
                self.assertEqual(list(map(_millis, ass_row[1:3])),
                                 list(map(_millis, srt_block[1].split(" --> "))))
                self.assertEqual(ass_row[9].split(r"\N"), srt_block[2:])

class TestCaptionConfidence(unittest.TestCase):
    def test_low_confidence_is_flagged_at_cut_time_without_changing_any_words(self):
        from worker.captions import transcription_review_times
        words = [{"start": 10.2, "confidence": 0.31, "text": "Truco"},
                 {"start": 10.3, "confidence": 0.52, "text": "não"},
                 {"start": 11.6, "confidence": 0.20, "text": "8"},
                 {"start": 12.1, "confidence": None, "text": "em"},
                 {"start": 16.1, "confidence": 0.09, "text": "nome"}]
        self.assertEqual(transcription_review_times([{"words":words}], 10, 15), [0,1])
        self.assertEqual(words[0]["text"], "Truco")
