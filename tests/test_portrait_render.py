"""Real worker-image smoke test for looping, time offsets and still-image support."""
import importlib.util
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from worker.editorial import render_clip

@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe") and importlib.util.find_spec("cv2"),
                     "requires render worker dependencies")
class PortraitRenderTests(unittest.TestCase):
    def test_paid_studio_exports_gameplay_music_captions_and_source_fps(self):
        from worker import studio
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            source,music,out=[folder/p for p in ("source.mp4","music.mp3","out.mp4")]
            def ffmpeg(*args):
                subprocess.run(["ffmpeg","-v","error","-y",*map(str,args)],check=True,timeout=40)
            ffmpeg("-f","lavfi","-i","color=blue:s=640x360:r=24","-f","lavfi","-i","sine=frequency=520",
                   "-vf","drawbox=x=0:y=0:w=204:h=126:color=red:t=fill","-t","4","-c:v","libx264","-c:a","aac",source)
            ffmpeg("-f","lavfi","-i","sine=frequency=180","-t","1",music)
            settings={"webcam":"tl","focus":"gameplay","layout":"gameplay","caption":"dynamic","normalize_audio":True}
            words=[{"start":i/2,"end":(i+1)/2,"text":s} for i,s in enumerate("Como foi a grande final ?".split())]
            segments=[{"start":0,"end":3,"text":"Como foi a grande final?","words":words}]
            report=studio.render(source,None,music,out,{"start":0,"end":3,"reason":"Pergunta"},segments,settings,
                                 studio.probe_source(source),"local",{})
            self.assertEqual(report["layout"],"gameplay")
            self.assertIn("00:00:00,000 --> 00:00:03,000\nComo foi a grande final?",report["subtitles"])
            video=studio.probe_source(out)
            self.assertEqual((video["display_width"],video["display_height"],video["fps_ratio"]),(1080,1920,"24/1"))
            self.assertTrue(video["audio_present"])
            frame=subprocess.check_output(["ffmpeg","-v","error","-ss","1","-i",str(out),"-vf","scale=1:2",
                       "-frames:v","1","-pix_fmt","rgb24","-f","rawvideo","-"])
            self.assertGreater(frame[0],frame[2])
            self.assertGreater(frame[5],frame[3])
            still=folder/"blue.png"
            ffmpeg("-f","lavfi","-i","color=lime:s=80x80","-frames:v","1",still)
            settings.update(layout="broll",caption="clean",opening_title=True)
            report=studio.render(source,still,None,out,{"start":0,"end":3,"reason":"Manual"},segments,settings,
                                 studio.probe_source(source),"local",{})
            self.assertTrue(any(a["type"]=="broll" for a in report["actions"]))
            self.assertEqual(len(report["sha256"]),64)
            sample=subprocess.check_output(["ffmpeg","-v","error","-ss","1.8","-i",str(out),"-vf","crop=50:50:500:950,scale=1:1",
                       "-frames:v","1","-pix_fmt","rgb24","-f","rawvideo","-"])
            self.assertGreater(sample[1],sample[2])

    def test_paid_studio_renders_exact_reviewed_range(self):
        from worker import studio
        with tempfile.TemporaryDirectory() as tmp:
            source,out=(Path(tmp)/name for name in ("source.mp4","trim.mp4"))
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=red:s=160x90:r=24",
                            "-f","lavfi","-i","sine=frequency=420","-vf",
                            "drawbox=color=blue:t=fill:enable='gte(t,1)'","-t","17",
                            "-c:v","libx264","-c:a","aac",str(source)],check=True,timeout=45)
            settings={"layout":"screen","caption":"clean","normalize_audio":False,"focus":"auto"}
            clip={"start":1.125,"end":16.25,"reason":"Intervalo ajustado na revisão","manual_range":True}
            segments=[{"start":0,"end":1,"text":"Antes."},{"start":1.25,"end":2,"text":"Dentro."},
                      {"start":16.3,"end":17,"text":"Depois."}]
            report=studio.render(source,None,None,out,clip,segments,settings,studio.probe_source(source),"local",{})
            self.assertEqual((report["start"],report["end"]),(1.125,16.25))
            self.assertIn("00:00:00,125 --> 00:00:00,875",report["subtitles"])
            self.assertNotIn("Antes.",report["subtitles"]);self.assertNotIn("Depois.",report["subtitles"])
            metadata=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_entries",
                        "format=duration","-of","json",str(out)],timeout=30))
            self.assertAlmostEqual(float(metadata["format"]["duration"]),15.125,delta=.09)
            first=subprocess.check_output(["ffmpeg","-v","error","-i",str(out),"-vf","scale=1:1",
                        "-frames:v","1","-pix_fmt","rgb24","-f","rawvideo","-"],timeout=30)
            self.assertGreater(first[2],first[0]*2)  # first source frame is after the red interval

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
