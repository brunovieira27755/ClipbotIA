import os
from datetime import datetime, timedelta, timezone
from unittest import TestCase
from unittest.mock import patch
from fastapi import HTTPException
from fastapi.testclient import TestClient
from app.main import app
from app import infinitepay_confirmation as ip

UID = "00000000-0000-4000-8000-000000000021"
OID = "00000000-0000-4000-8000-000000000022"
REF = "rabbit-infinite-oneoff-" + "a"*32
PATH = "/api/checkout/infinitepay/avulso"
LINK = "https://buy.infinitepay.io/rabbit-fixture-pf/order"
ENV = {
    "RABBIT_INFINITEPAY_ONEOFF_SALES":"pilot", "RABBIT_INFINITEPAY_PILOT_USERS":UID,
    "RABBIT_INFINITEPAY_STUDIO_ENABLED":"1", "RABBIT_INFINITEPAY_ONEOFF_SUMMARIES":"1",
    "RABBIT_INFINITEPAY_ONEOFF_CONFIRMATIONS":"1", "RABBIT_INFINITEPAY_ONEOFF_NEW_MERCHANT":"PF",
    "RABBIT_INFINITEPAY_PF_HANDLE":"rabbit-fixture-pf", "RABBIT_INFINITEPAY_PF_KEY":"inchk_test_fixture_only",
    "RABBIT_INFINITEPAY_TERMS_VERSION":"fixture-pf",
}
TERMS = {"version":"fixture-pf","credit_days":0,"terms_text":"Fixture isolado para testes.","post_expiry_text":"Retenção fictícia."}
BODY = {"offer":"essencial","terms_version":"fixture-pf","accepted":True,"attempt":"48905e40-f05d-4e0c-8a82-291b63138ef4"}


