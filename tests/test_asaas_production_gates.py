"""Offline HTTP contracts: Sandbox receipts do not activate commercial access."""
import os
import unittest
from contextlib import ExitStack
from unittest.mock import call, patch

from fastapi.testclient import TestClient

from app import abacatepay, asaas_qa_cycles, asaas_sandbox, commerce, main
from tests.test_admin_owner import owner_user

USER = "d694059e-abd0-4da3-bf32-4a4d430abf5c"
OTHER = "ceebb6a0-c1db-4472-b913-bc870d63914a"
CHECKOUT = "4aac69a4-a879-4d3e-8d81-a36b094dc92b"
ORDER = "rabbit-asaas-qa-" + "a" * 32
PAYMENT = "pay_fixture_0001"
SUBSCRIPTION = "sub_fixture_0001"
TOKEN = "synthetic-sandbox-webhook-test-only"
AUTH = {"Authorization": "Bearer synthetic-session"}
WEBHOOK = {"asaas-access-token": TOKEN}
QA_ENV = {
    "RABBIT_ABACATEPAY_MODE": "sandbox",
    "RABBIT_ASAAS_SANDBOX": "1",
    "RABBIT_ASAAS_TEST_USER_IDS": USER,
    "ASAAS_SANDBOX_API_KEY": "$aact_hmlg_fixture",
    "ASAAS_SANDBOX_WEBHOOK_TOKEN": TOKEN,
}
PLAN_MATRIX = (("essencial", 100, 320), ("creator", 150, 430), ("studio", 250, None))


def remote_was_called(*_args, **_kwargs):
    raise AssertionError("Unexpected remote access: this test is offline")


