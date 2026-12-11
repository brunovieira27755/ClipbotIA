"""Studio options: API defaults and actual worker rendering on invented media."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pydantic import ValidationError

from app.projects import StudioSettings
from worker import studio


class ProjectEditorOptionsTest(unittest.TestCase):
    def test_existing_projects_keep_standard_defaults_and_edges_are_validated(self):
        defaults = StudioSettings().model_dump()
        self.assertEqual((defaults["manual_title"], defaults["fixed_camera"], defaults["export_profile"]),
                         ("", False, "standard"))
        current = StudioSettings(manual_title="A virada", fixed_camera=True, export_profile="compact")
        self.assertEqual((current.manual_title, current.fixed_camera, current.export_profile),
                         ("A virada", True, "compact"))
        for overrides in ({"manual_title": 12}, {"manual_title": "A"*63}, {"export_profile": "4k"}):
            with self.subTest(overrides=overrides), self.assertRaises(ValidationError):
                StudioSettings(**overrides)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg not available")
    def test_fixed_camera_does_not_track_and_manual_title_renders_as_text(self):
        with tempfile.TemporaryDirectory() as td:
            source, output = (Path(td)/n for n in ("source.mp4", "export.mp4"))
            subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i","color=blue:s=320x180:r=24",
                            "-f","lavfi","-i","sine=frequency=520","-t","2","-c:v","libx264","-c:a","aac",str(source)],
                            check=True, timeout=30)
            settings=StudioSettings(layout="solo",normalize_audio=False,caption="clean",
                                    manual_title=r"O começo {\b1}",fixed_camera=True,export_profile="compact").model_dump()
            meta=studio.probe_source(source)
            original=studio.make_title_ass
            ass=[]
            def capture(value, duration, path):
                made=original(value,duration,path)
                ass.append(made.read_text("utf-8-sig"))
                return made
            with patch.object(studio,"face_positions",side_effect=AssertionError("fixed camera tracked unexpectedly")),\
                 patch.object(studio,"make_title_ass",side_effect=capture):
                report=studio.render(source,None,None,output,{"start":0,"end":1.5,"reason":"Teste sintético"},
                                     [],settings,meta,"local",{})
            self.assertEqual(report["export_profile"],"compact")
            self.assertTrue(report["fixed_camera"])
            self.assertEqual(report["title"],"O COMEÇO B1")
            self.assertIn("O COMEÇO B1",ass[0])
            self.assertNotIn(r"{\b1}",ass[0])
            meta=studio.probe_source(output)
            self.assertEqual((meta["display_width"],meta["display_height"],meta["fps_ratio"]),(1080,1920,"24/1"))
            self.assertTrue(meta["audio_present"])
