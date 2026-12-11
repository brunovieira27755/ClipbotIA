"""Contract and synthetic FFmpeg tests for clip-relative soundtrack settings."""
import array
import math
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from worker import studio


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg/FFprobe")
class SoundtrackRenderTests(unittest.TestCase):
    def test_real_studio_export_contains_music_only_inside_selected_window(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            source,music,out,legacy=[folder/p for p in ("source.mp4","music.mp3","out.mp4","legacy.mp4")]
            def ffmpeg(*args):
                return subprocess.check_output(["ffmpeg","-v","error","-y",*map(str,args)],timeout=45)
            ffmpeg("-f","lavfi","-i","color=blue:s=320x180:r=12","-f","lavfi","-i",
                   "sine=frequency=440:sample_rate=48000","-t",6,"-c:v","libx264","-c:a","aac",source)
            # A short looping stereo bed, distinguishable from the main audio.
            ffmpeg("-f","lavfi","-i","sine=frequency=991:sample_rate=48000","-t",1,"-ac",2,music)
            settings={"focus":"auto","layout":"screen","caption":"clean","normalize_audio":False}
            clip={"start":0.5,"end":5.5,"reason":"synthetic"}
            meta=studio.probe_source(source)
            report=studio.render(source,None,music,out,clip,[],{**settings,"soundtrack":{
                "start_seconds":1,"end_seconds":4,"volume_percent":30,"fade_in_seconds":1,"fade_out_seconds":1}},
                meta,"local",{})
            self.assertEqual(report["soundtrack"],{"start_seconds":1,"end_seconds":4,"volume_percent":30,
                                                    "fade_in_seconds":1,"fade_out_seconds":1})
            studio.render(source,None,music,legacy,clip,[],settings,meta,"local",{})

            def tone(path, start, hz):
                raw=ffmpeg("-ss",start,"-i",path,"-t","0.15","-vn","-f","s16le","-ac",1,"-ar","48000","-")
                samples=array.array("h")
                samples.frombytes(raw)
                if sys.byteorder!="little":
                    samples.byteswap()
                assert len(samples)>1000
                theta=2*math.pi*hz/48000
                a=sum(s*math.cos(theta*i) for i,s in enumerate(samples))
                b=sum(s*math.sin(theta*i) for i,s in enumerate(samples))
                return 2*math.hypot(a,b)/len(samples)

            peak=tone(out,2.3,991)
            self.assertGreater(peak,250)
            for t in (0.3,4.4):
                self.assertLess(tone(out,t,991),peak*.06)
                self.assertGreater(tone(out,t,440),1000)
                self.assertGreater(tone(legacy,t,991),100)
            for t in (1.1,3.7):
                ramp=tone(out,t,991)
                self.assertGreater(ramp,peak*.10)
                self.assertLess(ramp,peak*.65)
