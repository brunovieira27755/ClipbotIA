import unittest
from unittest.mock import Mock, patch
from uuid import UUID
from fastapi import HTTPException
from urllib.error import HTTPError
from app import social
from worker import publication
import social_provider as provider

PROFILE=[{"profile":"fixture","accounts":{"tiktok":"owner","youtube":"owner"}}]
JOB={"id":"fixture-job-1","status":"queued","network":"tiktok","delivery_mode":"tiktok_inbox",
     "duration_seconds":12,"profile":"fixture","account":"owner","key":"fixture-key","title":"Teste privado","path":"fake/test.mp4"}

class SocialPrivatePilotTests(unittest.TestCase):
    def test_tiktok_draft_in_request_and_link_does_not_mark_public(self):
        job=dict(JOB); sign=Mock(return_value="https://storage.invalid/test.mp4")
        with patch.dict("os.environ",{"RABBIT_PRIVATE_SOCIAL_PILOT":"1"}),patch.object(provider,"profiles",return_value=PROFILE),patch.object(provider,"call",return_value={"request_id":job["id"],"success":True}) as wire:
            self.assertEqual(publication.deliver(job,sign),"submitted")
            _,_,fields,key=wire.call_args.args
            self.assertEqual(key,job["id"])
            self.assertEqual(fields["post_mode"],"MEDIA_UPLOAD")
            self.assertEqual(fields["tiktok_upload_to_draft"],"true")
            self.assertEqual(fields["external_id"],job["id"])
            self.assertNotIn("privacy_level",fields)
        for result,want in (
            ({"success":True,"fallback_to_inbox":True,"post_url":"Video sent to Inbox (No Public URL)"},"needs_creator"),
            ({"success":True,"post_url":None},"verify_account"),
            ({"success":True,"post_url":"https://www.tiktok.com/@owner/video/1234567890"},"unconfirmed"),
            ({"success":False,"status":"failed"},"unconfirmed"),
            ({"success":False,"status":"skipped"},"failed"),
        ):
            payload={"request_id":job["id"],"status":"completed","results":[{"platform":"tiktok",**result}]}
            with patch.dict("os.environ",{"RABBIT_PRIVATE_SOCIAL_PILOT":"1"}),patch.object(provider,"status_payload",return_value=payload),patch.object(provider,"submit") as send:
                self.assertEqual(publication.deliver(dict(job,status="submitted"),sign),want)
                send.assert_not_called()
        sign.assert_called_once()

    def test_youtube_private_no_publish_time_and_incompatible_fails(self):
        job=dict(JOB,network="youtube",delivery_mode="youtube_private")
        with patch.object(provider,"call") as wire:
            provider.submit(job,"https://storage.invalid/fake.mp4")
            fields=wire.call_args.args[2]
            self.assertEqual(fields["privacyStatus"],"private")
            self.assertNotIn("youtube_publish_at",fields)
            with self.assertRaises(ValueError):
                provider.submit(dict(job,network="instagram"),"https://storage.invalid/fake.mp4")
            wire.assert_called_once()

    def test_no_submit_disabled_bad_target_or_uncertain(self):
        with patch.object(provider,"submit") as send,patch.object(provider,"profiles",return_value=PROFILE),patch.object(provider,"status_payload",side_effect=HTTPError("https://example.invalid",404,"missing",None,None)):
            with patch.dict("os.environ",{"RABBIT_PRIVATE_SOCIAL_PILOT":"0"}):
                self.assertEqual(publication.deliver(JOB,Mock()),"cancelled")
            with patch.dict("os.environ",{"RABBIT_PRIVATE_SOCIAL_PILOT":"1"}):
                self.assertEqual(publication.deliver(dict(JOB,status="sending"),Mock()),"unconfirmed")
                self.assertEqual(publication.deliver(dict(JOB,account="wrong"),Mock()),"cancelled")
                self.assertEqual(publication.deliver(dict(JOB,duration_seconds=61),Mock()),"unconfirmed")
            send.assert_not_called()

    def test_requires_verified_owner_and_server_switch(self):
        req=social.PrivatePilot(output_id=UUID(int=1),connection_id=UUID(int=2),mode="tiktok_inbox",account="owner",consent=True)
        with patch.object(social,"customer",return_value=({"id":"fixture"},{})),patch.object(social,"service",return_value=1) as db,patch.object(social,"is_owner",return_value=True) as owner:
            with patch.dict("os.environ",{"RABBIT_PRIVATE_SOCIAL_PILOT":"0"}): 
                with self.assertRaises(HTTPException) as rejected:social.private_pilot(req,None)
                self.assertEqual(rejected.exception.status_code,404)
            with patch.dict("os.environ",{"RABBIT_PRIVATE_SOCIAL_PILOT":"1"}):
                owner.return_value=False
                with self.assertRaises(HTTPException) as rejected:social.private_pilot(req,None)
                self.assertEqual(rejected.exception.status_code,404)
                db.assert_not_called()
                owner.return_value=True
                self.assertEqual(social.private_pilot(req,None),{"scheduled":1,"mode":"tiktok_inbox"})
                self.assertEqual(db.call_args.kwargs["payload"]["p_account"],"owner")
