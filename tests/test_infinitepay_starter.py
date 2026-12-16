from datetime import datetime, timedelta, timezone
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import infinitepay_confirmation as ip
from app import main
from app.infinitepay_oneoff import PJ_TERMS

UID = "00000000-0000-4000-8000-000000000021"
OTHER = "00000000-0000-4000-8000-000000000023"
HANDLE = "rabbit-fixture-pj"
PATH = "/api/checkout/infinitepay/avulso"
ENV = {
    "RABBIT_INFINITEPAY_ONEOFF_NEW_MERCHANT":"PJ",
    "RABBIT_INFINITEPAY_PJ_HANDLE":HANDLE,
    "RABBIT_INFINITEPAY_PJ_KEY":"inchk_test_pj_fixture",
    "RABBIT_INFINITEPAY_TERMS_VERSION":PJ_TERMS,
    "RABBIT_INFINITEPAY_ONEOFF_SALES":"public",
    "RABBIT_INFINITEPAY_STARTER_ENABLED":"1",
    "RABBIT_INFINITEPAY_STUDIO_ENABLED":"1",
    "RABBIT_INFINITEPAY_ONEOFF_SUMMARIES":"1",
    "RABBIT_INFINITEPAY_ONEOFF_CONFIRMATIONS":"1",
}
TERMS = dict(version=PJ_TERMS, credit_days=0,
             terms_text="Condições fictícias da oferta.", post_expiry_text="Política fictícia de download.")


