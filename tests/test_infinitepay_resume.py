from datetime import datetime, timezone, timedelta
from unittest import TestCase
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import main, infinitepay_confirmation as ip

UID = "00000000-0000-4000-8000-000000000031"
OTHER = "00000000-0000-4000-8000-000000000032"
REF = "rabbit-infinite-oneoff-"+"a"*32
BUY = "https://buy.infinitepay.io/rabbit-fixture/example"
API = "/api/checkout/infinitepay/avulso/pedidos/"+REF+"/retomar"

class ResumeCheckoutTest(TestCase):
    def setUp(self):
        self.web = TestClient(main.app)
        self.enterContext(patch.object(ip,"order_history_enabled",return_value=True))
        self.enterContext(patch.object(ip,"configured_merchants",return_value={"rabbit-pj-fixture":("PJ","fixture")}))
        self.enterContext(patch.object(ip,"create_link",side_effect=AssertionError("Never create a link")))
        self.auth = self.enterContext(patch.object(main,"verified_user",return_value=({"id":UID},"fixture")))
        self.row = {"id":UID,"user_id":UID,"state":"pending","order_ref":REF,"handle":"rabbit-pj-fixture",
                    "valid_until":(datetime.now(timezone.utc)+timedelta(minutes=10)).isoformat(),"link_url":BUY}
        self.notices = []
        self.calls = []
        self.second = None
        self.enterContext(patch.object(ip,"service",side_effect=self.db))

    def db(self,path,query=None,*,method="GET"):
        self.assertEqual(method,"GET")
        self.calls.append(path)
        if path.endswith("/infinitepay_oneoff_orders"):
            self.assertEqual(query["user_id"],"eq."+UID)
            self.assertEqual(query["order_ref"],"eq."+REF)
            return [self.second if self.second and self.calls.count(path)>1 else self.row]
        if path.endswith("/infinitepay_oneoff_notices"):
            self.assertEqual(query["order_id"],"eq."+UID)
            return self.notices
        raise AssertionError(path)

    def test_own_open_order_reuses_one_link(self):
        r=self.web.get(API)
        self.assertEqual(r.json(),{"state":"pending","checkout_url":BUY})
        self.assertIn("no-store", r.headers["cache-control"])
        self.assertEqual(len(self.calls),3)

    def test_wrong_owner_and_signed_out_no_link(self):
        self.row["user_id"]=OTHER
        self.assertEqual(self.web.get(API).status_code,404)
        self.auth.side_effect=HTTPException(401)
        self.calls.clear()
        self.assertEqual(self.web.get(API).status_code,401)
        self.assertFalse(self.calls)

    def test_confirmed_expired_invalid_or_notice_never_exposes_link(self):
        start=self.row.copy()
        for updates, notices, wanted in [
            ({"state":"settled"}, [], "confirmed"),
            ({"state":"issuing"}, [], "checking"),
            ({"valid_until":"2026-01-01T00:00:00+00:00"}, [], "expired_link"),
            ({"link_url":None}, [], "checking"),
            ({},[{"state":"queued"}],"checking"),
            ({},[{"state":"review"}],"checking"),
        ]:
            self.row=start | updates
            self.notices=notices
            self.assertEqual(self.web.get(API).json(),{"state":wanted})

    def test_settled_while_reading_does_not_return_link(self):
        self.second=self.row | {"state":"settled"}
        self.assertEqual(self.web.get(API).json(),{"state":"confirmed"})
