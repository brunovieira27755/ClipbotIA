"""Opt-in Studio audio integration test using tones, not customer media."""
import math
import re
import shutil
import subprocess
import tempfile
import unittest
from array import array
from pathlib import Path
from unittest.mock import patch

from worker import studio


def _ff(*args, capture=False):
    result = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-y", *args],
                            capture_output=True, check=True, timeout=45)
    return result if capture else None


def _frequency_amplitude(samples, seconds, frequency):
    rate = 8000
    i = round(seconds * rate)
    sample_count = rate // 5
    region = samples[i:i + sample_count]
    theta = 2 * math.pi * frequency / rate
    a = sum(value * math.cos(theta*n) for n, value in enumerate(region))
    b = sum(value * math.sin(theta*n) for n, value in enumerate(region))
    return 2 * math.hypot(a, b) / sample_count


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg and FFprobe")
class EditorialAudioTests(unittest.TestCase):
    def test_studio_export_ducks_bed_and_checks_final_mix(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            source, soundtrack, legacy, modern, mixed = (work / n for n in
                ("source.mp4", "bed.mp3", "legacy.mp4", "modern.mp4", "mixed.mp4"))
            _ff("-loglevel", "error", "-f", "lavfi", "-i", "color=0x375b50:s=320x180:r=12:d=7",
                "-f", "lavfi", "-i",
                "aevalsrc=0.38*sin(2*PI*400*t)*(between(t\\,0.1\\,1.3)+between(t\\,2.5\\,3.6)+between(t\\,5.5\\,6.6)):s=48000:d=7",
                "-c:v", "libx264", "-threads:v", "2", "-c:a", "aac", str(source))
            _ff("-loglevel", "error", "-f", "lavfi", "-i", "aevalsrc=0.48*sin(2*PI*880*t):s=48000:d=2",
                "-c:a", "libmp3lame", str(soundtrack))
            options = {"layout":"solo", "caption":"classic", "focus":"podcast", "fixed_camera":True,
                       "normalize_audio":False, "instruction":"",
                       "soundtrack":{"start_seconds":1, "end_seconds":5,
                                     "volume_percent":32, "fade_in_seconds":0, "fade_out_seconds":0}}
            clip = {"start":0, "end":7, "reason":"Fixture sintética"}
            rows = [{"start": 2.5, "end": 3.6, "text": "Não é possível.",
                     "words": [{"start":2.501, "end":2.75, "text":"Não"},
                               {"start":2.76, "end":2.85, "text":"é"},
                               {"start":2.86, "end":3.31, "text":"possível."}]}]
            meta = studio.probe_source(source)
            for version, dest, options_for_render in [
                ("0", legacy, options), ("1", modern, options),
                ("1", mixed, {**options, "normalize_audio":True}),
            ]:
                with patch.dict("os.environ", {"RABBIT_EDITORIAL_V2_ENABLED":version}):
                    report = studio.render(source, None, soundtrack, dest, clip, rows,
                                           options_for_render, meta, "local", {})
                self.assertIn("Não é possível.", report["subtitles"])
                self.assertEqual(1, report["soundtrack"]["start_seconds"])
            def samples(filename):
                audio = _ff("-loglevel", "error", "-i", str(filename), "-map", "0:a:0",
                            "-ar", "8000", "-ac", "1", "-f", "f32le", "-", capture=True).stdout
                return array("f", audio)

            old, new = samples(legacy), samples(modern)
            for track in (old, new):
                self.assertLess(_frequency_amplitude(track, .45, 880), .015) # Before timed music.
                self.assertLess(_frequency_amplitude(track, 6, 880), .015)   # After timed music.
                self.assertGreater(_frequency_amplitude(track, 6, 400), .2)  # Voice still present.
            self.assertGreater(_frequency_amplitude(new, 1.9, 880), .07)
            self.assertLess(_frequency_amplitude(new, 3, 880) / _frequency_amplitude(new, 1.9, 880),
                            .45)
            self.assertGreater(_frequency_amplitude(old, 3, 880) / _frequency_amplitude(old, 1.9, 880),
                               .8)

            meter = _ff("-i", str(mixed), "-map", "0:a:0", "-af", "ebur128=peak=true",
                        "-f", "null", "-", capture=True).stderr.decode("utf-8").rsplit("Summary:", 1)[1]
            integrated = float(re.search(r"I:\s+(-?[0-9.]+) LUFS", meter).group(1))
            true_peak = float(re.search(r"Peak:\s+(-?[0-9.]+) dBFS", meter).group(1))
            self.assertLessEqual(true_peak, -1.5)
            self.assertTrue(-17.5 <= integrated <= -14.5, integrated)
