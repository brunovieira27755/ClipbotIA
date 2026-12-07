import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from worker.framing import (Face, FacePlan, SAMPLE_FPS, _camera_segments, _geometry,
                            _scene_cuts, _shot_targets, smart_face_filter)

LEFT = Face(.20, .46, .12, .25)
RIGHT = Face(.76, .44, .12, .25)


def sample(sequence):
    return [(i / SAMPLE_FPS, fs) for i, fs in enumerate(sequence)]


class CameraTests(unittest.TestCase):
    def test_empty_and_persistent_pair_go_wide_without_false_speaker(self):
        result = list(_shot_targets(sample([[LEFT, RIGHT]] * 9)))
        self.assertEqual(set(result[-1]), {LEFT, RIGHT})
        xa, _, a = _geometry((LEFT,), 16/9, 9/16)
        xb, _, b = _geometry(tuple(result[-1]), 16/9, 9/16)
        self.assertGreater(b, a)
        self.assertLessEqual(xb, LEFT.x - LEFT.w/2)
        self.assertGreaterEqual(xb+b, RIGHT.x + RIGHT.w/2)
        self.assertGreaterEqual(xa, 0)

    def test_short_loss_holds_sustained_loss_widens_and_return_eases(self):
        pattern = [[LEFT]] * 5 + [[]] * 3 + [[LEFT]] * 3 + [[]] * 12 + [[RIGHT]] * 9
        targets = list(_shot_targets(sample(pattern)))
        self.assertEqual(targets[5:8], [(LEFT,)]*3)
        self.assertEqual(targets[22], ())
        self.assertEqual(targets[-1], (RIGHT,))
        camera = _camera_segments(FacePlan([(0, sample(pattern))], 16/9, len(pattern)/SAMPLE_FPS), 9/16)
        for start, end, before, after in camera:
            self.assertLessEqual(abs(after[2]-before[2]), .52 * (end-start) + .0001)
            self.assertLessEqual(abs(after[0]-before[0]), .56 * (end-start) + .0001)

    def test_interruption_does_not_move_camera_to_other_speaker(self):
        def face(f, score=0):
            return Face(f.x, f.y, f.w, f.h, score, None)

        evidence = [(1, 0)] * 8 + [(0, 1)] + [(1, 0)] * 4 + [(1, 1)] * 12
        frames = sample([[face(LEFT, l), face(RIGHT, r)] for l,r in evidence])
        with patch("worker.framing._motion_score", side_effect=lambda _, f: f.mouth * .12):
            targets = list(_shot_targets(frames))
        self.assertEqual(targets[7][0].x, LEFT.x)
        self.assertEqual(targets[8][0].x, LEFT.x)
        self.assertEqual(len(targets[-1]), 2)

    def test_original_cut_can_reset_from_left_to_right_exactly_at_cut(self):
        cut = .73
        duration = 1.6
        frames = [(0., sample([[LEFT]]*5)), (cut, [(cut+i/SAMPLE_FPS,[RIGHT]) for i in range(5)])]
        segments = _camera_segments(FacePlan(frames, 16/9, duration), 9/16)
        left_end = [s for s in segments if s[1] == cut][-1]
        right_start = [s for s in segments if s[0] == cut][0]
        self.assertGreater(right_start[2][0]-left_end[3][0], .35)

    def test_sample_cut_uses_source_timestamp_not_camera_sample(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"scene.txt"
            path.write_text("frame:18 pts:99 pts_time:0.71875\nlavfi.scene_score=0.71\n"
                            "frame:19 pts:100 pts_time:0.75000\nlavfi.scene_score=0.01\n")
            self.assertEqual(_scene_cuts(path, 1), [.71875])


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg missing")
class RenderTest(unittest.TestCase):
    def test_zoom_and_cut_keep_exact_fractional_fps_and_no_dropped_frames(self):
        fps = "60000/1001"
        samples = sample([[LEFT]]*3 + [[LEFT, RIGHT]]*5 + [[]]*7)
        plan = FacePlan([(0, samples)], 16/9, 2)
        graph = smart_face_filter(plan, 864, fps)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"test.mp4"
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i",
                            f"testsrc2=s=160x90:r={fps}:d=2","-filter_threads","1","-vf",graph,
                            "-threads","2","-c:v","libx264","-preset","ultrafast",str(path)],
                           timeout=50, capture_output=True, check=True)
            probe = subprocess.run(["ffprobe","-v","error","-show_streams","-of","json",str(path)],
                                   capture_output=True, check=True)
            video = json.loads(probe.stdout)["streams"][0]
            self.assertEqual((video["width"],video["height"],video["sample_aspect_ratio"]), (1080,864,"1:1"))
            self.assertEqual(video["r_frame_rate"],fps)
            self.assertEqual(int(video["nb_frames"]),120)


if __name__ == "__main__":
    unittest.main()
