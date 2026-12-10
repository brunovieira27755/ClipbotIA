import unittest
from unittest.mock import Mock,patch
from uuid import UUID,uuid5
from fastapi import HTTPException
from app import social
from worker import publication
import social_provider

uid=str(UUID(int=150))
cid="UC"+"A"*22
profile="rabbit-qa-private-verified"
upstream="existing-test-profile"
env={"RABBIT_PRIVATE_SOCIAL_PILOT":"1","RABBIT_YOUTUBE_QA_USER_ID":uid,
     "RABBIT_YOUTUBE_QA_CHANNEL":cid,"RABBIT_YOUTUBE_QA_PROFILE":profile,
     "RABBIT_YOUTUBE_QA_PROVIDER_KEY":"mock-testing-key","RABBIT_YOUTUBE_QA_PROVIDER_PROFILE":upstream}
user={"id":uid,"role":"authenticated","is_anonymous":False,
      "email_confirmed_at":"2024-01-01T00:00:00Z"}
conn={"id":str(UUID(int=20)),"profile":profile,"networks":["youtube"],
      "accounts":{"youtube":{"id":cid,"label":"Canal autorizado"}}}
output=uuid5(UUID(uid),"rabbit-social-test-output-v1")

class GuestPilotTest(unittest.TestCase):
    def test_other_account_and_unverified_denied(self):
        with patch.dict("os.environ",env):
            for rejected in [dict(user,id=str(UUID(int=151))),dict(user,email_confirmed_at=None),dict(user,is_anonymous=True)]:
                self.assertIsNone(social.qa_access(rejected))
            self.assertIsNotNone(social.qa_access(user))

    def test_connection_and_queue_do_not_expose_master_key(self):
        profiles=[{"profile":upstream,"accounts":{"youtube":cid},"labels":{"youtube":"Canal autorizado"}}]
        with patch.dict("os.environ",env),patch.object(social,"customer",return_value=(user,{})),patch.object(social,"available",return_value=profiles),patch.object(social,"service",side_effect=[[],1,[conn],1,[conn]]) as db:
            self.assertEqual(social.qa_connect(None),{"saved":True})
            self.assertEqual(db.call_args.args[0],"/rest/v1/rpc/studio_connect_private_youtube_qa")
            self.assertEqual(db.call_args.kwargs["payload"]["p_channel"],cid)
            req=social.PrivatePilot(output_id=output,connection_id=UUID(conn["id"]),mode="youtube_private",account=cid,consent=True)
            self.assertEqual(social.private_pilot(req,None),{"scheduled":1,"mode":"youtube_private"})
            self.assertEqual(social.connection(None),{"connection":conn,"private_pilot":True,"managed_youtube_pilot":True})

    def test_wrong_provider_channel_and_legacy_schedule_rejected(self):
        with patch.dict("os.environ",env),patch.object(social,"customer",return_value=(user,{})),patch.object(social,"available",return_value=[{"profile":upstream,"accounts":{"youtube":"UC"+"B"*22}}]),patch.object(social,"service") as db:
            for func,args in ((social.qa_connect,(None,)),(social.schedule,(social.Schedule(output_id=output,connection_id=UUID(conn["id"])),None))):
                with self.assertRaises(HTTPException):
                    func(*args)
            db.assert_not_called()

    def test_worker_fails_closed_without_sending(self):
        sign=Mock()
        job={"status":"queued","profile":profile,"network":"youtube","account":cid,
             "path":uid+"/p/j/rabbit-test-v1.mp4","delivery_mode":"youtube_private"}
        with patch.dict("os.environ",env),patch.object(social_provider,"submit") as submit:
            for bad in [{"delivery_mode":"legacy"},{"account":"UC"+"B"*22},{"path":"wrong/p/j/rabbit-test-v1.mp4"},{"network":"tiktok"}]:
                self.assertEqual(publication.deliver(dict(job,**bad),sign),"cancelled")
            sign.assert_not_called()
            submit.assert_not_called()

    def test_only_mapped_upstream_profile_receives_verified_private_job(self):
        sign=Mock(return_value="https://example.invalid/test")
        job={"id":"fixture","status":"queued","profile":profile,"network":"youtube","account":cid,
             "path":uid+"/p/j/rabbit-test-v1.mp4","delivery_mode":"youtube_private","duration_seconds":12,
             "title":"QA", "key":"mock-testing-key"}
        with patch.dict("os.environ",env),patch.object(social_provider,"profiles",
            return_value=[{"profile":upstream,"accounts":{"youtube":cid}}]),patch.object(social_provider,"call",
            return_value={"request_id":"fixture","success":True}) as wire:
            self.assertEqual(publication.deliver(job,sign),"submitted")
            self.assertEqual(wire.call_args.args[2]["user"],upstream)
            self.assertEqual(wire.call_args.args[2]["privacyStatus"],"private")

    def test_profile_handle_is_not_identity_proof_without_native_match(self):
        snap={"accounts":{"youtube":"@qa_example"},"labels":{"youtube":"@qa_example"}}
        for channel_id,handle,want in [(cid,"@QA_example",True),("UC"+"B"*22,"@qa_example",False),(cid,"@wrong",False)]:
            with patch.object(social_provider,"call",return_value={
                "success":True,"channel":{"id":channel_id,"snippet":{"customUrl":handle}},
            }) as wire:
                self.assertEqual(social_provider.youtube_target_matches("mock",upstream,cid,snap),want)
                self.assertEqual(wire.call_args.args[1],"/uploadposts/youtube/channel?user="+upstream)
