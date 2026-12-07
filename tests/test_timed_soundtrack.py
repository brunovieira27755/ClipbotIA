import math
import os
import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from worker.soundtrack import window


class MusicWindowTests(unittest.TestCase):
    def test_defaults_clip_relative_clamping_and_late_entry(self):
        self.assertEqual(window({},4.2),{"start_s":0.0,"end_s":4.2,"volume_pct":12,"ducking":True})
        s={"music_mix":{"start_s":1.2,"end_s":7,"volume_pct":19}}
        self.assertEqual(window(s,4.5),{"start_s":1.2,"end_s":4.5,"volume_pct":19,"ducking":True})
        self.assertIsNone(window(s,1.1))

    def test_api_rejects_inverted_unsafe_or_excessive_parameters(self):
        from pydantic import ValidationError
        with patch.dict(os.environ,{"SUPABASE_URL":"https://example.invalid","SUPABASE_SERVICE_ROLE_KEY":"test-not-a-secret"}):
            from app.projects import MusicMix,StudioSettings
        self.assertIsNone(StudioSettings().music_mix)
        self.assertEqual(MusicMix(start_s=2.5,end_s=4,volume_pct=20).start_s,2.5)
        for invalid in ({"start_s":4,"end_s":4},{"start_s":-1},{"end_s":91},{"start_s":float('nan')},
                        {"volume_pct":31},{"volume_pct":True}):
            with self.subTest(invalid=invalid),self.assertRaises(ValidationError):
                MusicMix(**invalid)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"requires FFmpeg")
class TimedSoundtrackRenderTest(unittest.TestCase):
    def test_actual_export_window_ducking_and_voice(self):
        from worker import studio
        def run(*args):
            return subprocess.check_output(["ffmpeg","-nostdin","-v","error",*map(str,args)],timeout=45)
        with tempfile.TemporaryDirectory() as t:
            base=Path(t);src=base/"video.mp4"; bed=base/"bed.mp3"; dst=base/"out.mp4"; clean=base/"clean.mp4"
            run("-y","-f","lavfi","-i","color=blue:s=320x180:r=24","-f","lavfi","-i",
                "sine=frequency=520:sample_rate=48000","-af","volume='if(between(t,3.6,4.6),1,0)':eval=frame",
                "-t","7","-c:v","libx264","-c:a","aac",src)
            run("-y","-f","lavfi","-i","sine=frequency=880:sample_rate=48000","-t","0.8",bed)
            clip={"start":1,"end":7,"reason":"Janela relativa ao corte"}
            settings={"layout":"screen","focus":"auto","caption":"clean","normalize_audio":False,
                      "music_mix":{"start_s":1.5,"end_s":4.8,"volume_pct":22}}
            meta=studio.probe_source(src)
            report=studio.render(src,None,bed,dst,clip,[],settings,meta,"local",{})
            self.assertEqual(report["soundtrack"],{"start_s":1.5,"end_s":4.8,"volume_pct":22,"ducking":True})
            self.assertEqual(studio.probe_source(dst)["fps_ratio"],"24/1")
            studio.render(src,None,None,clean,clip,[],settings,meta,"local",{})
            def tone(file,start,hz,duration=.20):
                raw=run("-ss",str(start),"-i",file,"-t",str(duration),"-vn","-ac","1","-ar","8000",
                        "-f","s16le","-")
                a=[x[0]/32768 for x in struct.iter_unpack("<h",raw)]
                self.assertGreaterEqual(len(a),1500)
                rad=2*math.pi*hz/8000
                return 2*math.hypot(sum(x*math.cos(i*rad) for i,x in enumerate(a)),
                                    sum(x*math.sin(i*rad) for i,x in enumerate(a)))/len(a)
            leadoff=tone(dst,.7,880)
            start_fade=tone(dst,1.5,880)
            clear=tone(dst,2.0,880)
            under_voice=tone(dst,3.03,880)
            tail_fade=tone(dst,4.58,880)
            after=tone(dst,5.1,880)
            self.assertLess(leadoff,.001)
            self.assertGreater(clear,.012)
            self.assertLess(start_fade,clear*.80)
            self.assertLess(under_voice,clear*.60)
            self.assertLess(tail_fade,clear*.60)
            self.assertLess(after,.001)
            self.assertAlmostEqual(tone(dst,3.03,520),tone(clean,3.03,520),delta=.02)
            settings["music_mix"]={"start_s":8,"end_s":9,"volume_pct":22}
            too_late=studio.render(src,None,bed,dst,clip,[],settings,meta,"local",{})
            self.assertIsNone(too_late["soundtrack"])
            self.assertTrue(too_late["warnings"])
