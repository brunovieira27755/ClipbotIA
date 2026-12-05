"""Owner console integration: real HTTP handlers, fake external providers."""
import io
import json
import os
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient
from app import main, projects

OWNER = "11111111-1111-4111-8111-111111111111"
OTHER = "22222222-2222-4222-8222-222222222222"
OWNER_EMAIL = "conta@rabbitdesign.com.br"
AUTH = {"Authorization": "Bearer synthetic-owner-token"}
PAYLOAD = {"claim_id": OTHER, "provider_payment_id": "synthetic-1234",
           "amount_cents": 10000, "confirmed_email": "qa@example.invalid"}


def owner_user(**overrides):
    return {"id": OWNER, "email": OWNER_EMAIL, "role": "authenticated",
            "is_anonymous": False, "email_confirmed_at": "2025-01-01T00:00:00Z",
            "identities": [{"provider":"google","user_id": OWNER}], **overrides}


class OwnerConsoleTests(unittest.TestCase):
    def setUp(self):
        self.http = TestClient(main.app)
        self.guard = patch.dict(os.environ, {"RABBIT_ADMIN_OWNER_USER_ID":OWNER,
            "RABBIT_ADMIN_USER_IDS":OTHER, "RABBIT_MANUAL_BILLING_ENABLED":"0",
            "RABBIT_BILLING_ADMIN_USER_ID":"", "RABBIT_SALES_ENABLED":"0"})
        self.guard.start()
        self.addCleanup(self.guard.stop)

    def test_anonymous_gets_only_shell_never_metrics(self):
        with patch.object(main, "admin_job_counts") as counts:
            shell = self.http.get("/admin")
            self.assertEqual(shell.status_code, 200)
            self.assertEqual(shell.headers["Cache-Control"], "no-store")
            self.assertNotIn("paid_real", shell.text)
            self.assertEqual(self.http.get("/api/admin/overview",cookies={"Authorization":"Bearer fake"}).status_code, 401)
            self.assertEqual(self.http.get("/api/admin/overview?authorization=Bearer%20fake").status_code, 401)
            counts.assert_not_called()

    def test_owner_is_verified_via_auth_service_before_aggregates(self):
        job_counts = {state:0 for state in main.ADMIN_JOB_STATES} | {"completed":3}
        with patch.object(main,"supabase_request",return_value=owner_user()) as auth, \
             patch.object(main,"admin_job_counts",return_value=job_counts) as counts, \
             patch.object(projects,"worker_available",return_value=True):
            response = self.http.get("/api/admin/overview",headers=AUTH)
            auth.assert_called_once_with("/auth/v1/user", token="synthetic-owner-token")
            counts.assert_called_once()
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.headers["Cache-Control"],"no-store")
        self.assertEqual(response.headers["X-Frame-Options"],"DENY")
        self.assertEqual(response.json(),{"worker_online":True,"sales_enabled":False,"jobs":job_counts,"jobs_window_hours":24})
        self.assertNotIn(OWNER_EMAIL,response.text)

    def test_admin_authorization_is_exact_and_fail_closed(self):
        mismatches = [
            owner_user(id=OTHER,identities=[{"provider":"google","user_id":OTHER}]),
            owner_user(email="different@example.invalid", user_metadata={"email":OWNER_EMAIL}),
            owner_user(email_confirmed_at=None),
            owner_user(email_confirmed_at="2025-02-03T01:02:03"),
            owner_user(email_confirmed_at="9999-01-01T01:02:03Z"),
            owner_user(is_anonymous=True),
            owner_user(role="service_role"),
            owner_user(identities=[{"provider":"email","user_id":OWNER}],app_metadata={"providers":["google"]}),
            owner_user(identities=[{"provider":"google","user_id":OTHER}]),
        ]
        for user in mismatches:
            with self.subTest(user=user), patch.object(main,"supabase_request",return_value=user), \
                 patch.object(main,"admin_job_counts") as counts:
                r=self.http.get("/api/admin/overview",headers=AUTH)
                self.assertEqual(r.status_code,403)
                self.assertEqual(r.headers["Cache-Control"],"no-store")
                self.assertEqual(self.http.post("/api/admin/approve-recurring-payment",headers=AUTH,json=PAYLOAD).status_code,403)
                counts.assert_not_called()

    def test_never_falls_back_to_legacy_or_multiple_ids(self):
        for option in ("", " "+OWNER, OWNER+","+OTHER, "not-a-uuid", "0"*32):
            with self.subTest(option=option), patch.dict(os.environ,{"RABBIT_ADMIN_OWNER_USER_ID":option,"RABBIT_ADMIN_USER_IDS":OWNER}), \
                 patch.object(main,"supabase_request",return_value=owner_user()), patch.object(main,"admin_job_counts") as counts:
                self.assertEqual(self.http.get("/api/admin/overview",headers=AUTH).status_code,403)
                counts.assert_not_called()

    def test_owner_access_never_activates_financial_operations(self):
        with patch.object(main,"supabase_request",return_value=owner_user()),patch("app.commerce.jsonrequest") as billing:
            self.assertEqual(self.http.post("/api/admin/approve-recurring-payment",headers=AUTH,json=PAYLOAD).status_code,503)
            with patch.dict(os.environ,{"RABBIT_MANUAL_BILLING_ENABLED":"1"}):
                self.assertEqual(self.http.post("/api/admin/approve-recurring-payment",headers=AUTH,json=PAYLOAD).status_code,403)
            billing.assert_not_called()

    def test_only_aggregate_counts_make_it_from_database(self):
        class HeadResponse(io.BytesIO):
            headers={"Content-Range":"*/0"}
        with patch.dict(os.environ,{"SUPABASE_SERVICE_ROLE_KEY":"fixture-not-a-secret"}), \
             patch.object(main,"urlopen",side_effect=lambda *a,**k:HeadResponse()) as backend:
            self.assertEqual(main.admin_job_counts(),dict.fromkeys(main.ADMIN_JOB_STATES,0))
        states=[]
        for call in backend.call_args_list:
            req=call.args[0]
            url=urlparse(req.full_url)
            self.assertEqual(url.path,"/rest/v1/edit_jobs")
            q=parse_qs(url.query)
            self.assertEqual(q["select"],["id"])
            self.assertTrue(q["created_at"][0].startswith("gte."))
            self.assertEqual(req.get_method(),"HEAD")
            states.append(q["status"][0][3:])
        self.assertEqual(tuple(states),main.ADMIN_JOB_STATES)

    def test_only_owner_me_advertises_admin_and_courtesy_is_not_payment(self):
        preview = {"plan_code":"essencial", "status":"active",
                   "period_end":"9999-01-01T00:00:00Z", "provider":"owner_preview"}
        data = lambda path, **kw: (
            owner_user() if path == "/auth/v1/user" else [preview]
            if path.endswith("/subscriptions") else [{"available_minutes":10}]
        )
        with patch.object(main,"supabase_request",side_effect=data),patch.object(projects,"worker_available",return_value=True):
            r = self.http.get("/api/me",headers=AUTH)
            self.assertEqual(r.status_code, 200)
            self.assertTrue(r.json()["admin_access"])
            self.assertTrue(r.json()["owner_preview"])
            self.assertEqual(r.json()["access_message"], "Cortesia sem cobrança")
            self.assertEqual(r.json()["available_minutes"],10)
        with patch.object(main,"supabase_request",side_effect=[owner_user(id=OTHER),[],[]]):
            r = self.http.get("/api/me",headers=AUTH)
            self.assertFalse(r.json()["admin_access"])
            self.assertFalse(r.json()["owner_preview"])
