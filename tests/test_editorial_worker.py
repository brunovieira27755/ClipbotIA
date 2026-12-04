"""Unit tests for editorial selection without external credentials, video or Whisper downloads."""
import json
import os
import subprocess
import unittest
from urllib.error import HTTPError
from worker.editorial import (select_contextual_clips, write_srt, rank_with_gpt, render_clip,
                              validate_rendered_clip, _CAPTION_LINE_LIMIT, _caption_width)
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch

class EditorialTests(unittest.TestCase):
    def setUp(self):
        self.segments = [
            {"start":0,"end":7,"text":"Vamos falar sobre o que aconteceu hoje."},
            {"start":7,"end":15,"text":"Eu fui lá porque precisava resolver isso."},
            {"start":15,"end":25,"text":"Mas aconteceu uma virada inesperada!"},
            {"start":25,"end":35,"text":"Então esperamos a resposta da equipe."},
            {"start":35,"end":45,"text":"E finalmente descobri a verdade."},
            {"start":45,"end":58,"text":"O resultado foi incrível, agora está tudo explicado."},
            {"start":59,"end":72,"text":"Um segundo assunto sem relação ao anterior."},
            {"start":72,"end":87,"text":"E esse segundo assunto também terminou."}
        ]
    def test_contextual_boundaries_and_non_overlap(self):
        result=select_contextual_clips(self.segments,90,2,30)
        self.assertTrue(result)
        self.assertLessEqual(len(result),2)
        for c in result:
            self.assertTrue(0<=c["start"]<c["end"]<=90)
            self.assertGreaterEqual(c["end"]-c["start"],70)
            self.assertLessEqual(c["end"]-c["start"],90)
            self.assertNotIn("random",c["reason"])
        for a,b in zip(result,result[1:]):
            self.assertLessEqual(a["end"],b["start"]+0.01)
    def test_missing_speech_not_random_cut(self):
        with self.assertRaises(RuntimeError):
            select_contextual_clips([],80,1,60)
    def test_short_speech_is_not_padded_to_70s(self):
        short=[{"start":0,"end":13,"text":"Por que isso aconteceu?"},
               {"start":13,"end":32,"text":"Porque tivemos um atraso e resolvemos."}]
        with self.assertRaisesRegex(RuntimeError,"70"):
            select_contextual_clips(short,300,3,80)
    def test_topic_switch_is_not_merged_for_duration(self):
        a=[{"start":float(i*10),"end":float(i*10+9),
             "text":"Mudando de assunto, um novo tema." if i==4 else
             "Explicamos a situação e chegamos a uma conclusão."} for i in range(9)]
        with self.assertRaises(RuntimeError):
            select_contextual_clips(a,90,2,80)
    def test_srt_is_relative_to_clip(self):
        with TemporaryDirectory() as d:
            p=Path(d)/"cap.srt"
            write_srt(self.segments,10,40,p)
            content=p.read_text(encoding="utf-8")
            self.assertIn("-->",content)
            self.assertIn("00:00:",content)
    def test_gpt_disabled_preserves_baseline_without_remote(self):
        baseline = select_contextual_clips(self.segments, 90, 1, 80)
        with patch.dict("os.environ", {"RABBIT_GPT_ENABLED": "0", "OPENAI_API_KEY": "test-key"}), \
                patch("worker.editorial.urlopen") as remote:
            self.assertEqual(select_contextual_clips(self.segments, 90, 1, 80, use_gpt=True), baseline)
            self.assertEqual(rank_with_gpt(baseline, self.segments), baseline)
            remote.assert_not_called()

    @staticmethod
    def passages(count):
        return [
            {"start": i * 120, "end": i * 120 + 80,
             "text": "Começo identificável. " + "História extensa. " * 175 + f"Final da história {i}."}
            for i in range(count)
        ]

    def test_model_can_select_a_different_passage_when_one_clip_is_requested(self):
        passages = self.passages(12)
        with patch.dict("os.environ", {"RABBIT_GPT_ENABLED": "1", "OPENAI_API_KEY": "test-key"}), \
                patch("worker.editorial._query_gpt", return_value=[1, 0, 2, 3, 4, 5, 6, 7]) as rank:
            result = select_contextual_clips(passages, 1500, 1, 80, use_gpt=True)
        baseline = select_contextual_clips(passages, 1500, 1, 80)
        self.assertEqual([c["start"] for c in baseline], [0])
        self.assertEqual([c["start"] for c in result], [120])
        rank.assert_called_once()
        payload = rank.call_args.args[0]["candidates"]
        self.assertEqual(len(payload), 8)
        self.assertEqual(len({c["start"] for c in payload}), 8)
        self.assertTrue(all(len(c["text"]) <= 1600 for c in payload))
        self.assertTrue(payload[1]["text"].startswith("Começo identificável."))
        self.assertTrue(payload[1]["text"].endswith("Final da história 1."))

    def test_shortlist_excludes_near_identical_windows_and_keeps_two_outputs(self):
        passages = [
            {"start": 40 * i, "end": 40 * (i + 1), "text": "Narramos a mesma sequência."}
            for i in range(4)
        ]
        # If the bridge [40,120] ranks first, selecting it would block both
        # baseline windows [0,80] and [80,160].
        with patch.dict("os.environ", {"RABBIT_GPT_ENABLED": "1", "OPENAI_API_KEY": "test-key"}), \
                patch("worker.editorial._query_gpt", return_value=[2, 0, 1]) as rank:
            result = select_contextual_clips(passages, 160, 2, 80, use_gpt=True)
        self.assertEqual([c["start"] for c in rank.call_args.args[0]["candidates"]], [0, 80, 40])
        self.assertEqual([(c["start"], c["end"]) for c in result], [(0, 80), (80, 160)])

        # Lots of highly overlapping starts should not hide the other passage.
        dense = [{"start": i, "end": i + 80, "text": "Uma história completa."} for i in range(10)]
        dense += [{"start": 150, "end": 230, "text": "Outra história completa."}]
        with patch.dict("os.environ", {"RABBIT_GPT_ENABLED": "1", "OPENAI_API_KEY": "test-key"}), \
                patch("worker.editorial._query_gpt", return_value=[1, 0]) as rank:
            result = select_contextual_clips(dense, 250, 1, 80, use_gpt=True)
        self.assertEqual([c["start"] for c in rank.call_args.args[0]["candidates"]], [0, 150])
        self.assertEqual(result[0]["start"], 150)

    def test_invalid_model_order_and_unavailable_service_fall_back(self):
        passages = self.passages(3)
        baseline = select_contextual_clips(passages, 400, 2, 80)
        with patch.dict("os.environ", {"RABBIT_GPT_ENABLED": "1", "OPENAI_API_KEY": "test-key"}):
            for ranking in (None, [0, 0, 2], [True, 0, 2], [0, 1, 3], [0, 1]):
                with self.subTest(ranking=ranking), patch("worker.editorial._query_gpt", return_value=ranking):
                    self.assertEqual(select_contextual_clips(passages, 400, 2, 80, use_gpt=True), baseline)
            unavailable = HTTPError("https://api.openai.com/v1/responses", 503, "Indisponível", {}, None)
            with patch("worker.editorial.urlopen", side_effect=unavailable):
                self.assertEqual(select_contextual_clips(passages, 400, 2, 80, use_gpt=True), baseline)

    def test_cut_never_beyond_duration_or_outside_exact_limits(self):
        for end, duration in [(69.999, 80), (90.001, 100), (81, 80)]:
            with self.subTest(end=end, duration=duration), self.assertRaises(RuntimeError):
                select_contextual_clips([{"start": 0, "end": end, "text": "Frase completa."}], duration)


