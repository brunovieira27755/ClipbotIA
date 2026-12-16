from unittest import TestCase
from unittest.mock import patch
from fastapi.testclient import TestClient
from app import main, projects

UID = "00000000-0000-4000-8000-000000000047"

class WelcomeMinutesTest(TestCase):
    def setUp(self):
        self.client = TestClient(main.app)
        self.enterContext(patch.dict("os.environ", {
            "RABBIT_INFINITEPAY_STUDIO_ENABLED":"1","RABBIT_WELCOME_MINUTES_ENABLED":"1",
        }, clear=True))
        self.user = {"id":UID, "email":"fixture@example.invalid","is_anonymous":False}
        self.enterContext(patch.object(main, "verified_user", side_effect=lambda _: (self.user,"fixture")))
        self.enterContext(patch.object(main, "supabase_request", return_value=[]))
        self.enterContext(patch.object(projects, "worker_available", return_value=True))
        self.enterContext(patch("app.asaas_live.pilot_offer", return_value=None))
        self.left, self.paid, self.claims = 10, None, []
        self.enterContext(patch.object(projects, "service", side_effect=self.rpc))

    def rpc(self, path, params=None, payload=None, method="GET"):
        if path.endswith("rabbit_claim_welcome_minutes"):
            self.assertEqual(payload["p_user"], UID)
            self.claims.append(payload["p_issue"])
            return self.left
        if path.endswith("infinitepay_studio_balance"):
            return self.paid
        if path.endswith("/projects") and method=="POST":
            self.assertEqual(payload["user_id"], UID)
            return [payload]
        raise AssertionError(path)

    def test_new_account_can_edit_without_payment_or_publishing(self):
        account = self.client.get("/api/me").json()
        self.assertEqual((account["plan"],account["available_minutes"],account["welcome_minutes_remaining"]),("welcome",10,10))
        self.assertTrue(account["studio_access"])
        self.assertFalse(account["oneoff_active"])
        self.assertFalse(account["subscription_active"])
        self.assertEqual(self.client.post("/api/projects",json={"title":"Teste de boas-vindas","source_size_bytes":4096}).status_code,201)
        self.assertEqual(self.client.get("/api/social/connection").status_code,403)

    def test_old_account_and_anonymous_do_not_get_access(self):
        self.left = None
        self.assertFalse(self.client.get("/api/me").json()["studio_access"])
        self.claims.clear()
        self.user["is_anonymous"] = True
        self.assertFalse(self.client.get("/api/me").json()["studio_access"])
        self.assertEqual(self.claims,[])

    def test_paid_balance_unchanged_plus_remaining_trial(self):
        self.left = 4.25
        self.paid = dict(offer="starter", minutes=60, expires_at=None)
        account = self.client.get("/api/me").json()
        self.assertTrue(account["oneoff_active"])
        self.assertEqual((account["plan"],account["available_minutes"]),("starter",64.25))

    def test_consumed_trial_retains_own_project_access_but_cannot_start_new_job(self):
        self.left = 0
        self.assertTrue(self.client.get("/api/me").json()["studio_access"])
        self.assertEqual(self.client.post("/api/projects",json={"title":"Teste de boas-vindas","source_size_bytes":4096}).status_code,403)

    def test_pausing_does_not_remove_existing_balance(self):
        with patch.dict("os.environ", {"RABBIT_WELCOME_MINUTES_ENABLED":"paused"}):
            self.assertEqual(self.client.get("/api/me").json()["available_minutes"],10)
        self.assertEqual(self.claims,[False])
