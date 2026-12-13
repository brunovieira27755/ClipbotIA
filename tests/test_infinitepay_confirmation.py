import unittest
from contextlib import ExitStack
from unittest.mock import patch

from fastapi.testclient import TestClient
from app.main import app
from app import infinitepay_confirmation as ip


class ConfirmationTest(unittest.TestCase):
    def setUp(self):
        self.ref = "rabbit-infinite-oneoff-" + "a" * 32
        self.user = "00000000-0000-4000-8000-000000000001"
        self.other = "00000000-0000-4000-8000-000000000002"
        self.event = {"order_nsu":self.ref, "invoice_slug":"invoice-a",
                      "transaction_nsu":"transaction-a", "amount":1, "paid":True}
        self.order = {"user_id":self.user,"state":"pending","handle":"rabbit-pj",
                      "offer":"creator","order_ref":self.ref,"amount_cents":15000,"minutes":1630,
                      "valid_until":"2026-12-10T12:40:00Z","created_at":"2026-12-10T12:00:00Z",
                      "transaction_nsu":None,"invoice_slug":None}
        self.count = 0
        self.notice = None
        self.outage_on_finish = False
        self.client = TestClient(app)
        self.url = ip.router.prefix
        with ExitStack() as stack:
            stack.enter_context(patch.dict("os.environ", {
                "RABBIT_INFINITEPAY_ONEOFF_CONFIRMATIONS":"1",
                "RABBIT_INFINITEPAY_PJ_HANDLE":"rabbit-pj",
                "RABBIT_INFINITEPAY_PJ_KEY":"inchk_simulated_only_key",
            }))
            self.provider = stack.enter_context(patch.object(ip, "payment_check", return_value={
                "success":True, "paid":True, "amount":15000,"paid_amount":16000,"capture_method":"pix",
            }))
            self.db = stack.enter_context(patch.object(ip,"service",side_effect=self.service))
            self.auth = stack.enter_context(patch("app.main.verified_user",return_value=({"id":self.user},"local")))
            self.addCleanup(stack.pop_all().close)

    def service(self, path, query=None, *, payload=None, method="GET"):
        if path.endswith("/rpc/infinitepay_record_notice"):
            if payload["p_ref"] != self.ref or self.order["handle"] != payload["p_handle"]:
                return "not_found"
            if self.order["state"] == "settled":
                return "done"
            if self.order["state"] != "pending":
                return "review"
            self.notice = self.event | {"id":self.user,"lease_id":self.other}
            return "queued"
        if path.endswith("/rpc/infinitepay_claim_notice"):
            return self.notice
        if path.endswith("/rpc/infinitepay_finish_notice"):
            if self.outage_on_finish:
                raise ip.HTTPException(502,"Simulated persistence outage")
            if payload["p_ok"]:
                self.notice = None
            return True
        if path.endswith("/infinitepay_oneoff_orders"):
            if query["order_ref"] == "eq."+self.order["order_ref"] and query.get("user_id","eq."+self.user) == "eq."+self.user:
                return [dict(self.order)]
            return []
        if path.endswith("/rpc/infinitepay_oneoff_settle") and method == "POST":
            self.assertEqual(payload, {"p_ref":self.ref,"p_handle":"rabbit-pj",
                "p_transaction":"transaction-a","p_invoice":"invoice-a","p_amount":15000})
            self.order.update(state="settled",transaction_nsu="transaction-a",invoice_slug="invoice-a")
            self.count += 1
            return {"granted":True,"minutes":1630}
        raise AssertionError(path)

    def webhook(self, body=None):
        return self.client.post(self.url+"/webhook",json=self.event if body is None else body)

    def test_approval_then_duplicate_does_not_need_customer_return(self):
        self.assertEqual(self.webhook().json(),{"status":"received"})
        self.provider.assert_not_called()
        self.assertTrue(ip.replay_one_notice())
        self.assertEqual(self.webhook().json(),{"status":"credited"})
        self.assertEqual(self.count,1)
        self.provider.assert_called_once()
        self.assertEqual(self.provider.call_args.args[:2],(ip.API+"/payment_check", {
            "handle":"rabbit-pj","order_nsu":self.ref,"transaction_nsu":"transaction-a","slug":"invoice-a",
        }))

    def test_pending_wrong_price_and_unavailable_provider_never_grant(self):
        for details in ({"paid":False},{"amount":10000},{"amount":"15000"},{"handle":"other-pj"}):
            with self.subTest(details=details):
                self.provider.return_value = {"success":True,"paid":True,"amount":15000,"capture_method":"pix",**details}
                self.assertEqual(self.webhook().status_code,200)
                self.assertTrue(ip.replay_one_notice())
        self.provider.side_effect = ip.HTTPException(502,"Simulated outage")
        self.assertTrue(ip.replay_one_notice())
        self.assertEqual(self.count,0)

    def test_wrong_reference_store_and_unbound_order_fail_closed(self):
        self.assertEqual(self.webhook(self.event|{"order_nsu":"legacy"}).status_code,400)
        self.assertEqual(self.webhook(self.event|{"order_nsu":"rabbit-infinite-oneoff-"+"b"*32}).status_code,404)
        self.order["handle"]="another-pj"
        self.assertEqual(self.webhook().status_code,404)
        self.order.update(handle="rabbit-pj",state="issuing")
        self.assertEqual(self.webhook().status_code,409)
        self.provider.assert_not_called()

    def test_authenticated_reconciliation_only_own_order(self):
        body = self.event|{"slug":"invoice-a"}
        self.auth.return_value=({"id":self.other},"local")
        self.assertEqual(self.client.post(self.url+"/verify",json=body).status_code,404)
        self.provider.assert_not_called()
        self.auth.return_value=({"id":self.user},"local")
        self.assertEqual(self.client.post(self.url+"/verify",json=body).json(),{"status":"credited"})
        self.assertEqual(self.count,1)

    def test_durable_receipt_survives_failure_and_replay_after_grant(self):
        self.assertEqual(self.webhook().json(),{"status":"received"})
        self.provider.side_effect = ip.HTTPException(502,"Upstream offline")
        self.assertTrue(ip.replay_one_notice())
        self.assertIsNotNone(self.notice)
        self.assertEqual(self.count,0)
        self.provider.side_effect = None
        self.outage_on_finish = True
        with self.assertRaises(ip.HTTPException):
            ip.replay_one_notice()
        self.assertEqual(self.count,1)
        self.outage_on_finish = False
        self.assertTrue(ip.replay_one_notice())
        self.assertIsNone(self.notice)
        self.assertEqual(self.count,1)
        self.assertEqual(self.provider.call_count,2)

    def test_db_outage_before_durable_receipt_never_acks(self):
        self.db.side_effect = ip.HTTPException(502,"DB offline")
        self.assertEqual(self.webhook().status_code,502)
        self.provider.assert_not_called()

    def test_guard_and_bounded_body(self):
        with patch.dict("os.environ",{"RABBIT_INFINITEPAY_ONEOFF_CONFIRMATIONS":"0"}):
            self.assertEqual(self.webhook().status_code,503)
        self.assertEqual(self.webhook(self.event|{"pad":" "*(ip.MAX_NOTICE_BYTES+1)}).status_code,413)
        self.assertEqual(self.client.post(self.url+"/webhook",content="abc").status_code,415)
        self.assertEqual(self.client.post(self.url+"/webhook",content="{",headers={"Content-Type":"application/json"}).status_code,400)
        self.db.assert_not_called()
        self.provider.assert_not_called()

    def test_summary_download_is_private_and_has_original_terms(self):
        self.db.side_effect = None
        self.db.return_value = {
            "order_ref":self.ref,"offer":"creator","state":"settled","price_cents":15000,"minutes":1630,
            "terms_version":"fixture-v1","terms_text":"Texto fictício V1.","post_expiry_text":"Regra fictícia V1.",
            "credit_days":21,"confirmed_at":"2026-12-12T20:00:00Z","expires_at":"2027-01-02T20:00:00Z",
        }
        route = self.url + "/pedidos/" + self.ref + "/resumo.txt"
        with patch.dict("os.environ",{"RABBIT_INFINITEPAY_ONEOFF_SUMMARIES":"1", "RABBIT_INFINITEPAY_ONEOFF_CONFIRMATIONS":"0"}):
            response = self.client.get(route)
            self.assertEqual(response.status_code,200)
            self.assertIn("attachment",response.headers["content-disposition"])
            self.assertIn("no-store",response.headers["cache-control"])
            self.assertIn("R$ 150,00 | 1.630 minutos",response.text)
            self.assertIn("Texto fictício V1.",response.text)
            self.assertIn("02/01/2027, 17:00:00 -0300",response.text)
            self.db.assert_called_once_with("/rest/v1/rpc/infinitepay_oneoff_summary",
                payload={"p_user":self.user,"p_ref":self.ref},method="POST")
            self.db.return_value = None
            self.assertEqual(self.client.get(route).status_code,404)
        self.provider.assert_not_called()

    def test_permanent_credit_summary_without_expiry(self):
        self.db.side_effect = None
        self.db.return_value = {
            "order_ref":self.ref,"offer":"essencial","state":"settled","price_cents":10000,"minutes":820,
            "terms_version":"fixture-permanent","terms_text":"Condições fictícias.",
            "post_expiry_text":"Retenção fictícia.","credit_days":0,
            "confirmed_at":"2026-12-12T20:00:00Z","expires_at":None,
        }
        with patch.dict("os.environ",{"RABBIT_INFINITEPAY_ONEOFF_SUMMARIES":"1"}):
            response = self.client.get(self.url+"/pedidos/"+self.ref+"/resumo.txt")
        self.assertEqual(response.status_code,200)
        self.assertIn("Os minutos comprados não têm prazo de validade.",response.text)
        self.assertNotIn("vencimento",response.text)

    def test_switch_new_sales_to_pj_does_not_rebind_inflight_pf(self):
        pf_env = {"RABBIT_INFINITEPAY_PF_HANDLE":"rabbit-pf",
                  "RABBIT_INFINITEPAY_PF_KEY":"inchk_simulated_pf_only",
                  "RABBIT_INFINITEPAY_ONEOFF_NEW_MERCHANT":"PF"}
        with patch.dict("os.environ",pf_env):
            self.assertEqual(ip.new_merchant_credentials(),("rabbit-pf","inchk_simulated_pf_only"))
            pf = dict(self.order,handle="rabbit-pf")
            self.order = pf
            original = self.service
            captured = []
            def personal_scope(path, query=None, *, payload=None, method="GET"):
                if path.endswith("/rpc/infinitepay_record_notice"):
                    self.assertEqual(payload["p_handle"],"rabbit-pf")
                    return "queued"
                if path.endswith("/rpc/infinitepay_oneoff_settle"):
                    captured.append(payload)
                    return {"granted":True,"minutes":1630}
                return original(path,query,payload=payload,method=method)
            self.db.side_effect = personal_scope
            self.assertEqual(self.webhook().json(),{"status":"received"})
            with patch.dict("os.environ",{"RABBIT_INFINITEPAY_ONEOFF_NEW_MERCHANT":"PJ"}):
                self.assertEqual(ip.new_merchant_credentials(),("rabbit-pj","inchk_simulated_only_key"))
                self.assertEqual(ip.process_notice(self.event),{"status":"credited"})
            self.assertEqual(captured[0]["p_handle"],"rabbit-pf")
            self.assertEqual(self.provider.call_args.args[1]["handle"],"rabbit-pf")
            self.assertEqual(self.provider.call_args.args[2],{"X-Api-Key":"inchk_simulated_pf_only"})

    def test_issuer_requires_explicit_profile_and_rejects_shared_keys(self):
        with patch.dict("os.environ",{"RABBIT_INFINITEPAY_ONEOFF_NEW_MERCHANT":""}):
            with self.assertRaises(ip.HTTPException):
                ip.new_merchant_credentials()
        with patch.dict("os.environ",{"RABBIT_INFINITEPAY_PF_HANDLE":"rabbit-pf",
                                      "RABBIT_INFINITEPAY_PF_KEY":"inchk_simulated_only_key",
                                      "RABBIT_INFINITEPAY_ONEOFF_NEW_MERCHANT":"PF"}):
            with self.assertRaises(ip.HTTPException):
                ip.new_merchant_credentials()
        self.provider.assert_not_called()
        self.db.assert_not_called()
