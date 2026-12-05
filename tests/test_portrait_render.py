"""Real worker-image smoke test for looping, time offsets and still-image support."""
import importlib.util
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from worker.editorial import render_clip

@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe") and importlib.util.find_spec("cv2"),
                     "requires render worker dependencies")
class PortraitRenderTests(unittest.TestCase):
    def test_solo_and_both_split_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            source = folder / "source.mp4"
            still = folder / "bottom.png"
            video = folder / "bottom.mp4"
            def ffmpeg(*args):
                return subprocess.check_output(["ffmpeg", "-v", "error", "-y", *map(str, args)], timeout=45)
            ffmpeg("-f", "lavfi", "-i", "color=red:s=320x180:r=30", "-f", "lavfi", "-i",
                   "sine=frequency=500", "-t", "2", "-c:v", "libx264", "-c:a", "aac", source)
            ffmpeg("-f", "lavfi", "-i", "color=blue:s=64x64:r=30", "-frames:v", "1", still)
            ffmpeg("-loop", "1", "-i", still, "-t", "0.4", "-pix_fmt", "yuv420p", video)
            for lower in (None, still, video):
                with self.subTest(lower=lower):
                    output = folder / "portrait.mp4"
                    render_clip(source, output, {"start": 0.3, "end": 1.8}, lower=lower)
                    frame = ffmpeg("-ss", "1.2", "-i", output, "-vf", "scale=1:2",
                                   "-frames:v", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-")
                    self.assertGreater(frame[0], frame[2])
                    self.assertEqual(frame[3] > frame[5], lower is None)