class StarterCheckoutTest(TestCase):
    def setUp(self):
        self.client = TestClient(main.app)
        self.enterContext(patch.dict("os.environ", ENV, clear=True))
        self.auth = self.enterContext(patch("app.main.verified_user", return_value=({"id":UID},"fixture")))
        self.enterContext(patch("app.seller_identity.public_disclosure_ready", return_value=True))
        self.enterContext(patch.object(ip, "worker_available", return_value=True))
        self.provider = self.enterContext(patch.object(ip, "create_link", side_effect=lambda *a: {
            "url":"https://buy.infinitepay.io/rabbit-fixture/checkout-"+a[1]["order_nsu"]}))
        self.verify = self.enterContext(patch.object(ip, "payment_check", return_value={
            "success":True,"paid":True,"amount":3000,"capture_method":"pix","currency":"BRL"}))
        self.db = self.enterContext(patch.object(ip, "service", side_effect=self.fake_service))
        self.rows = {}
        self.credits = 0
        self.ready = True

    def fake_service(self,path,query=None,payload=None,method="GET"):
        if path.endswith("rabbit_starter_checkout_ready"):
            if self.ready is None:
                raise HTTPException(404,"No fixture migration")
            return self.ready
        if path.endswith("infinitepay_studio_ready"):
            return True
        if path.endswith("infinitepay_oneoff_terms"):
            return [TERMS.copy()]
        if path.endswith("rabbit_starter_reserve"):
            self.assertEqual(set(payload), {"p_user","p_offer","p_handle","p_terms_version","p_attempt"})
            self.assertEqual((payload["p_offer"],payload["p_terms_version"],payload["p_handle"]),("starter",PJ_TERMS,HANDLE))
            if payload["p_attempt"] not in self.rows:
                now = datetime.now(timezone.utc)
                order_id = uuid4()
                self.rows[payload["p_attempt"]] = dict(
                    id=str(order_id), order_ref="rabbit-infinite-oneoff-"+order_id.hex,
                    user_id=UID, offer="starter", handle=HANDLE, state="reserved",
                    terms_version=PJ_TERMS, amount_cents=3000, minutes=60, credit_days=0,
                    created_at=now.isoformat(), valid_until=(now+timedelta(minutes=40)).isoformat(),
                    invoice_slug=None, transaction_nsu=None,
                )
            return self.rows[payload["p_attempt"]].copy()
        if path.endswith("infinitepay_oneoff_claim_issue") or path.endswith("infinitepay_oneoff_bind_link"):
            self.assertEqual(payload["p_user"],UID)
            order = next(o for o in self.rows.values() if o["id"] == payload["p_order"])
            order["state"]="issuing"
            if path.endswith("infinitepay_oneoff_bind_link"):
                order.update(state="pending", link_url=payload["p_url"])
            return True
        if path.endswith("infinitepay_oneoff_orders"):
            rows = [o for o in self.rows.values() if query.get("user_id","eq."+UID) == "eq."+UID
                    and query.get("order_ref","eq."+o["order_ref"]) == "eq."+o["order_ref"]]
            return [dict(o) for o in rows]
        if path.endswith("rabbit_fast_checkout_coupon"):
            rows=self.fake_service("infinitepay_oneoff_orders",{"order_ref":"eq."+payload["p_ref"],
                                                             "user_id":"eq."+payload["p_user"]})
            return {"status":"not_found"} if not rows else (
                {"status":"paid","bonus_minutes":0,"eligible":False} if payload["p_code"] is None
                else {"status":"unavailable"})
        if path.endswith("infinitepay_oneoff_settle"):
            order=next(o for o in self.rows.values() if o["order_ref"]==payload["p_ref"])
            self.assertEqual((payload["p_amount"],payload["p_handle"],order["state"]),(3000,HANDLE,"pending"))
            order.update(state="settled",confirmed_at=datetime.now(timezone.utc).isoformat(),
                         transaction_nsu=payload["p_transaction"],invoice_slug=payload["p_invoice"])
            self.credits+=60
            return {"granted":True,"minutes":60}
        if path.endswith("infinitepay_oneoff_summary"):
            rows=self.fake_service("infinitepay_oneoff_orders",{"order_ref":"eq."+payload["p_ref"],
                                                             "user_id":"eq."+payload["p_user"]})
            return (rows[0]|TERMS|{"price_cents":3000,"expires_at":None}) if rows else None
        raise AssertionError(path)

    def body(self, attempt=None):
        return dict(offer="starter",terms_version=PJ_TERMS,accepted=True,attempt=attempt or str(uuid4()))

    def quick(self, body):
        return self.client.post(PATH+"/rapido",json=body)

    def test_catalog_and_gate_leave_old_offers_untouched(self):
        packages=[("starter",3000,60),("essencial",10000,410),("creator",15000,815)]
        def catalog():
            return [(p["code"],p["amount_cents"],p["minutes"])
                    for p in self.client.get(PATH+"/catalogo").json()["packages"]]
        self.assertEqual(catalog(),packages)
        self.assertEqual(self.client.get(PATH+"/oferta/starter").json()["credit_days"],0)
        with patch.dict("os.environ",{"RABBIT_INFINITEPAY_STARTER_ENABLED":"0"}):
            self.assertEqual(catalog(),packages[1:])
            self.assertEqual(self.quick(self.body()).status_code,404)
        for self.ready in (False,None):
            self.assertEqual(catalog(),packages[1:])
            self.assertEqual(self.quick(self.body()).status_code,404)
        self.provider.assert_not_called()

    def test_balanced_single_charge_only_after_verification(self):
        first=self.body()
        a=self.quick(first).json()
        self.assertEqual(self.quick(first).json(),a)
        self.provider.assert_called_once()
        self.assertEqual(self.provider.call_args.args[1]["items"][0]["price"],3000)
        self.assertEqual(self.provider.call_args.args[1]["items"][0]["quantity"],1)
        self.assertIn("60 min",self.provider.call_args.args[1]["items"][0]["description"])
        self.assertTrue(self.provider.call_args.args[1]["options"]["single_payment"])
        b=self.quick(self.body()).json()
        self.assertNotEqual(a["order_ref"],b["order_ref"])
        self.assertEqual(self.credits,0)
        def settle(order,index):
            return self.client.post(PATH+"/verify",json={
                "order_nsu":order["order_ref"], "transaction_nsu":f"starter-tx-{index}",
                "slug":f"starter-invoice-{index}",
            })
        full=self.verify.return_value.copy()
        for failure in ({"paid":False},{"amount":10000},{"currency":"USD"},{"handle":"wrong-pj"}):
            self.verify.return_value=full|failure
            self.assertEqual(settle(a,1).status_code,409)
            self.assertEqual(self.credits,0)
        self.verify.return_value=full
        self.assertEqual(settle(a,1).json(),{"status":"credited"})
        self.assertEqual(self.credits,60)
        self.assertEqual(settle(a,1).json(),{"status":"credited"})
        self.assertEqual(self.credits,60)
        self.assertEqual(settle(b,2).json(),{"status":"credited"})
        self.assertEqual(self.credits,120)
        self.assertIn("Starter avulso: R$ 30,00 | 60 minutos",
                      self.client.get(PATH+"/pedidos/"+a["order_ref"]+"/resumo.txt").text)
        self.assertTrue(all(o["offer"]=="starter" and o["state"]=="confirmed"
                            for o in self.client.get(PATH+"/pedidos").json()["orders"]))
        coupon=PATH+"/pedidos/"+a["order_ref"]+"/cupom"
        self.assertFalse(self.client.get(coupon).json()["eligible"])
        self.assertEqual(self.client.post(coupon,json={"coupon":"CABRAL30"}).json(),{"status":"unavailable"})
        self.assertEqual(self.credits,120)
        self.auth.return_value=({"id":OTHER},"fixture")
        self.assertEqual(self.client.get(coupon).status_code,404)
        self.assertEqual(settle(a,1).status_code,404)

    def test_coupon_or_unaccepted_offer_never_creates_provider_link(self):
        self.assertEqual(self.client.get(PATH+"/oferta/starter?coupon=CABRAL30").status_code,422)
        for endpoint in ("/rapido","/checkout"):
            for data in ({"coupon":"CABRAL30"}, {"coupon":"AUTRE"}, {"accepted":False}, {"amount_cents":1}):
                self.assertEqual(self.client.post(PATH+endpoint,json=self.body()|data).status_code,422)
        self.provider.assert_not_called()
        self.assertFalse(self.rows)
