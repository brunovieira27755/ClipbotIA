import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from worker.captions import portrait_cues, write_portrait_caption_ass
from worker.framing import podcast_crop_factor
from worker.editorial import pane_filter


class CompactStudioCaptionsTests(unittest.TestCase):
    def test_full_untimed_sentence_is_not_a_wall_or_truncated(self):
        text = ("Esta é uma fala comprida que continua até o fim sem virar "
                "uma parede de texto. Todas as palavras precisam ficar.")
        cues = portrait_cues([{"start":0, "end":7,"text":text}],0,7)
        self.assertGreater(len(cues),1)
        self.assertEqual(" ".join(x["text"] for x in cues),text)
        self.assertTrue(all(len(x["lines"])<=2 and all(len(line)<=32 for line in x["lines"]) for x in cues))
        self.assertEqual(cues[0]["start"],0)
        self.assertEqual(cues[-1]["end"],7)

    def test_connected_caption_text_does_not_become_ass_commands(self):
        cue = {"start":0,"end":1,"lines":(r"Teste {\fs999}.","Continua aqui.")}
        with tempfile.TemporaryDirectory() as tmp:
            ass=Path(tmp)/"captions.ass"
            self.assertTrue(write_portrait_caption_ass([cue],0,1,ass))
            doc=ass.read_text("utf-8-sig")
            self.assertIn("PlayResX: 1080\nPlayResY: 1920",doc)
            self.assertIn(r"Teste ｛＼fs999｝.\NContinua aqui.",doc)
            self.assertNotIn(r"{\fs999}",doc)

    def test_close_framing_does_not_zoom_already_tight_or_uncertain(self):
        self.assertEqual(podcast_crop_factor([.41]*10),.925)
        self.assertEqual(podcast_crop_factor([.42]*9+[.68]),1)
        self.assertEqual(podcast_crop_factor([.42]*7+[None]*3),1)
        self.assertEqual(podcast_crop_factor([.1]*10),1)
        self.assertEqual(podcast_crop_factor(None),1)
        self.assertIn("crop@face",pane_filter(1920,track=True,crop_factor=.925))
        self.assertEqual(pane_filter(864),pane_filter(864,crop_factor=1))

    @unittest.skipUnless(shutil.which("ffmpeg"),"requires FFmpeg with libass")
    def test_caption_pixels_match_reference_safe_zone(self):
        with tempfile.TemporaryDirectory() as tmp:
            ass=Path(tmp)/"captions.ass"
            write_portrait_caption_ass([{"start":0,"end":1,"lines":("fiz 26 gols,",)}],0,1,ass)
            frame=subprocess.check_output(["ffmpeg","-v","error","-f","lavfi","-i",
                "color=black:s=1080x1920:r=1","-filter_threads","1","-vf","ass=captions.ass,scale=360:640",
                "-frames:v","1","-pix_fmt","gray","-f","rawvideo","-"],cwd=tmp,timeout=30)
            bright=[(i%360,i//360) for i,x in enumerate(frame) if x>=190]
            self.assertTrue(bright)
            xs,ys=zip(*bright)
            self.assertTrue(8<=max(ys)-min(ys)+1<=16,(min(ys),max(ys)))
            self.assertTrue(475<=min(ys)<max(ys)<=503,(min(ys),max(ys)))
            self.assertTrue(174<=(min(xs)+max(xs))/2<=186)
