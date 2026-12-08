from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from worker.captions import (
    ANCHOR, LINE_BUDGET, caption_cues, _width,
    write_caption_ass, write_caption_srt,
)


def segment(text, start=0, step=.25):
    tokens = text.split()
    words = [{"text": t, "start": start + i * step, "end": start + (i + .85) * step}
             for i, t in enumerate(tokens)]
    return {"start": start, "end": words[-1]["end"], "text": text, "words": words}


def phrases(cues):
    return [" ".join(w.text for line in c.lines for w in line) for c in cues]


class PodcastCaptions(unittest.TestCase):
    def test_respects_pause_and_keeps_names_numbers_and_punctuation(self):
        text = "Falei com Maria Silva. Foram 27% dos testes, então seguimos."
        speech = segment(text, 11, .29)
        for w in speech["words"][4:]:
            w["start"] += 1
            w["end"] += 1
        speech["end"] += 1
        cues = caption_cues([speech], 10, 18)
        flat = phrases(cues)
        self.assertEqual(" ".join(flat), text)
        self.assertTrue(any(block.endswith("Maria Silva.") for block in flat))
        self.assertTrue(any(block.startswith("Foram 27%") for block in flat))
        self.assertEqual(cues[0].start_ms, 1000)
        self.assertGreater(cues[1].start_ms - cues[0].end_ms, 700)

    def test_total_output_is_nonoverlapping_and_relative_to_clip(self):
        x = segment("Agora eu consigo explicar melhor o que aconteceu.", 4.5, .28)
        y = segment("Sim, mas existe outro detalhe importante.", 5.9, .3)
        cues = caption_cues([y, x], 5.05, 6.79)
        self.assertTrue(cues)
        for cue in cues:
            self.assertTrue(0 <= cue.start_ms < cue.end_ms <= 1740)
        for previous, next_ in zip(cues, cues[1:]):
            self.assertLessEqual(previous.end_ms, next_.start_ms)
        self.assertNotIn("Agora", " ".join(phrases(cues)))

    def test_missing_word_timing_does_not_discard_measured_neighbors(self):
        speech = segment("A ONG fez 27% de economia, né?", 1.0, .31)
        speech["words"] = [item for item in speech["words"] if item["text"] not in ("fez", "né?")]
        cues = caption_cues([speech], 1.0, 4.0)
        words = {w.text: w for cue in cues for line in cue.lines for w in line}
        self.assertEqual(" ".join(phrases(cues)), speech["text"])
        self.assertTrue(words["27%"].precise)
        self.assertAlmostEqual(words["27%"].start, .93)
        self.assertFalse(words["fez"].precise)
        self.assertFalse(words["né?"].precise)

    def test_long_lines_overflow_guard_and_segment_fallback(self):
        text = "WWW " * 11 + "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
        speech = {"start": 2.0, "end": 13.0, "text": text}
        cues = caption_cues([speech], 2, 13)
        self.assertGreater(len(cues), 1)
        self.assertEqual("".join(phrases(cues)).replace(" ", ""), text.replace(" ", ""))
        for cue in cues:
            self.assertLessEqual(len(cue.lines), 2)
            for line in cue.lines:
                self.assertLessEqual(_width(" ".join(w.text for w in line)), LINE_BUDGET)
                self.assertTrue(all(not w.precise for w in line))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "captions.ass"
            write_caption_ass(cues, path, dynamic=True)
            self.assertNotIn(r"{\1c", path.read_text("utf-8-sig"))

    def test_emphasis_changes_color_only_on_measured_word(self):
        speech = segment("A marca vendeu 20% mais.", 3.0, .28)
        cues = caption_cues([speech], 3.0, 5.0)
        with tempfile.TemporaryDirectory() as tmp:
            ass, srt = Path(tmp) / "captions.ass", Path(tmp) / "captions.srt"
            self.assertTrue(write_caption_ass(cues, ass, dynamic=True))
            write_caption_srt(cues, srt)
            text = ass.read_text("utf-8-sig")
            events = [line for line in text.splitlines() if line.startswith("Dialogue")]
            highlight = [line for line in events if r"{\1c&H71E6FA&}" in line]
            self.assertEqual(len(highlight), 1)
            self.assertIn("0:00:00.84,0:00:01.08", highlight[0])
            self.assertIn(r"{\1c&H71E6FA&}20%{\1c&HFFFFFF&}", highlight[0])
            self.assertTrue(all(line.count(rf"\pos({ANCHOR[0]},{ANCHOR[1]})") == 1 for line in events))
            self.assertNotRegex(text, r"\\(?:fsc|move|fs\d|t\()")
            self.assertIn("00:00:00,000 -->", srt.read_text())
            self.assertIn("20%", srt.read_text())

    def test_neutralizes_markup_without_breaking_original_case(self):
        text = r"Fala da ONG <b>{\pos(0,0)}</b>"
        cues = caption_cues([segment(text)], 0, 10)
        with tempfile.TemporaryDirectory() as tmp:
            ass = Path(tmp) / "captions.ass"
            write_caption_ass(cues, ass)
            dumped = ass.read_text("utf-8-sig")
        self.assertIn("ONG", dumped)
        self.assertNotIn(r"\pos(0,0)", dumped)
        self.assertNotIn("<b>", dumped)

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg not available")
    def test_burned_caption_stays_above_mobile_controls(self):
        speech = segment("A gravação alcançou 27% de aumento em uma semana.", 0, .25)
        cues = caption_cues([speech], 0, 3)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "captions.ass"
            write_caption_ass(cues, path, dynamic=True)
            png = subprocess.run(
                ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=black:s=1080x1920:r=24:d=2",
                 "-ss", "0.8", "-vf", "ass=captions.ass,format=gray", "-frames:v", "1",
                 "-threads:v", "1", "-f", "rawvideo", "-"],
                cwd=tmp, check=True, capture_output=True, timeout=12,
            ).stdout
        self.assertEqual(len(png), 1080 * 1920)
        visible = [(index % 1080, index // 1080) for index, value in enumerate(png) if value > 80]
        self.assertTrue(visible)
        left, top = (min(c[i] for c in visible) for i in range(2))
        right, bottom = (max(c[i] for c in visible) for i in range(2))
        self.assertGreater(left, 95)
        self.assertLess(right, 910)
        self.assertGreater(top, 1340)
        self.assertLess(bottom, 1530)


if __name__ == "__main__":
    unittest.main()
