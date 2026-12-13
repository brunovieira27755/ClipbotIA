import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from app import main,projects

class OneOffStudioAccess(unittest.TestCase):
    def test_normal_buyer_gets_upload_path_without_subscription_and_no_social_upgrade(self):
        uid="00000000-0000-4000-8000-000000000003"
        me={"id":uid,"email":"synthetic-buyer@example.test"}
        uploaded=[]
        def db(path,params=None,*,payload=None,method="GET"):
            if path.endswith("infinitepay_studio_balance"):
                self.assertEqual(payload,{"p_user":uid})
                return {"offer":"essencial","minutes":820,"expires_at":"2027-01-12T20:00:00Z"}
            if path.endswith("/projects") and method=="POST":
                uploaded.append(payload)
                return [payload]
            raise AssertionError(path)
        with (patch.dict("os.environ",{"RABBIT_INFINITEPAY_STUDIO_ENABLED":"1"}),
              patch.object(main,"verified_user",return_value=(me,"fixture-token")),
              patch.object(main,"supabase_request",return_value=[]),
              patch.object(projects,"service",side_effect=db),
              patch.object(projects,"worker_available",return_value=True),
              patch("app.asaas_live.pilot_offer",return_value=None)):
            c=TestClient(main.app)
            account=c.get("/api/me").json()
            self.assertTrue(account["studio_access"])
            self.assertFalse(account["subscription_active"])
            self.assertEqual(account["available_minutes"],820)
            p=c.post("/api/projects",json={"title":"Projeto sintético","source_size_bytes":50500000})
            self.assertEqual(p.status_code,201)
            self.assertEqual(len(p.json()["source_parts"]),2)
            self.assertTrue(uploaded[0]["source_path"].startswith(uid+"/"))
            self.assertEqual(c.get("/api/social/connection").status_code,403)

    def test_oneoff_flag_off_does_not_change_legacy_access_or_call_new_schema(self):
        with (patch.dict("os.environ",{"RABBIT_INFINITEPAY_STUDIO_ENABLED":"0"}),
              patch.object(main,"verified_user",return_value=({"id":"fixture"},"fixture-token")),
              patch.object(main,"supabase_request",return_value=[]),
              patch.object(projects,"service") as db,
              patch("app.asaas_live.pilot_offer",return_value=None)):
            c=TestClient(main.app)
            self.assertFalse(c.get("/api/me").json()["studio_access"])
            self.assertEqual(c.post("/api/projects",json={"title":"Não comprou","source_size_bytes":4096}).status_code,403)
            db.assert_not_called()