class CaptionTests(unittest.TestCase):
    @staticmethod
    def blocks(path):
        return [block.splitlines() for block in path.read_text(encoding="utf-8").strip().split("\n\n") if block]

    @staticmethod
    def milliseconds(timecode):
        hour, minute, sec_ms = timecode.split(":")
        sec, ms = sec_ms.split(",")
        return ((int(hour) * 60 + int(minute)) * 60 + int(sec)) * 1000 + int(ms)

    def test_wrap_at_words_and_keep_approximate_subcue_times(self):
        dialogue = (
            "Quando a porta se abriu, Marina esperou a resposta. Antes de falar, "
            "ela olhou para o corredor e terminou a história sem mudar de assunto."
        )
        with TemporaryDirectory() as folder:
            path = Path(folder) / "caption.srt"
            write_srt([{"start": 1, "end": 8, "text": dialogue}], 3, 7, path)
            cues = self.blocks(path)
        self.assertGreater(len(cues), 1)
        times = [tuple(map(self.milliseconds, block[1].split(" --> "))) for block in cues]
        self.assertEqual(times[0][0], 0)
        self.assertEqual(times[-1][-1], 4000)
        self.assertEqual([block[0] for block in cues], [str(i) for i in range(1, len(cues)+1)])
        self.assertTrue(all(1 <= len(block[2:]) <= 2 for block in cues))
        self.assertTrue(all(_caption_width(line) <= _CAPTION_LINE_LIMIT for block in cues for line in block[2:]))
        self.assertTrue(all(end - start >= 650 for start, end in times))
        self.assertTrue(all(a[1] == b[0] for a, b in zip(times, times[1:])))
        self.assertEqual(" ".join(" ".join(block[2:]) for block in cues), dialogue)

    def test_merges_overlapping_spans_without_stack_or_speech_loss(self):
        data = [
            {"start": 5, "end": 10, "text": "Depois chegou a explicação."},
            {"start": 3, "end": 7, "text": "A situação ficou mais séria."},
            {"start": float("nan"), "end": 7, "text": "não deveria aparecer"},
        ]
        with TemporaryDirectory() as folder:
            path = Path(folder) / "caption.srt"
            write_srt(data, 2, 11, path)
            cues = self.blocks(path)
        times = [tuple(map(self.milliseconds, block[1].split(" --> "))) for block in cues]
        self.assertEqual(times[0][0], 1000)
        self.assertEqual(times[-1][1], 8000)
        self.assertTrue(all(a[1] <= b[0] for a, b in zip(times, times[1:])))
        self.assertEqual(" ".join(" ".join(block[2:]) for block in cues),
                         "A situação ficou mais séria. Depois chegou a explicação.")

    def test_long_unbroken_word_remains_literal_and_fits_every_line(self):
        word = "M" * 64
        with TemporaryDirectory() as folder:
            path = Path(folder) / "caption.srt"
            write_srt([{"start": 1, "end": 3, "text": word}], 0, 4, path)
            lines = [line for block in self.blocks(path) for line in block[2:]]
        self.assertEqual("".join(lines), word)
        self.assertTrue(all(_caption_width(line) <= _CAPTION_LINE_LIMIT for line in lines))

    def test_srt_transcript_control_sequences_neutralized_as_literal_text(self):
        content = "A história: <i>Olá</i> " + "{"+chr(92)+"b1} " + chr(92)+"N."
        with TemporaryDirectory() as folder:
            path = Path(folder) / "caption.srt"
            write_srt([{"start": 1, "end": 4, "text": content}], 0, 4, path)
            spoken = " ".join(line for block in self.blocks(path) for line in block[2:])
        self.assertEqual(spoken, "A história: ‹i›Olá‹/i› ｛"+chr(92)+"b1｝ ∖N.")

    @unittest.skipUnless(os.getenv("RABBIT_RUN_FFMPEG_SMOKE") == "1", "opt-in FFmpeg/libass smoke")
    def test_synthetic_portrait_burnin_stays_inside_safe_zone(self):
        with TemporaryDirectory() as folder:
            work = Path(folder)
            media, final, caps = (work / name for name in ("source.mp4", "output.mp4", "captions.srt"))
            subprocess.run([
                "ffmpeg", "-v", "error", "-nostdin", "-f", "lavfi",
                "-i", "color=black:size=160x90:rate=6:duration=4",
                "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=4",
                "-c:v", "libx264", "-c:a", "aac", "-shortest", str(media),
            ], check=True, capture_output=True, timeout=45)
            write_srt([{"start": 0, "end": 4,
                        "text": "MMMMMMMMMMMM Quando a porta se abriu e a conversa mudou de tom."}],
                      0, 4, caps)
            render_clip(media, final, {"start": 0, "end": 4}, caps)
            frame = subprocess.run([
                "ffmpeg", "-v", "error", "-nostdin", "-ss", "0.750", "-i", str(final),
                "-map", "0:V:0", "-frames:v", "1", "-pix_fmt", "gray", "-f", "rawvideo", "-",
            ], check=True, capture_output=True, timeout=45).stdout
        self.assertEqual(len(frame), 1080 * 1920)
        bright = [i for i, light in enumerate(frame) if light > 150]
        self.assertTrue(bright, "expected a visible caption over the black frame")
        bounds = (min(i % 1080 for i in bright), min(i // 1080 for i in bright),
                  max(i % 1080 for i in bright), max(i // 1080 for i in bright))
        self.assertGreaterEqual(bounds[0], 150)
        self.assertGreaterEqual(bounds[1], 1450)
        self.assertLessEqual(bounds[2], 930)
        self.assertLessEqual(bounds[3], 1640)
        rows = sorted({i // 1080 for i in bright})
        self.assertTrue(any(b - a >= 5 for a, b in zip(rows, rows[1:])), bounds)


class RenderValidationTests(unittest.TestCase):
    @staticmethod
    def metadata():
        return {
            "format": {"duration": "80.05"},
            "streams": [
                {"codec_type": "video", "codec_name": "h264", "width": 1080,
                 "height": 1920, "sample_aspect_ratio": "1:1", "pix_fmt": "yuv420p",
                 "duration": "80.0"},
                {"codec_type": "audio", "codec_name": "aac", "duration": "80.025"},
            ],
        }

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "private-filename.mp4"
        self.path.write_bytes(b"a" * 4096)

    @staticmethod
    def probe(info):
        return subprocess.CompletedProcess(["ffprobe"], 0, json.dumps(info), "")

    def test_three_bounded_decode_samples_and_explicit_streams(self):
        ffmpeg = subprocess.CompletedProcess(["ffmpeg"], 0, "frame=0\nframe=2\nprogress=end\n", "")
        with patch("worker.editorial.subprocess.run",
                   side_effect=[self.probe(self.metadata()), ffmpeg, ffmpeg, ffmpeg]) as run:
            self.assertEqual(validate_rendered_clip(self.path, 80), self.path)
        commands = [call.args[0] for call in run.call_args_list]
        windows = [float(cmd[cmd.index("-ss")+1]) for cmd in commands[1:]]
        self.assertEqual(windows, [0, 39.4, 78.3])
        for cmd in commands[1:]:
            self.assertEqual(float(cmd[cmd.index("-t")+1]), 1.25)
            self.assertIn("0:V:0", cmd)
            self.assertIn("0:a:0", cmd)

    def test_invalid_formats_and_track_durations_rejected_before_decode(self):
        for mutation, message in [
            (lambda info: info["streams"].pop(), "áudio AAC"),
            (lambda info: info["streams"][0].update({"width": 720}), "1080×1920"),
            (lambda info: info["streams"][1].update({"codec_name": "mp3"}), "áudio AAC"),
            (lambda info: info["streams"][1].update({"duration": "62"}), "duração"),
            (lambda info: info["streams"][0].update({"duration": "N/A"}), "duração"),
            (lambda info: info["format"].update({"duration": "nan"}), "duração"),
        ]:
            with self.subTest(message=message):
                info = self.metadata()
                mutation(info)
                with patch("worker.editorial.subprocess.run", return_value=self.probe(info)) as run:
                    with self.assertRaisesRegex(RuntimeError, message):
                        validate_rendered_clip(self.path, 80)
                    run.assert_called_once()

    def test_decode_without_frames_is_not_success(self):
        ffmpeg = subprocess.CompletedProcess(["ffmpeg"], 0, "frame=0\nprogress=end\n", "")
        with patch("worker.editorial.subprocess.run", side_effect=[self.probe(self.metadata()), ffmpeg]):
            with self.assertRaisesRegex(RuntimeError, "não reproduziu"):
                validate_rendered_clip(self.path, 80)

    def test_export_maps_noncover_video_first_audio_and_validates(self):
        clip = {"start": 90.0, "end": 170.0}
        with patch("worker.editorial.subprocess.run") as run, \
                patch("worker.editorial.validate_rendered_clip", return_value=self.path) as validate:
            self.assertEqual(render_clip(Path("source.mp4"), self.path, clip), self.path)
        cmd = run.call_args.args[0]
        self.assertIn("0:V:0", cmd)
        self.assertIn("0:a:0", cmd)
        self.assertIn("yuv420p", cmd)
        validate.assert_called_once_with(self.path, 80.0)

    def test_export_error_does_not_expose_ffmpeg_stderr(self):
        err = subprocess.CalledProcessError(1, ["ffmpeg"], stderr=b"private-filename.mp4")
        with patch("worker.editorial.subprocess.run", side_effect=err):
            with self.assertRaisesRegex(RuntimeError, "Não foi possível exportar") as error:
                render_clip(Path("source.mp4"), self.path, {"start": 0, "end": 80})
        self.assertNotIn("private-filename.mp4", str(error.exception))

if __name__ == "__main__":
    unittest.main()
