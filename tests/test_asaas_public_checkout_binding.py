"""No-money contract fixtures for eventual general checkout."""
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from app import asaas_live as m

CID="checkout_exact_1"
PID="pay_checkout0001"
SID="sub_checkout0001"
CUS="cus_checkout0001"
ORDER={"id":"order_exact_1","checkout_id":CID,"amount_cents":10000,
       "customer_id":None,"state":"pending","external_ref":"rabbit-asaas-live-"+"a"*32}
EVENT={"event":"CHECKOUT_PAID","checkout":{"id":CID,"status":"PAID","externalReference":ORDER["external_ref"]}}
PAY={"id":PID,"subscription":SID,"customer":CUS,"status":"CONFIRMED",
     "billingType":"CREDIT_CARD","value":100,"originalDueDate":"2026-12-08"}
SUB={"id":SID,"customer":CUS,"value":100,"status":"ACTIVE","billingType":"CREDIT_CARD","cycle":"MONTHLY"}

class PublicCheckoutBinding(unittest.TestCase):
    def test_exact_checkout_does_not_guess_by_price_when_inline_link_is_absent(self):
        def db(path,filters=None,body=None,method=None):
            if filters and filters.get("checkout_id")=="eq."+CID:
                return [ORDER]
            if filters and filters.get("subscription_id")=="eq."+SID:
                return []
            self.assertEqual(path,"rpc/asaas_live_apply_payment")
            self.assertEqual((body["p_order"],body["p_checkout"],body["p_payment"]),
                             (ORDER["id"],CID,PID))
            return {"granted":True,"minutes":320}
        def asa(path,filters=None):
            if path=="payments":
                self.assertEqual(filters["checkoutSession"],CID)
                if "subscription" in filters:
                    self.assertEqual((filters["subscription"],filters["customer"]),(SID,CUS))
                return {"data":[PAY],"hasMore":False}
            return {"payments/"+PID:PAY,"subscriptions/"+SID:SUB}[path]
        with patch.object(m,"db",side_effect=db),patch.object(m,"asaas",side_effect=asa):
            self.assertEqual(m.handle_event(EVENT)["minutes"],320)

    def test_multiple_exact_filter_matches_fail_closed(self):
        with patch.object(m,"db",return_value=[ORDER]) as db,patch.object(
            m,"asaas",return_value={"data":[PAY,{**PAY,"id":"pay_other0001"}],"hasMore":False}):
            with self.assertRaises(HTTPException) as e: m.handle_event(EVENT)
            self.assertEqual(e.exception.status_code,503)
            self.assertEqual(db.call_count,1)

    def test_conflicting_canonical_checkout_fails_closed(self):
        with patch.object(m,"db",side_effect=[[ORDER],[]]) as db,patch.object(
            m,"asaas",side_effect=[{"data":[PAY],"hasMore":False},{**PAY,"checkoutSession":"checkout_other"}]):
            with self.assertRaises(HTTPException) as e: m.handle_event(EVENT)
            self.assertEqual(e.exception.status_code,409)
            self.assertEqual(db.call_count,2)
