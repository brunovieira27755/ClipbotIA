"""Real worker-image smoke test for looping, time offsets and still-image support."""
import importlib.util
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from worker.editorial import render_clip

def ffmpeg_frame(path,second):
    return subprocess.check_output(["ffmpeg","-v","error","-ss",str(second),"-i",str(path),
              "-vf","crop=50:50:500:950,scale=1:1","-frames:v","1","-pix_fmt","rgb24","-f","rawvideo","-"],timeout=10)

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
            self.assertIn("00:00:00,000 -->",report["subtitles"])
            self.assertIn("grande final?",report["subtitles"])
            video=studio.probe_source(out)
            self.assertEqual((video["display_width"],video["display_height"],video["fps_ratio"]),(1080,1920,"24/1"))
            self.assertTrue(video["audio_present"])
            frame=subprocess.check_output(["ffmpeg","-v","error","-ss","1","-i",str(out),"-vf","scale=1:2",
                       "-frames:v","1","-pix_fmt","rgb24","-f","rawvideo","-"])
            self.assertGreater(frame[0],frame[2])
            self.assertGreater(frame[5],frame[3])
            still=folder/"blue.png"
            ffmpeg("-f","lavfi","-i","color=lime:s=80x80","-frames:v","1",still)
            settings.update(layout="broll",caption="clean",opening_title=False,broll_cue="grande final",broll_rights_confirmed=True)
            report=studio.render(source,still,None,out,{"start":0,"end":3,"reason":"Manual"},segments,settings,
                                 studio.probe_source(source),"local",{})
            insertion=next(a for a in report["actions"] if a["type"]=="broll")
            self.assertEqual((insertion["start"],insertion["end"],insertion["timing"]),(1.5,3.0,"word"))
            self.assertEqual(len(report["sha256"]),64)
            sample=subprocess.check_output(["ffmpeg","-v","error","-ss","1.8","-i",str(out),"-vf","crop=50:50:500:950,scale=1:1",
                       "-frames:v","1","-pix_fmt","rgb24","-f","rawvideo","-"])
            self.assertGreater(sample[1],sample[2])
            early=ffmpeg_frame(out,0.25)
            self.assertGreater(early[2],early[1])
            settings["broll_cue"]="tema que não aparece"
            missed=studio.render(source,still,None,out,{"start":0,"end":3,"reason":"Manual"},segments,settings,
                                 studio.probe_source(source),"local",{})
            self.assertFalse(missed["actions"])
            self.assertTrue(missed["warnings"])
            fallback=ffmpeg_frame(out,1.8)
            self.assertGreater(fallback[2],fallback[1])

    def test_full_frame_keeps_both_edge_markers_in_vertical_export(self):
        from worker import studio
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp); source=folder/"source.mp4"; out=folder/"portrait.mp4"
            subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i","color=blue:s=640x360:r=24",
                            "-f","lavfi","-i","sine=frequency=520","-t","2",
                            "-vf","drawbox=x=0:y=0:w=100:h=360:color=red:t=fill,drawbox=x=540:y=0:w=100:h=360:color=lime:t=fill",
                            "-c:v","libx264","-c:a","aac",str(source)], check=True,timeout=30)
            settings={"layout":"screen","focus":"auto","caption":"clean","normalize_audio":False}
            clip={"start":0,"end":2,"reason":"preservar laterais"}
            report=studio.render(source,None,None,out,clip,[],settings,studio.probe_source(source),"local",{})
            self.assertEqual(report["layout"],"screen")
            meta=studio.probe_source(out)
            self.assertEqual((meta["display_width"],meta["display_height"],meta["fps_ratio"]),(1080,1920,"24/1"))
            frame=subprocess.check_output(["ffmpeg","-v","error","-ss","0.6","-i",str(out),
                                           "-vf","scale=4:8","-frames:v","1","-pix_fmt","rgb24","-f","rawvideo","-"],
                                          timeout=10)
            left,right=3*(4*4),3*(4*4+3)
            self.assertGreater(frame[left],frame[left+1])
            self.assertGreater(frame[right+1],frame[right])
            self.assertLess(frame[0],90)  # Neutral border, not a blurred extension.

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