class AsaasProductionGates(unittest.TestCase):
    def setUp(self):
        stack = self.enterContext(ExitStack())
        stack.enter_context(patch.dict(os.environ, {}, clear=True))
        for module, names in (
            (main, ("supabase_request",)),
            (commerce, ("db", "jsonrequest")),
            (abacatepay, ("db", "provider")),
            (asaas_sandbox, ("db", "jsonrequest")),
            (asaas_qa_cycles, ("db", "jsonrequest")),
        ):
            for name in names:
                stack.enter_context(patch.object(module, name, side_effect=remote_was_called))
        self.http = stack.enter_context(TestClient(main.app))

    def test_checkout_routes_default_to_closed(self):
        config = self.http.get("/api/config").json()
        self.assertFalse(config["sales_enabled"])
        self.assertFalse(config["asaas_sandbox_enabled"])
        with patch.object(main, "verified_user", return_value=({"id": USER}, "test")):
            for route, expected in (
                ("/api/checkout/create", 404),
                ("/api/checkout/verify", 404),
                ("/api/checkout/webhook", 404),
                ("/api/abacatepay/checkout", 404),
                ("/api/abacatepay/webhook", 404),
                ("/api/asaas/production/checkout", 503),
                ("/api/asaas/sandbox/checkout", 404),
                ("/api/asaas/sandbox/webhook", 404),
                ("/api/asaas/checkout", 404),
            ):
                with self.subTest(route=route):
                    response = self.http.post(route, json={"plan_code": "essencial"}, headers=AUTH)
                    self.assertEqual(response.status_code, expected, response.text)

    def test_sandbox_does_not_advertise_live_sales_or_export_credentials(self):
        # The Sandbox UI must not present production sales even if the global
        # flag is incorrectly set alongside AbacatePay Sandbox.
        with patch.dict(os.environ, {**QA_ENV, "RABBIT_SALES_ENABLED": "1"}):
            response = self.http.get("/api/config")
            config = response.json()
            self.assertFalse(config["sales_enabled"])
            self.assertTrue(config["asaas_sandbox_enabled"])
            self.assertEqual(config["billing_mode"], "asaas_public_subscription")
            self.assertNotIn(TOKEN, response.text)
            self.assertNotIn(QA_ENV["ASAAS_SANDBOX_API_KEY"], response.text)

    def test_old_flags_never_restore_legacy_checkouts(self):
        with patch.dict(os.environ, {"RABBIT_ABACATEPAY_MODE": "live", "RABBIT_SALES_ENABLED": "1"}):
            data = self.http.get("/api/config").json()
            self.assertFalse(data["sales_enabled"])
            self.assertEqual(data["billing_mode"], "asaas_public_subscription")
            self.assertEqual(self.http.post("/api/abacatepay/checkout", json={"plan_code": "essencial"}).status_code, 404)
            self.assertEqual(self.http.post("/api/checkout/create", json={"plan_code": "essencial"}).status_code, 404)

    def test_sandbox_gates_precede_provider_and_storage(self):
        with patch.dict(os.environ, QA_ENV):
            self.assertEqual(
                self.http.post("/api/asaas/sandbox/checkout", json={"plan_code": "essencial"}).status_code, 401
            )
            for headers in ({}, {"asaas-access-token": "invalid"}):
                self.assertEqual(self.http.post("/api/asaas/sandbox/webhook", json={}, headers=headers).status_code, 401)
            with patch.object(main, "verified_user", return_value=({"id": OTHER}, "test")):
                denied = self.http.post("/api/asaas/sandbox/checkout", json={"plan_code": "essencial"}, headers=AUTH)
                self.assertEqual(denied.status_code, 403)
            with patch.object(main, "verified_user", return_value=({"id": USER}, "test")):
                with patch.dict(os.environ, {"ASAAS_SANDBOX_API_KEY": "$aact_prod_fixture"}):
                    denied = self.http.post("/api/asaas/sandbox/checkout", json={"plan_code": "essencial"}, headers=AUTH)
                    self.assertEqual(denied.status_code, 503)

    def test_all_three_sandbox_prices_route_only_to_qa_orders(self):
        self.assertEqual(
            tuple((p["code"], p["price_brl"], p["included_minutes"]) for p in main.LOCAL_PLANS), PLAN_MATRIX
        )
        with patch.dict(os.environ, QA_ENV), patch.object(main, "verified_user", return_value=({"id": USER}, "test")):
            for code, price, _minutes in PLAN_MATRIX:
                with self.subTest(plan=code), patch.object(
                    asaas_sandbox, "db", side_effect=([{"display_name": code, "price_brl": price}], [], [{}])
                ) as db, patch.object(asaas_sandbox, "jsonrequest", return_value={"id": CHECKOUT}) as outbound:
                    response = self.http.post("/api/asaas/sandbox/checkout", json={"plan_code": code}, headers=AUTH)
                    self.assertEqual(response.status_code, 200, response.text)
                    self.assertEqual(response.json(), {"checkout_url": asaas_sandbox.checkout_link(CHECKOUT), "sandbox": True})
                    self.assertEqual([x.args[0] for x in db.call_args_list], ["plan_catalog", "asaas_qa_orders", "asaas_qa_orders"])
                    order = db.call_args_list[1].kwargs["body"]
                    self.assertEqual((order["user_id"], order["plan_code"], order["amount_cents"]), (USER, code, price * 100))
                    self.assertTrue(order["external_ref"].startswith("rabbit-asaas-qa-"))
                    url, payload, _headers = outbound.call_args.args
                    self.assertEqual(url, "https://api-sandbox.asaas.com/v3/checkouts")
                    self.assertEqual(payload["subscription"]["cycle"], "MONTHLY")
                    self.assertEqual(payload["items"][0]["value"], price)

    def test_checkout_replay_and_late_cancel_touch_only_qa_receipt_rpc(self):
        with patch.dict(os.environ, {**QA_ENV, "RABBIT_SALES_ENABLED": "1"}), patch.object(
            asaas_sandbox, "db", side_effect=[
                [{"external_ref": ORDER, "amount_cents": 10000}], {"recorded": True, "sandbox": True},
                [{"external_ref": ORDER, "amount_cents": 10000}], {"duplicate": True, "sandbox": True},
                [{"external_ref": ORDER, "amount_cents": 10000}], {"recorded": True, "sandbox": True},
            ]
        ) as db:
            payload = {"event": "CHECKOUT_PAID", "id": "evt_sandbox_paid", "checkout": {
                "id": CHECKOUT, "status": "PAID", "externalReference": ORDER,
                "chargeTypes": ["RECURRENT"], "items": [{"quantity": 1, "value": 100}],
            }}
            def deliver(body):
                response = self.http.post("/api/asaas/sandbox/webhook", json=body, headers=WEBHOOK)
                self.assertEqual(response.status_code, 200, response.text)
                return response.json()
            self.assertTrue(deliver(payload)["recorded"])
            self.assertTrue(deliver(payload)["duplicate"])
            self.assertTrue(deliver({"event": "CHECKOUT_CANCELED", "id": "evt_sandbox_cancel", "checkout": {
                "id": CHECKOUT, "status": "CANCELED", "externalReference": ORDER,
            }})["recorded"])
            self.assertEqual([x.args[0] for x in db.call_args_list], ["asaas_qa_orders", "rpc/record_asaas_qa_event"] * 3)
            paid = call("rpc/record_asaas_qa_event", body={"p_checkout": CHECKOUT, "p_event": "evt_sandbox_paid", "p_kind": "CHECKOUT_PAID"}, method="POST")
            self.assertEqual(db.call_args_list[1], paid)
            self.assertEqual(db.call_args_list[3], paid)

    def test_renewal_and_refund_consult_authoritative_sandbox_and_never_touch_wallet(self):
        payment = {
            "id": PAYMENT, "subscription": SUBSCRIPTION, "billingType": "CREDIT_CARD",
            "value": 100, "dueDate": "2027-01-04", "status": "CONFIRMED",
        }
        expected_calls = ["asaas_qa_subscription_links", "asaas_qa_orders", "rpc/record_asaas_qa_cycle"]
        read_fixture = ([{"checkout_id": CHECKOUT}], [{"state": "paid", "amount_cents": 10000}])
        events = (
            ("PAYMENT_CONFIRMED", payment, "paid", {"recorded": True}),
            ("PAYMENT_RECEIVED", dict(payment, status="RECEIVED"), "paid", {"duplicate": True}),
            ("PAYMENT_REFUNDED", dict(payment, status="REFUNDED"), "refunded", {"recorded": True}),
        )
        with patch.dict(os.environ, {**QA_ENV, "RABBIT_SALES_ENABLED": "1"}):
            for event, canonical, state, rpc_reply in events:
                with self.subTest(event=event), patch.object(
                    asaas_qa_cycles, "jsonrequest", return_value=canonical
                ) as provider, patch.object(asaas_qa_cycles, "db", side_effect=(*read_fixture, rpc_reply)) as db:
                    response = self.http.post("/api/asaas/sandbox/webhook", headers=WEBHOOK, json={
                        "id": "evt_fixture_" + event, "event": event,
                        "payment": {"id": PAYMENT, "status": "forged-test-status", "value": 1},
                    })
                    self.assertEqual(response.status_code, 200, response.text)
                    self.assertEqual(response.json(), rpc_reply)
                    self.assertEqual(provider.call_args.args[0], f"https://api-sandbox.asaas.com/v3/payments/{PAYMENT}")
                    self.assertEqual([x.args[0] for x in db.call_args_list], expected_calls)
                    self.assertEqual(db.call_args.kwargs["body"], {
                        "p_checkout": CHECKOUT, "p_subscription": SUBSCRIPTION, "p_payment": PAYMENT,
                        "p_amount": 10000, "p_due": "2027-01-04", "p_state": state, "p_direct": False,
                    })

    def test_manual_claim_receives_no_grant_when_manual_billing_unconfigured(self):
        with patch.object(main, "verified_user", return_value=(owner_user(id=USER, identities=[{"provider":"google","user_id":USER}]), "test")), patch.dict(
            os.environ, {"RABBIT_ADMIN_OWNER_USER_ID": USER}
        ), patch.object(main, "supabase_request", return_value=[{}]) as db:
            claim = self.http.post("/api/payment-claims", headers=AUTH, json={
                "reference": "local-offline-ref", "plan_code": "essencial",
            })
            self.assertEqual(claim.status_code, 201, claim.text)
            self.assertEqual(claim.json()["status"], "pending")
            self.assertEqual(db.call_args.args[0], "/rest/v1/payment_claims")
            self.assertEqual(db.call_args.kwargs["payload"]["status"], "pending")
            self.assertEqual(self.http.post("/api/admin/approve-recurring-payment", headers=AUTH, json={
                "claim_id": OTHER, "provider_payment_id": "local-placeholder", "amount_cents": 10000,
                "confirmed_email": "synthetic@example.invalid",
            }).status_code, 503)
            self.assertEqual(db.call_count, 1)


if __name__ == "__main__":
    unittest.main()
