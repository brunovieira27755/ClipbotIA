"""Exercise the checkout orchestration without a live link or external request."""
from datetime import datetime,timedelta,timezone
from unittest import TestCase
from unittest.mock import Mock

from app.infinitepay_oneoff import API,stage_checkout

UID="00000000-0000-4000-8000-000000000001"
OID="00000000-0000-4000-8000-000000000002"
HANDLE="rabbit-fixture-pj"
KEY="inchk_fixture_fixture_fixture"
LINK="https://buy.infinitepay.io/rabbit-fixture-pj/order-1"
NOW=datetime(2026,12,12,18,tzinfo=timezone.utc)


class IssuanceTest(TestCase):
    def setUp(self):
        self.row={"id":OID,"user_id":UID,"offer":"essencial","handle":HANDLE,"terms_version":"fixture-v1",
                  "amount_cents":10000,"minutes":820,"state":"reserved",
                  "order_ref":"rabbit-infinite-oneoff-"+"c"*32,"created_at":NOW.isoformat(),
                  "valid_until":(NOW+timedelta(minutes=40)).isoformat()}
        self.provider=Mock(return_value={"url":LINK})
        self.rpc=Mock(side_effect=self.fixture)

    def fixture(self,name,params):
        if name.endswith("reserve"):
            return self.row.copy()
        if name.endswith("claim_issue"):
            if self.row["state"] != "reserved": return False
            self.row["state"]="issuing"
        if name.endswith("bind_link"):
            self.row.update(state="pending",link_url=params["p_url"])
        return True

    def issue(self,**kw):
        return stage_checkout(**(dict(user_id=UID,offer="essencial",terms_version="fixture-v1",
            merchant=HANDLE,key=KEY,now=NOW,studio_ready=True,db_rpc=self.rpc,provider_post=self.provider)|kw))

    def test_closed_does_not_touch_order_or_provider(self):
        self.assertEqual(self.issue(studio_ready=False,key=""),{"status":"closed"})
        self.assertEqual(self.issue(merchant=None,key=""),{"status":"closed"})
        self.provider.assert_not_called()
        self.rpc.assert_not_called()

    def test_only_one_link_reuses_quote_and_persists_first(self):
        first=self.issue()
        self.assertEqual(first["checkout_url"],LINK)
        self.assertEqual(self.row["link_url"],LINK)
        self.assertEqual(first,self.issue())
        self.provider.assert_called_once()
        url,payload,headers=self.provider.call_args.args
        self.assertEqual(url,API+"/links")
        self.assertEqual(headers,{"X-Api-Key":KEY})
        self.assertEqual(payload["handle"],HANDLE)
        self.assertEqual(payload["items"][0]["price"],10000)
        self.assertEqual(payload["options"],{"single_payment":True,"valid_until":self.row["valid_until"]})
        self.assertEqual(self.issue(now=NOW+timedelta(hours=1)),{"status":"verification_required"})

    def test_timeout_or_wrong_link_does_not_retry(self):
        for effect in (TimeoutError(),lambda *_: {"url":"https://example.invalid/checkout"}):
            with self.subTest(effect=effect):
                self.row["state"]="reserved"
                self.provider.reset_mock()
                self.provider.side_effect=effect
                self.assertEqual(self.issue(),{"status":"verification_required"})
                self.assertEqual(self.row["state"],"issuing")
                self.assertEqual(self.issue(),{"status":"verification_required"})
                self.provider.assert_called_once()

    def test_owner_or_budget_mismatch_blocks_side_effect(self):
        self.row["user_id"]=OID
        with self.assertRaises(ValueError):
            self.issue()
        self.row["user_id"]=UID
        self.row["amount_cents"]=15000
        with self.assertRaises(ValueError):
            self.issue()
        self.provider.assert_not_called()

    def test_campaign_limit_or_missing_terms_never_creates_link(self):
        for status in ("conflict","sold_out","capacity_held","terms_unavailable"):
            self.rpc.side_effect=None
            self.rpc.return_value={status:True}
            self.assertEqual(self.issue(),{"status":status})
        self.provider.assert_not_called()

    def test_link_is_not_returned_until_bound(self):
        old=self.rpc.side_effect
        self.rpc.side_effect=lambda name,params: False if name.endswith("bind_link") else old(name,params)
        self.assertEqual(self.issue(),{"status":"verification_required"})
        self.assertEqual(self.issue(),{"status":"verification_required"})
        self.provider.assert_called_once()
