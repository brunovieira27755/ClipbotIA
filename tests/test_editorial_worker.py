"""Unit tests for editorial selection without external credentials, video or Whisper downloads."""
import unittest
from worker.editorial import select_contextual_clips, write_srt, rank_with_gpt
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch

class EditorialTests(unittest.TestCase):
    def setUp(self):
        self.segments = [
            {"start":0,"end":7,"text":"Vamos falar sobre o que aconteceu hoje."},
            {"start":7,"end":15,"text":"Eu fui lá porque precisava resolver isso."},
            {"start":15,"end":25,"text":"Mas aconteceu uma virada inesperada!"},
            {"start":25,"end":35,"text":"Então esperamos a resposta da equipe."},
            {"start":35,"end":45,"text":"E finalmente descobri a verdade."},
            {"start":45,"end":58,"text":"O resultado foi incrível, agora está tudo explicado."},
            {"start":59,"end":72,"text":"Um segundo assunto sem relação ao anterior."},
            {"start":72,"end":87,"text":"E esse segundo assunto também terminou."}
        ]
    def test_contextual_boundaries_and_non_overlap(self):
        result=select_contextual_clips(self.segments,90,2,30)
        self.assertTrue(result)
        self.assertLessEqual(len(result),2)
        for c in result:
            self.assertTrue(0<=c["start"]<c["end"]<=90)
            self.assertGreaterEqual(c["end"]-c["start"],70)
            self.assertLessEqual(c["end"]-c["start"],90)
            self.assertNotIn("random",c["reason"])
        for a,b in zip(result,result[1:]):
            self.assertLessEqual(a["end"],b["start"]+0.01)
    def test_missing_speech_not_random_cut(self):
        with self.assertRaises(RuntimeError):
            select_contextual_clips([],80,1,60)
    def test_short_speech_is_not_padded_to_70s(self):
        short=[{"start":0,"end":13,"text":"Por que isso aconteceu?"},
               {"start":13,"end":32,"text":"Porque tivemos um atraso e resolvemos."}]
        with self.assertRaisesRegex(RuntimeError,"70"):
            select_contextual_clips(short,300,3,80)
    def test_topic_switch_is_not_merged_for_duration(self):
        a=[{"start":float(i*10),"end":float(i*10+9),
             "text":"Mudando de assunto, um novo tema." if i==4 else
             "Explicamos a situação e chegamos a uma conclusão."} for i in range(9)]
        with self.assertRaises(RuntimeError):
            select_contextual_clips(a,90,2,80)
    def test_srt_is_relative_to_clip(self):
        with TemporaryDirectory() as d:
            p=Path(d)/"cap.srt"
            write_srt(self.segments,10,40,p)
            content=p.read_text(encoding="utf-8")
            self.assertIn("-->",content)
            self.assertIn("00:00:",content)
    def test_gpt_off_does_not_call_remote(self):
        candidates=select_contextual_clips(self.segments,90,1,50)
        with patch.dict("os.environ",{"RABBIT_GPT_ENABLED":"0"}):
            self.assertEqual(rank_with_gpt(candidates,self.segments),candidates)
if __name__=="__main__":
    unittest.main()
