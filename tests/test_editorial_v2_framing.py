"""Synthetic inputs only: no customer footage, inference calls or production changes."""
import importlib.util
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from worker import ai_visual_editor, framing, professional_audit, studio


class TemporalFramingTests(unittest.TestCase):
    def test_brief_miss_never_chases_competing_face(self):
        left, right = (.20,.4,.08),(.82,.4,.12)
        points,gap=framing._stabilized_points(
            [(x,False) for x in ([left],[left],[left],[right],[left,right],[left])])
        self.assertTrue(all(target[0]==.20 for target,_ in points))
        self.assertFalse(any(gap))

    def test_scene_can_backfill_only_its_own_confirmed_short_lead(self):
        left, right = (.20,.4,.08),(.82,.4,.12)
        points,_=framing._stabilized_points([
            ([left],False),([left],False),([left],False),([right],True),([right],False),([right],False)])
        self.assertEqual([x[0] for x,_ in points],[.20,.20,.20,.82,.82,.82])
        self.assertTrue(points[3][1])
        with tempfile.TemporaryDirectory() as td:
            out=Path(td)/"camera.txt"
            framing.write_camera(points,1.5,out,fps=24.)
            lines=[line for line in out.read_text().splitlines() if re.search(r"iw\*0\.82000",line)]
            self.assertEqual(len(lines),1)
            self.assertAlmostEqual(float(lines[0].split()[0]),.75,places=4)

    def test_distant_track_switch_is_a_discrete_reacquisition_not_a_pan(self):
        left, right = (.20,.4,.08),(.82,.4,.12)
        points,_=framing._stabilized_points([
            ([left],False),([left],False),([left],False),([right],False),([right],False),([right],False)])
        self.assertEqual([x[0] for x,_ in points],[.20,.20,.20,.20,.20,.82])
        self.assertTrue(points[-1][1])

    def test_quantized_zoom_stays_below_budget(self):
        stats=[.30]*10
        for w,h in ((1920,1080),(1080,1920),(192,85),(64,64),(39,93),(38,68)):
            with self.subTest(size=(w,h)):
                factor=framing.guarded_podcast_crop_factor(stats,w,h)
                self.assertLessEqual(framing.crop_zoom(w,h,factor),framing.MAX_EDITORIAL_ZOOM)
        self.assertEqual(framing.guarded_podcast_crop_factor([.62]*10,1920,1080),1.)
        parts,_=ai_visual_editor.camera_filter("[in]",[
            {"type":"camera_cut","start":1,"end":2,"zoom":1.09}],1080,1920,guard_zoom=True)
        w,h=map(int,re.search(r"crop=(\d+):(\d+)",parts[1]).groups())
        self.assertLessEqual(max(1080/w,1920/h),1.09)

    def test_camera_plan_does_not_need_highlights_and_preserves_gameplay(self):
        rows=[{"start":.4,"end":2.4,"text":"Mas que absurdo!"}]
        def plan(focus):
            return ai_visual_editor.plan_visual_actions({"start":0,"end":8},rows,1080,1920,focus,
                                                        highlights=False,camera=True)
        self.assertEqual([a["type"] for a in plan("podcast")],["camera_cut"])
        self.assertEqual(plan("gameplay"),[])

    def test_sustained_detection_loss_marks_preceding_window_without_retiming(self):
        left=(.20,.4,.08)
        _,gaps=framing._stabilized_points(
            [([left],False)]*3+[([],False)]*7+[([left],False)]*3)
        self.assertEqual(gaps,[False]*3+[True]*7+[False]*3)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe") and importlib.util.find_spec("cv2"),
                     "requires the real FFmpeg and OpenCV packages")
class StudioOutputFramingTests(unittest.TestCase):
    @staticmethod
    def cmd(*args):
        return subprocess.check_output(["ffmpeg","-v","error","-y",*map(str,args)],timeout=45)

    def test_uncertain_face_opens_original_composition_in_actual_mp4(self):
        with tempfile.TemporaryDirectory() as td:
            folder=Path(td)
            source,before,after,fixed=(folder/p for p in ("source.mp4","before.mp4","after.mp4","fixed.mp4"))
            self.cmd("-f","lavfi","-i","color=c=gray:s=640x360:r=24",
                     "-f","lavfi","-i","sine=frequency=400",
                     "-vf","drawbox=x=20:y=75:w=120:h=160:color=red:t=fill",
                     "-t","3","-c:v","libx264","-c:a","aac",source)
            settings={"focus":"podcast","layout":"solo","caption":"clean","normalize_audio":False}
            clip={"start":0.,"end":2.75,"reason":"Fixture sem fotografias"}
            rows=[{"start":.4,"end":2.4,"text":"Mas que absurdo!"}]
            def render(dest, flag, **settings_override):
                with patch.dict(os.environ,{"RABBIT_EDITORIAL_V2_ENABLED":flag}):
                    return studio.render(source,None,None,dest,clip,rows,{**settings,**settings_override},
                                         studio.probe_source(source),"local",{})
            baseline=render(before,"0")
            proposed=render(after,"1")
            pinned=render(fixed,"1",fixed_camera=True)
            def red_at_source_tile(output):
                sample=self.cmd("-ss","1","-i",output,"-vf","crop=4:4:95:930",
                                "-frames:v","1","-pix_fmt","rgb24","-f","rawvideo","-")
                return sample[0] > 2*sample[1]
            self.assertFalse(red_at_source_tile(before))
            self.assertTrue(red_at_source_tile(after))
            self.assertFalse(red_at_source_tile(fixed))
            self.assertNotIn("final_frames",baseline["audit"])
            self.assertEqual(proposed["audit"]["framing_observations"]["open_intervals"],[(0.,2.75)])
            self.assertEqual(proposed["audit"]["final_frames"]["mostly_dark_s"],[])
            self.assertEqual(proposed["audit"]["final_frames"]["unreadable_s"],[])
            self.assertNotIn("framing_observations",pinned["audit"])
            info=studio.probe_source(after)
            self.assertEqual((info["width"],info["height"],info["fps_ratio"],info["video_codec"]),(1080,1920,"24/1","h264"))
            self.assertAlmostEqual(info["duration"],2.75,delta=.10)

    def test_final_audit_flags_black_but_bounds_work(self):
        with tempfile.TemporaryDirectory() as td:
            out=Path(td)/"black.mp4"
            self.cmd("-f","lavfi","-i","color=black:s=96x160:r=24","-t","2","-c:v","libx264",out)
            audit=professional_audit.audit_rendered_frames(out,2.,[i/100 for i in range(200)])
            self.assertEqual(audit["sample_times_s"],audit["mostly_dark_s"])
            self.assertLessEqual(len(audit["sample_times_s"]),9)
            self.assertEqual(audit["unreadable_s"],[])
