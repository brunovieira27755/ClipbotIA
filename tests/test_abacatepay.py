import base64
import hashlib
import hmac
import os
import unittest
from unittest.mock import patch
from fastapi import HTTPException
from app import abacatepay as aba

ORDER = {"id":"order-01","user_id":"user-id","external_id":"rabbit-test","product_id":"prod_correct01",
         "checkout_id":"bill_correct01","amount_cents":10000}
CHECKOUT = {"id":"bill_correct01","externalId":"rabbit-test","devMode":True,"status":"PAID","amount":10000,
            "items":[{"id":"prod_correct01","quantity":1}],"customerId":"cust_correct01"}
SUB = {"id":"subs_correct01","checkoutId":"bill_correct01","customerId":"cust_correct01","devMode":True,
       "status":"ACTIVE","amount":10000,"updatedAt":"2026-12-03T00:00:02Z",
       "currentPeriodStart":"2026-12-03T00:00:00Z","currentPeriodEnd":"2027-01-03T00:00:00Z"}
def event(**overrides):
    obj={"event":"subscription.completed","apiVersion":2,"devMode":True,"id":"log_correct01",
         "data":{"subscription":{"id":SUB["id"],"frequency":"MONTHLY","currency":"BRL"},
                 "checkout":{"id":CHECKOUT["id"]},"payment":{"id":"card_goodpay01","status":"APPROVED",
                     "paidAmount":10000,"updatedAt":"2026-12-03T00:00:02Z"}}}
    obj.update(overrides)
    return obj

class AbacatePayTests(unittest.TestCase):
    def test_raw_body_signature_requires_store_secret(self):
        raw=b'{"amount": 10000}'
        secret="s"*40
        signature=base64.b64encode(hmac.digest(aba.PUBLIC_HMAC.encode(),raw,"sha256")).decode()
        self.assertTrue(aba.signed_body(raw,secret,signature,secret))
        self.assertFalse(aba.signed_body(raw+b" ",secret,signature,secret))
        self.assertFalse(aba.signed_body(raw,"x"*40,signature,secret))
        self.assertFalse(aba.signed_body(raw,secret,None,secret))

    def test_checkout_must_match_price_product_order_mode(self):
        self.assertEqual(aba.validate_checkout(CHECKOUT,ORDER,True,{"PAID"}),CHECKOUT["id"])
        for fields in ({"amount":99},{"devMode":False},{"externalId":"another-order"},{"items":[{"id":"prod_wrong01","quantity":1}]},{"status":"PENDING"}):
            with self.subTest(fields=fields),self.assertRaises(HTTPException):
                aba.validate_checkout(dict(CHECKOUT,**fields),ORDER,True,{"PAID"})

    def test_no_open_redirect(self):
        bill=CHECKOUT["id"]
        self.assertEqual(aba.safe_link("https://app.abacatepay.com/pay/"+bill,bill),"https://app.abacatepay.com/pay/"+bill)
        for link in ("https://example.com/pay/"+bill,"https://app.abacatepay.com@invalid.test/pay/"+bill,
                     "https://app.abacatepay.com/pay/bill_other01","http://app.abacatepay.com/pay/"+bill):
            with self.assertRaises(HTTPException):
                aba.safe_link(link,bill)

    @patch.dict(os.environ,{"RABBIT_ABACATEPAY_MODE":"sandbox","RABBIT_ABACATEPAY_TEST_USER_IDS":"user-id"})
    def test_verified_subscription_reaches_atomic_rpc(self):
        with patch.object(aba,"db",side_effect=[[ORDER],"sandbox_recorded"]) as db_mock,patch.object(aba,"provider",side_effect=[SUB,CHECKOUT]):
            self.assertEqual(aba.accept_event(event()),{"status":"sandbox_recorded"})
            call=db_mock.call_args
            self.assertEqual(call.args[0],"rpc/reconcile_abacate_subscription")
            self.assertEqual(call.kwargs["body"]["p_payment"],"card_goodpay01")

    @patch.dict(os.environ,{"RABBIT_ABACATEPAY_MODE":"sandbox","RABBIT_ABACATEPAY_TEST_USER_IDS":"user-id"})
    def test_unconfirmed_and_stale_events_do_not_grant(self):
        for change,expected in (({"status":"PENDING"},"not_active"),
                                ({"currentPeriodStart":"2027-01-03T00:00:00Z","currentPeriodEnd":"2027-02-03T00:00:00Z"},"outside_current_cycle")):
            with patch.object(aba,"db",return_value=[ORDER]) as data,patch.object(aba,"provider",side_effect=[dict(SUB,**change),CHECKOUT]):
                self.assertEqual(aba.accept_event(event()),{"status":expected})
                self.assertEqual(data.call_count,1)

    @patch.dict(os.environ,{"RABBIT_ABACATEPAY_MODE":"sandbox"})
    def test_mode_mismatch_and_other_payment_event_do_not_touch_db(self):
        with patch.object(aba,"db") as data:
            with self.assertRaises(HTTPException):
                aba.accept_event(event(devMode=False))
            self.assertEqual(aba.accept_event(event(event="checkout.completed")),{"status":"ignored"})
            data.assert_not_called()

    @patch.dict(os.environ,{"RABBIT_ABACATEPAY_MODE":"sandbox","RABBIT_ABACATEPAY_TEST_USER_IDS":"qa-only"})
    def test_checkout_cannot_be_opened_from_regular_account(self):
        with patch("app.main.verified_user",return_value=({"id":"regular-user"},None)),patch.object(aba,"provider") as call:
            with self.assertRaises(HTTPException) as exc:
                aba.create_checkout(aba.CheckoutPlan(plan_code="essencial"),"Bearer sample")
            self.assertEqual(exc.exception.status_code,503)
            call.assert_not_called()
