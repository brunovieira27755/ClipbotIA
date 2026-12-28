"""Editorial regression cases without real accounts, speech services or uploads."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch
from urllib.error import HTTPError
from uuid import UUID
import os
import shutil
import subprocess

from pydantic import ValidationError
from app import projects
from worker import editorial, publication, studio
from worker.captions import corrected_speech


class RabbitEditing(TestCase):
    def test_first_seconds_rank_without_moving_the_original_boundaries(self):
        def aligned(start, text, step=.5):
            return dict(start=start, end=start+40, text=text, words=[
                dict(start=start+i*step, end=start+(i+1)*step, text=token)
                for i,token in enumerate(text.split())])
        weak=aligned(0, "Bom, bom, vou contar como foi.")
        specific=aligned(100, "Eu perdi tudo em três dias.")
        self.assertLess(editorial._opening_adjustment(weak),0)
        self.assertGreater(editorial._opening_adjustment(specific),0)
        self.assertEqual(editorial._opening_adjustment(aligned(0,specific["text"],2)),0)
        self.assertEqual(editorial._opening_adjustment(dict(specific,words=[])),0)
        self.assertEqual(editorial._opening_adjustment(dict(specific,text="Outra fala.")),0)
        uncertain=aligned(100,specific["text"])
        uncertain["words"][0]["confidence"]=.2
        self.assertEqual(editorial._opening_adjustment(uncertain),0)
        rows=[weak,aligned(40,"Recuperei meu negócio."),specific,aligned(140,"Recuperei meu negócio.")]
        pick=editorial.select_contextual_clips(rows,180)
        self.assertEqual([(c["start"],c["end"]) for c in pick],[(100,180)])
        both=editorial.select_contextual_clips(rows,180,count=2)
        self.assertEqual([(c["start"],c["end"]) for c in both],[(0,80),(100,180)])

    def test_topics_and_exchanges_change_selection(self):
        def row(i, text):
            return dict(start=i*40,end=i*40+40,text=text)
        rows=[row(0,"O museu abriu."),row(1,"A obra foi exibida."),
              row(3,"O crédito chegou via Pix?"),row(4,"Sim, chegou ontem.")]
        self.assertEqual(editorial.select_contextual_clips(rows,200,brief="credito PIX")[0]["start"],120)
        self.assertEqual(editorial.select_contextual_clips(rows,200,brief="pergunta e resposta")[0]["start"],120)
        self.assertEqual(editorial.select_contextual_clips(rows,200,brief="museu obra exibida")[0]["start"],0)

    def test_review_redacts_outside_segments_and_word_metadata(self):
        job=UUID(int=12)
        data={"expires_at":"x","candidates":[{"start":10,"end":90}],
              "transcript":[{"start":9,"end":12,"text":"antes"},
                            {"start":12.025,"end":22.05,"text":"Nome","words":[
                                {"confidence":.1,"text":"Nome","extra":"unused"}]},
                            {"start":80,"end":95,"text":"depois"}]}
        with patch.object(projects,"editor_customer",return_value=({"id":"owner"},{})), \
                patch.object(projects,"service",return_value=[data]) as db:
            result=projects.plan(job,"auth")
            self.assertEqual(db.call_args.args[1]["user_id"],"eq.owner")
            self.assertEqual(db.call_args.args[1]["job_id"],"eq."+str(job))
            self.assertNotIn("transcript",result)
            self.assertEqual(result["candidates"][0]["lines"],[
                dict(start_ms=12025,end_ms=22050,text="Nome",check=True)])

    def test_hook_uses_real_sentence_onsets_and_falls_back_without_alignment(self):
        bounds=dict(start=5,end=86)
        seg=dict(start=6,end=18,text="Oi! Perdi tudo.",words=[
            dict(start=6,end=7,text="Oi!"),dict(start=7.425,end=8,text="Perdi"),
            dict(start=8,end=9,text="tudo.",confidence=.25)])
        self.assertEqual(projects.review_lines(bounds,[seg]),[
            dict(start_ms=6000,end_ms=7000,text="Oi!",check=False),
            dict(start_ms=7425,end_ms=9000,text="Perdi tudo.",check=True)])
        for broken in [dict(seg,words=[]),dict(seg,text="Oi! Perdi quase tudo.")]:
            lines=projects.review_lines(bounds,[broken])
            self.assertEqual(len(lines),1)
            self.assertEqual(lines[0]["start_ms"],6000)

    def test_terms_are_bounded_literal_and_do_not_cascade(self):
        for terms in [{"a":"{tag}"},{"a":"b","A":"c"},{"a":"x"*29},{str(k):"x" for k in range(21)}]:
            with self.assertRaises(ValidationError):
                projects.StudioSettings(caption_terms=terms)
        rows=[dict(text="NEIMAR, neimarinho.",words=[dict(text="Neimar,",start=1,end=2)])]
        copy=corrected_speech(rows,{"neimar":"Neymar","Neymar":"Outro"})
        self.assertEqual(copy[0]["text"],"Neymar, neimarinho.")
        self.assertEqual(copy[0]["words"],[dict(text="Neymar,",start=1,end=2)])
        self.assertEqual(rows[0]["words"][0]["text"],"Neimar,")

    def test_missing_confirmation_never_repeats_upload(self):
        absent=HTTPError("https://example.invalid",404,"missing",None,None)
        job=dict(status="sending",key="test",id="sample",attempt=2)
        with patch.object(publication.provider,"submit") as submit, \
                patch.object(publication.provider,"status",side_effect=[absent,"not_found","completed"]), \
                patch.object(publication.provider,"status_payload",side_effect=absent), \
                patch.dict(os.environ,{"RABBIT_PRIVATE_SOCIAL_PILOT":"1"}):
            for expected in ["sending","sending","completed"]:
                self.assertEqual(publication.deliver(job,None),expected)
            pilot=dict(job,delivery_mode="youtube_private",network="youtube",duration_seconds=30)
            self.assertEqual(publication.deliver(pilot,None),"sending")
            self.assertEqual(publication.deliver(dict(pilot,attempt=5),None),"unconfirmed")
            submit.assert_not_called()

    @skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"needs FFmpeg")
    def test_duo_export_order_timing_and_subtitles(self):
        with TemporaryDirectory() as td:
            src=Path(td)/"source.mp4"
            out=Path(td)/"cut.mp4"
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i",
                "color=blue:s=640x360:r=24,drawbox=x=0:y=0:w=320:h=360:color=red:t=fill",
                "-f","lavfi","-i","sine=frequency=440","-t","2","-c:v","libx264","-c:a","aac",str(src)],
                check=True,timeout=30)
            settings=projects.StudioSettings(layout="duo",caption="classic",normalize_audio=False,
                                             caption_terms={"neimar":"Neymar"}).model_dump()
            rows=[dict(start=.25,end=1.25,text="Neimar.",words=[dict(start=.25,end=1.25,text="Neimar.")])]
            original=studio.write_portrait_caption_ass
            tracks=[]
            def capture(cues,start,end,path):
                ok=original(cues,start,end,path)
                tracks.append(path.read_text(encoding="utf-8-sig"))
                return ok
            with patch.object(studio,"write_portrait_caption_ass",side_effect=capture):
                report=studio.render(src,None,None,out,dict(start=0,end=1.8,reason="teste"),rows,
                                     settings,studio.probe_source(src),"local",{})
            self.assertIn("Neymar.",tracks[0])
            self.assertIn("00:00:00,250 --> 00:00:01,250",report["subtitles"])
            self.assertIn("Neymar.",report["subtitles"])
            self.assertEqual(report["transcript"],"Neimar.")
            meta=studio.probe_source(out)
            self.assertEqual((meta["display_width"],meta["display_height"],meta["fps_ratio"]),(1080,1920,"24/1"))
            self.assertTrue(meta["audio_present"])
            rgb=subprocess.check_output(["ffmpeg","-v","error","-i",str(out),"-frames:v","1","-vf",
                "scale=16:32","-pix_fmt","rgb24","-f","rawvideo","-"],timeout=20)
            top,bottom=[(y*16+8)*3 for y in (8,24)]
            self.assertGreater(rgb[top],200)
            self.assertGreater(rgb[bottom+2],200)
