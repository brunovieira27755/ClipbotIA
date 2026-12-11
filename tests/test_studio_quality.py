"""Reference regressions for PT-BR clipping; no private videos or external service."""
import re
import tempfile
import unittest
from pathlib import Path

from worker.captions import context_in_cut, portrait_cues
from worker.editorial import select_contextual_clips, write_srt
from worker.framing import write_camera


def word(a, b, text):
    return {"start":a,"end":b,"text":text}


class PortraitCaptionTests(unittest.TestCase):
    def test_manual_trim_exports_only_measured_words_inside_cut(self):
        utterance = word(9.6,14.4,"Antes A edição ficou pronta. Depois")
        utterance["words"] = [word(9.6,10.2,"Antes"),word(10.25,10.45,"A"),
                              word(10.46,10.95,"edição"),word(11,11.35,"ficou"),
                              word(11.4,11.85,"pronta."),word(13.8,14.4,"Depois")]
        cues = portrait_cues([utterance],10.2,14)
        self.assertEqual([x["text"] for x in cues], ["A edição ficou pronta."])
        self.assertEqual((cues[0]["start"],cues[0]["end"]),(10.25,11.85))
        self.assertFalse(portrait_cues([word(8,11,"Trecho sem posição por palavra.")],10,12))
        self.assertEqual([s["text"] for s in context_in_cut([utterance],10.2,14)], ["A edição ficou pronta."])

    def test_wraps_readable_lines_and_keeps_punctuation_without_spaces(self):
        words = "A primeira edição finalmente ficou muito boa !".split()
        row = word(0,4.4," ".join(words))
        row["words"] = [word(i*.45,i*.45+.38,w) for i,w in enumerate(words)]
        cues = portrait_cues([row],0,5)
        self.assertEqual(len(cues),1)
        self.assertEqual(len(cues[0]["lines"]),2)
        self.assertTrue(all(len(line)<=32 for line in cues[0]["lines"]))
        self.assertEqual(cues[0]["text"],"A primeira edição finalmente ficou muito boa!")
        with tempfile.TemporaryDirectory() as td:
            path = Path(td)/"clip.srt"
            write_srt(cues,0,5,path)
            self.assertIn("\n".join(cues[0]["lines"]),path.read_text(encoding="utf8"))

    def test_breaks_at_real_silence_and_never_overlaps(self):
        a = word(0,3,"Abertura. Desfecho.")
        a["words"] = [word(0,.6,"Abertura."), word(1.7,2.4,"Desfecho.")]
        b = word(2.2,2.7,"Outra fala.")
        cues = portrait_cues([a,b],0,3)
        self.assertEqual([x["text"] for x in cues],["Abertura.","Desfecho.","Outra fala."])
        self.assertEqual(cues[0]["end"],.6)
        self.assertEqual(cues[1]["end"],cues[2]["start"])


class NarrativeSelectionTests(unittest.TestCase):
    def test_overlap_is_not_counted_twice_as_dialogue(self):
        rows = [word(0,19,"A história começa na aldeia."),word(0,19,"Uma repetição da janela anterior."),
                word(0,19,"Outra fala sobreposta."),word(79,80,"A história acabou.")]
        with self.assertRaisesRegex(RuntimeError,"Não há diálogo completo"):
            select_contextual_clips(rows,80)

    def test_avoid_ending_on_a_dangling_connective(self):
        rows = [word(0,40,"Uma história começa."),word(40,80,"O professor respondeu que..."),
                word(80,86,"A demonstração só começa amanhã.")]
        cut, = select_contextual_clips(rows,86)
        self.assertEqual(cut["end"],86)

    def test_prefer_opening_that_explains_its_subject(self):
        rows = [word(0,5,"Isso aconteceu ontem."),word(5,42,"O professor apresentou o laboratório."),
                word(42,83,"A turma encerrou a demonstração.")]
        cut, = select_contextual_clips(rows,83)
        self.assertEqual(cut["start"],5)


class FramingTests(unittest.TestCase):
    def commands(self, points, length):
        with tempfile.TemporaryDirectory() as td:
            filename = Path(td)/"camera.txt"
            write_camera(points,length,filename)
            return [(float(t),float(x)) for t,x in re.findall(
                r"([\d.]+) crop@face x iw\*([\d.]+)", filename.read_text())]

    def test_hold_small_bbox_wobble(self):
        self.assertEqual(self.commands([((.50,.5,.4),False),((.51,.5,.4),False),
                            ((.49,.5,.4),False),((.50,.5,.4),False)],1),[(0,.5)])

    def test_pan_limit_but_real_scene_cut_resets_instantly(self):
        rows = self.commands([((.20,.5,.4),False),((.80,.5,.4),False),
                              ((.70,.5,.4),True),((.70,.5,.4),False)],1)
        self.assertGreater(len(rows),3)
        self.assertTrue(all(abs(x-y)<.023 for (_,x),(t,y) in zip(rows,rows[1:]) if t<.5))
        self.assertIn((.5,.7),rows)
