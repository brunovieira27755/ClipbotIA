import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from app.main import app
from app import projects,social
from worker.publication import deliver

UID="15000000-0000-4000-9000-000000000001"
OUT="15000000-0000-4000-9000-000000000002"

class PaidStudioTests(unittest.TestCase):
    def test_studio_needs_subscription_and_records_choices(self):
        with TestClient(app) as client:
            self.assertIn(client.get("/api/outputs/"+OUT+"/review").status_code,(401,403))
            with patch.object(projects,"customer",return_value=({"id":UID},{})),patch.object(projects,"service",return_value=[]) as db:
                response=client.post("/api/projects",json={"title":"Live","source_size_bytes":9000,"music_bytes":4000,
                    "studio_settings":{"layout":"gameplay","requested_clips":9,"clip_duration_target":85,"caption":"dynamic"}})
                self.assertEqual(response.status_code,201,response.text)
                self.assertIn(UID,response.json()["music_url"])
                saved=db.call_args.kwargs["payload"]
                self.assertEqual(saved["studio_settings"]["requested_clips"],9)
                self.assertEqual(saved["user_id"],UID)
                self.assertIsNone(saved["studio_settings"]["publication_connection"])
            with patch.object(projects,"customer",return_value=({"id":UID},{})),patch.object(projects,"service",return_value=[]) as db:
                self.assertEqual(client.get("/api/outputs/"+OUT+"/review").status_code,404)
                self.assertEqual(db.call_args.args[1]["user_id"],"eq."+UID)

    def test_connection_validates_account_and_never_returns_key(self):
        profiles=[{"profile":"test","accounts":{"youtube":"abc"}}]
        with TestClient(app) as client,patch.object(social,"customer",return_value=({"id":UID},{})),\
                patch.object(social,"available",return_value=profiles),patch.object(social,"service") as db:
            payload={"profile":"test","networks":["instagram"],"key":"fixture-only"}
            self.assertEqual(client.put("/api/social/connection",json=payload).status_code,422)
            db.assert_not_called()
            payload["networks"]=["youtube"]
            self.assertEqual(client.put("/api/social/connection",json=payload).json(),{"saved":True})
            self.assertEqual(db.call_args.kwargs["payload"]["p_user"],UID)

    def test_dispatch_once_and_confirm_without_resending(self):
        job={"key":"test-key","id":OUT,"profile":"my-profile","network":"youtube","account":"abc",
             "path":"fixture.mp4","status":"queued","title":"Corte"}
        with patch("social_provider.profiles",return_value=[{"profile":"my-profile","accounts":{"youtube":"abc"}}]),\
                patch("social_provider.submit",return_value={"request_id":OUT}) as submit,\
                patch("social_provider.status",return_value="completed"):
            self.assertEqual(deliver(job,lambda path:"https://example.invalid/signed"),"submitted")
            self.assertEqual(deliver(dict(job,status="sending"),None),"completed")
            self.assertEqual(deliver(dict(job,account="changed"),None),"cancelled")
            submit.assert_called_once()
