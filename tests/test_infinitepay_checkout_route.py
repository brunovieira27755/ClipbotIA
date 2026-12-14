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
