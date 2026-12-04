import os
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import asaas_sandbox as a
from app.main import app

ENV = {"RABBIT_ASAAS_SANDBOX": "1", "RABBIT_ASAAS_TEST_USER_IDS": "qa-user",
       "ASAAS_SANDBOX_WEBHOOK_TOKEN": "z" * 40, "ASAAS_SANDBOX_API_KEY": "$aact_hmlg_test-only"}
ID = "2bd251f0-09b2-44ff-8a0c-a5cb29e5bbda"

class AsaasSandboxTests(unittest.TestCase):
    def test_off_by_default(self):
        with patch.dict(os.environ, {"RABBIT_ASAAS_SANDBOX": "0"}):
            self.assertEqual(TestClient(app).post("/api/asaas/sandbox/checkout", json={"plan_code":"essencial"}).status_code,404)

    def test_only_sandbox_host_and_credentials(self):
        with patch.dict(os.environ, {"ASAAS_SANDBOX_API_KEY": "$aact_prod_sample"}):
            with self.assertRaises(HTTPException): a.key()
        with self.assertRaises(HTTPException): a.checkout_link(ID, "https://asaas.com/checkoutSession/show?id=" + ID)

    def test_sandbox_path_matches_provider_and_reference(self):
        url = "https://sandbox.asaas.com/000/checkoutSession/show/" + ID
        self.assertEqual(a.checkout_link(ID), url)
        self.assertEqual(a.checkout_link(ID, url), url)
        for invalid in (url + "?id=" + ID, url + "/other", url.replace("sandbox.asaas.com", "asaas.com")):
            with self.assertRaises(HTTPException):
                a.checkout_link(ID, invalid)

    def test_checkout_rejects_non_qa(self):
        with patch.dict(os.environ, ENV), patch("app.main.verified_user",return_value=({"id":"other"},None)), patch.object(a,"db") as db:
            self.assertEqual(TestClient(app).post("/api/asaas/sandbox/checkout", json={"plan_code":"essencial"}).status_code,403)
            db.assert_not_called()

    def test_checkout_builds_monthly_sandbox_order(self):
        with patch.dict(os.environ, ENV), patch("app.main.verified_user",return_value=({"id":"qa-user"},None)), patch.object(a,"db",side_effect=[[{"display_name":"Essencial","price_brl":"100"}],[],[{}]]), patch.object(a,"jsonrequest",return_value={"id":ID,"link":"https://sandbox.asaas.com/000/checkoutSession/show/"+ID}) as remote:
            r=TestClient(app).post("/api/asaas/sandbox/checkout",json={"plan_code":"essencial"})
            self.assertEqual(r.status_code,200,r.text)
            url,payload,headers=remote.call_args.args
            self.assertEqual(url,"https://api-sandbox.asaas.com/v3/checkouts")
            self.assertEqual(payload["subscription"]["cycle"],"MONTHLY")
            self.assertEqual(payload["items"][0]["value"],100)
            self.assertLessEqual(len(payload["items"][0]["name"]),30)
            self.assertRegex(payload["subscription"]["nextDueDate"], r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
            self.assertGreater(payload["subscription"]["endDate"],payload["subscription"]["nextDueDate"])
            self.assertTrue(payload["externalReference"].startswith("rabbit-asaas-qa-"))
            self.assertTrue(r.json()["checkout_url"].startswith("https://sandbox.asaas.com/"))

    def test_webhook_rejects_invalid_token_and_amount(self):
        body={"event":"CHECKOUT_PAID","id":"evt_000001","checkout":{"id":ID,"status":"PAID","chargeTypes":["RECURRENT"],"items":[{"quantity":1,"value":99.99}]}}
        with patch.dict(os.environ, ENV),patch.object(a,"db",return_value=[{"amount_cents":10000,"external_ref":"qa"}]) as db:
            c=TestClient(app)
            self.assertEqual(c.post("/api/asaas/sandbox/webhook",json=body).status_code,401)
            db.assert_not_called()
            h={"asaas-access-token":ENV["ASAAS_SANDBOX_WEBHOOK_TOKEN"]}
            self.assertEqual(c.post("/api/asaas/sandbox/webhook",headers=h,json=body).status_code,409)
            self.assertEqual(db.call_count,1)
            body["checkout"]["items"][0]["value"]=100
            self.assertEqual(c.post("/api/asaas/sandbox/webhook",headers=h,json=body).status_code,200)
            self.assertEqual(db.call_args.args[0],"rpc/record_asaas_qa_event")
