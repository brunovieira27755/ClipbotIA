import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from worker.editorial_audio import final_mix_graph, measure_final_audio


@unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg required")
class TestEditorialV2Audio(unittest.TestCase):
    def test_mixed_export_uses_padded_bed_and_measures_final_aac(self):
        voice = "[0:a:0]volume=4"
        # Same shape as an existing selected soundtrack window.
        bed = "[1:a:0]atrim=duration=2,volume=0.5,adelay=1000:all=1[bed]"
        with TemporaryDirectory() as tmp:
            result = Path(tmp) / "mix.m4a"
            subprocess.run(
                ["ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "lavfi",
                 "-i", "sine=frequency=422:sample_rate=48000:duration=6", "-f", "lavfi",
                 "-i", "sine=frequency=216:sample_rate=48000:duration=6", "-filter_complex",
                 ";".join(final_mix_graph(voice, bed, True)), "-map", "[audio]",
                 "-c:a", "aac", "-ar", "48000", str(result)], capture_output=True, check=True,
            )
            metrics = measure_final_audio(result)
            self.assertIsNotNone(metrics)
            self.assertLessEqual(metrics["true_peak_dbtp"], -1.5)
            self.assertAlmostEqual(metrics["integrated_lufs"], -16, delta=1)
            if shutil.which("ffprobe"):
                duration = subprocess.check_output(
                    ["ffprobe", "-v", "error", "-show_entries", "format=duration",
                     "-of", "csv=p=0", str(result)], text=True,
                )
                self.assertAlmostEqual(float(duration), 6, delta=0.03)

    def test_unprocessed_voice_unchanged_if_normalization_not_selected(self):
        self.assertEqual(final_mix_graph("[0:a:0]asetpts=PTS-STARTPTS", None, False),
                         ["[0:a:0]asetpts=PTS-STARTPTS[audio]"])

if __name__ == "__main__":
    unittest.main()