class CheckoutRouteTest(TestCase):
    def setUp(self):
        t = datetime.now(timezone.utc)
        self.row = dict(id=OID,user_id=UID,order_ref=REF,offer="essencial",state="reserved",
                        handle="rabbit-fixture-pf",terms_version="fixture-pf",created_at=t.isoformat(),
                        valid_until=(t+timedelta(minutes=40)).isoformat(),amount_cents=10000,minutes=820)
        self.client = TestClient(app)
        self.enterContext(patch.dict("os.environ", ENV))
        self.auth = self.enterContext(patch("app.main.verified_user",return_value=({"id":UID},"fixture")))
        self.identity = self.enterContext(patch("app.seller_identity.public_disclosure_ready",return_value=True))
        self.worker = self.enterContext(patch.object(ip,"worker_available",return_value=True))
        self.provider = self.enterContext(patch.object(ip,"create_link",return_value={"url":LINK}))
        self.db = self.enterContext(patch.object(ip,"service",side_effect=self.fake_service))

    def fake_service(self,path,query=None,payload=None,method="GET"):
        if path.endswith("infinitepay_studio_ready"): return True
        if path.endswith("infinitepay_oneoff_terms"): return [TERMS.copy()]
        if path.endswith("_reserve"): return self.row.copy()
        if path.endswith("_claim_issue"):
            self.row["state"]="issuing"
            return True
        if path.endswith("_bind_link"):
            self.row.update(state="pending",link_url=payload["p_url"])
            return True
        raise AssertionError(path)

    def post(self,body=BODY):
        return self.client.post(PATH+"/checkout",json=body)

    def test_offer_only_then_accept_once(self):
        offer = self.client.get(PATH+"/oferta/essencial")
        self.assertEqual(offer.json()["credit_days"],0)
        self.assertIn("no-store",offer.headers["cache-control"])
        self.provider.assert_not_called()
        self.assertEqual(self.post(BODY|{"terms_version":"stale"}).status_code,409)
        self.assertEqual(self.post(BODY|{"accepted":False}).status_code,422)
        self.assertEqual(self.post(BODY|{"amount_cents":1}).status_code,422)
        self.provider.assert_not_called()
        for attempt in (None, "bad-uuid", "00000000-0000-0000-0000-000000000000"):
            self.assertEqual(self.post(BODY|{"attempt":attempt}).status_code,422)
        self.assertEqual(self.post({k:v for k,v in BODY.items() if k!="attempt"}).status_code,422)
        first=self.post()
        self.assertEqual(first.json()["checkout_url"],LINK)
        self.assertEqual(first.json()["order_ref"],REF)
        self.assertEqual(first.json(),self.post().json())
        self.provider.assert_called_once()
        reserve=next(c for c in self.db.call_args_list if c.args[0].endswith("rabbit_repeat_topup_reserve"))
        self.assertEqual(reserve.kwargs["payload"]["p_attempt"],BODY["attempt"])
        self.assertEqual(self.provider.call_args.args[1]["items"][0]["price"],10000)
        self.assertEqual(self.provider.call_args.args[1]["options"]["single_payment"],True)

    def test_unknown_user_unauthenticated_and_legacy_price_cannot_issue_pilot(self):
        self.assertEqual(self.post(BODY|{"offer":"creator"}).status_code,422)
        self.auth.return_value=({"id":OID},"fixture")
        self.assertEqual(self.post().status_code,404)
        self.auth.side_effect=HTTPException(401,"Authentication required")
        self.assertEqual(self.post().status_code,401)
        self.db.assert_not_called()
        self.provider.assert_not_called()

    def test_worker_offline_or_sales_off_no_charge(self):
        self.worker.return_value=False
        self.assertEqual(self.post().status_code,503)
        with patch.dict("os.environ",{"RABBIT_INFINITEPAY_ONEOFF_SALES":"off"}):
            self.assertEqual(self.post().status_code,404)
        self.db.assert_not_called()
        self.provider.assert_not_called()

    def test_public_checkout_closes_if_seller_withdrawn(self):
        with patch.dict("os.environ",{"RABBIT_INFINITEPAY_ONEOFF_SALES":"public"}):
            self.assertTrue(ip.public_sales_ready())
            self.identity.return_value=False
            self.assertFalse(ip.public_sales_ready())
            self.assertEqual(self.post().status_code,503)
        self.provider.assert_not_called()

    def test_recovery_after_upstream_error_does_not_create_second_link(self):
        self.provider.side_effect=TimeoutError()
        self.assertEqual(self.post().json(),{"status":"verification_required"})
        self.assertEqual(self.post().json(),{"status":"verification_required"})
        self.provider.assert_called_once()
        reserve=next(c for c in self.db.call_args_list if c.args[0].endswith("rabbit_repeat_topup_reserve"))
        self.assertEqual(reserve.kwargs["payload"]["p_attempt"],BODY["attempt"])

    def test_quick_checkout_keeps_base_price_and_uses_post_payment_reservation(self):
        terms = TERMS | {"version": ip.PJ_TERMS}
        self.row.update(terms_version=ip.PJ_TERMS, handle="rabbit-fixture-pj", minutes=410)
        base_service = self.db.side_effect
        self.db.side_effect = lambda path,*a,**kw: [terms] if path.endswith("infinitepay_oneoff_terms") else base_service(path,*a,**kw)
        env={"RABBIT_INFINITEPAY_ONEOFF_NEW_MERCHANT":"PJ","RABBIT_INFINITEPAY_PJ_HANDLE":"rabbit-fixture-pj",
             "RABBIT_INFINITEPAY_PJ_KEY":"inchk_test_pj_fixture","RABBIT_INFINITEPAY_TERMS_VERSION":ip.PJ_TERMS}
        with patch.dict("os.environ",env):
            body=BODY|{"terms_version":ip.PJ_TERMS}
            self.assertEqual(self.client.post(PATH+"/rapido",json=body|{"coupon":"CABRAL30"}).status_code,422)
            self.provider.assert_not_called()
            result=self.client.post(PATH+"/rapido",json=body)
            self.assertEqual(result.status_code,200)
            hit=next(c for c in self.db.call_args_list if c.args[0].endswith("rabbit_fast_checkout_reserve"))
            self.assertIsNone(hit.kwargs["payload"]["p_coupon"])
            self.assertEqual(self.provider.call_args.args[1]["items"][0]["price"],10000)

    def test_coupon_endpoints_only_pass_authenticated_user_and_normalized_code(self):
        path=PATH+"/pedidos/"+REF+"/cupom"
        self.db.side_effect=None
        self.db.return_value={"status":"applied","bonus_minutes":123}
        result=self.client.post(path,json={"coupon":" cabral30 "})
        self.assertEqual(result.status_code,200)
        self.assertEqual(result.json()["bonus_minutes"],123)
        self.assertIn("no-store",result.headers["cache-control"])
        self.assertEqual(self.db.call_args.kwargs["payload"],{"p_user":UID,"p_ref":REF,"p_code":"CABRAL30"})
        self.assertEqual(self.client.post(path,json={"coupon":"CABRAL30","user":OID}).status_code,422)
        self.db.return_value={"status":"not_found"}
        self.assertEqual(self.client.get(path).status_code,404)
        self.assertIsNone(self.db.call_args.kwargs["payload"]["p_code"])
        self.auth.side_effect=HTTPException(401,"Authentication required")
        self.assertEqual(self.client.get(path).status_code,401)

    def test_public_catalog_is_same_base_offer_as_checkout_and_exposes_no_secrets(self):
        self.assertEqual(self.client.get(PATH+"/catalogo").status_code,503)
        with patch.dict("os.environ",{"RABBIT_INFINITEPAY_ONEOFF_SALES":"public"}):
            with patch.object(ip,"checkout_setup",return_value=({"version":ip.PJ_TERMS,"credit_days":0},"handle-Test","private-secret")):
                response=self.client.get(PATH+"/catalogo")
                self.assertEqual(response.status_code,200)
                self.assertEqual(response.json()["billing"],"one_off")
                self.assertEqual(response.json()["provider"],"InfinitePay")
                for p in response.json()["packages"]:
                    self.assertEqual((p["amount_cents"],p["minutes"],p["name"]),ip.offer_values(p["code"],ip.PJ_TERMS))
                self.assertNotIn("private-secret",response.text)
                self.assertNotIn("handle-Test",response.text)
        self.provider.assert_not_called()

    def test_recent_orders_scoped_private_and_without_payment_side_effects(self):
        route=PATH+"/pedidos"
        with patch.dict("os.environ", {"RABBIT_INFINITEPAY_ONEOFF_ORDER_HISTORY": "0"}):
            self.assertEqual(self.client.get(route).status_code,404)
        with patch.dict("os.environ", {"RABBIT_INFINITEPAY_ONEOFF_SUMMARIES": "0"}):
            self.assertEqual(self.client.get(route).status_code,404)
        self.db.side_effect=None
        mine=self.row|{"state":"pending","invoice_slug":"private-not-returned"}
        self.db.return_value=[mine,mine|{"user_id":OID}]
        with patch.dict("os.environ"):
            os.environ.pop("RABBIT_INFINITEPAY_ONEOFF_ORDER_HISTORY", None)
            result=self.client.get(route)
            self.assertEqual(result.status_code,200)
            self.assertEqual(result.headers["cache-control"],"no-store")
            orders=result.json()["orders"]
            self.assertEqual(len(orders),1)
            self.assertEqual(orders[0]["state"],"pending")
            self.assertEqual(orders[0]["order_ref"],REF)
            self.assertNotIn("private-not-returned",result.text)
            self.assertNotIn("user_id",result.text)
            self.assertEqual(self.db.call_args.args[1]["user_id"],"eq."+UID)
            self.db.return_value=[mine|{"valid_until": "2025-01-01T00:00:00+00:00"}]
            self.assertEqual(self.client.get(route).json()["orders"][0]["state"],"expired_link")
            self.db.return_value=[mine|{"state":"settled","confirmed_at":"2025-01-01T00:00:00+00:00"}]
            self.assertEqual(self.client.get(route).json()["orders"][0]["state"],"confirmed")
            self.auth.side_effect=HTTPException(401,"Authentication required")
            self.db.reset_mock()
            self.assertEqual(self.client.get(route).status_code,401)
            self.db.assert_not_called()
            self.provider.assert_not_called()
