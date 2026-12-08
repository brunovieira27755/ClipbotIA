import os
import unittest
from datetime import datetime,timedelta,timezone
from unittest.mock import patch

from fastapi import FastAPI,HTTPException
from fastapi.testclient import TestClient

from app import asaas_live as m

UID="11111111-1111-4111-8111-111111111111"
CID="c7b1c696-b27b-4d3d-80b9-d1c018e387f8"
PID="pay_mock12345"
SID="sub_mock12345"
USER="cus_mock12345"
ORDER="22222222-2222-4222-8222-222222222222"
TEST_TOKEN="fake_production_webhook_token_for_offline_tests"

def env(**changes):
    return {**{"RABBIT_ASAAS_LIVE_RECONCILE":"1","RABBIT_ASAAS_LIVE_PILOT":"1",
        "RABBIT_ASAAS_LIVE_PILOT_USER_ID":UID,"RABBIT_ASAAS_LIVE_PILOT_PLAN":"essencial",
        "RABBIT_ASAAS_LIVE_PILOT_UNTIL":(datetime.now(timezone.utc)+timedelta(minutes=20)).isoformat(),
        "ASAAS_PRODUCTION_WEBHOOK_TOKEN":TEST_TOKEN,"RABBIT_SALES_ENABLED":"0"},**changes}


class AsaasLiveTests(unittest.TestCase):
    def test_pilot_is_private_expiring_and_refuses_public_sales(self):
        with patch.dict(os.environ,env(),clear=True):
            m.assert_private_pilot(UID,"essencial")
            for user,plan in ((ORDER,"essencial"),(UID,"creator")):
                with self.assertRaises(HTTPException) as exc:
                    m.assert_private_pilot(user,plan)
                self.assertEqual(exc.exception.status_code,403)
        for patchenv in ({"RABBIT_SALES_ENABLED":"1"},{"RABBIT_ASAAS_LIVE_RECONCILE":"0"},
                         {"RABBIT_ASAAS_LIVE_PILOT_UNTIL":"2020-01-01T00:00:00+00:00"}):
            with patch.dict(os.environ,env(**patchenv),clear=True),self.assertRaises(HTTPException):
                m.assert_private_pilot(UID,"essencial")

    def test_key_cannot_cross_environment_and_redirect_is_fixed(self):
        for k in ("$aact_hmlg_"+"x"*40,""):
            with patch.dict(os.environ,{"ASAAS_PRODUCTION_API_KEY":k}),self.assertRaises(HTTPException):
                m.production_key()
        self.assertEqual(m.hosted_link(CID),"https://asaas.com/checkoutSession/show?id="+CID)
        with self.assertRaises(HTTPException):
            m.hosted_link("https://example.org")

    def test_document_upload_is_not_production_approval(self):
        with patch.object(m,"asaas",return_value={"general":"AWAITING_APPROVAL","documentation":"APPROVED",
                          "commercialInfo":"APPROVED","bankAccountInfo":"PENDING","owner":"private"}):
            out=m.account_check()
            self.assertFalse(out["ready"])
            self.assertNotIn("owner",out)

    def test_token_fail_closed_and_body_bound(self):
        a=FastAPI();a.include_router(m.router);c=TestClient(a)
        with patch.dict(os.environ,env(),clear=True),patch.object(m,"handle_event") as handler:
            path="/api/asaas/production/webhook"
            self.assertEqual(c.post(path,json={}).status_code,401)
            self.assertEqual(c.post(path,content="x"*65537,headers={"asaas-access-token":TEST_TOKEN}).status_code,413)
            handler.assert_not_called()

    def test_only_provider_verified_paid_event_reaches_grant(self):
        p={"id":PID,"subscription":SID,"customer":USER,"checkoutSession":CID,
           "billingType":"CREDIT_CARD","status":"CONFIRMED","value":100,"dueDate":"2026-12-07"}
        s={"id":SID,"customer":USER,"value":100,"billingType":"CREDIT_CARD","cycle":"MONTHLY","status":"ACTIVE"}
        order={"id":ORDER,"checkout_id":CID,"amount_cents":10000,"customer_id":None}
        event={"event":"PAYMENT_CONFIRMED","payment":{"id":PID,"status":"RECEIVED","value":1}}
        with patch.object(m,"asaas",side_effect=[p,s]) as api,patch.object(m,"db",side_effect=[[],[order],{"granted":True}]) as db:
            self.assertTrue(m.handle_event(event)["granted"])
            self.assertEqual([c.args[0] for c in api.call_args_list],["payments/"+PID,"subscriptions/"+SID])
            self.assertEqual(db.call_args.args[0],"rpc/asaas_live_apply_payment")
            self.assertEqual(db.call_args.kwargs["body"]["p_amount"],10000)
        for change in ({"status":"PENDING"},{"status":"CONFIRMED","value":101},{"billingType":"PIX"}):
            with patch.object(m,"asaas",return_value={**p,**change}),patch.object(m,"db",side_effect=[[],[order]]) as db:
                try: self.assertTrue(m.handle_event(event)["ignored"])
                except HTTPException as e: self.assertEqual(e.status_code,409)
                self.assertTrue(all("rpc/" not in c.args[0] for c in db.call_args_list))

    def test_refund_holds_instead_of_grant_even_if_provider_status_still_paid(self):
        p={"id":PID,"subscription":SID,"customer":USER,"checkoutSession":CID,"billingType":"CREDIT_CARD",
           "status":"RECEIVED","refunds":[{"amount":20}],"value":100}
        order={"id":ORDER,"checkout_id":CID,"amount_cents":10000,"customer_id":None}
        with patch.object(m,"asaas",return_value=p),patch.object(m,"db",side_effect=[[],[order],{"review":True}]) as db:
            self.assertTrue(m.handle_event({"event":"PAYMENT_RECEIVED","payment":{"id":PID}})["review"])
            self.assertEqual(db.call_args.args[0],"rpc/asaas_live_hold")

    def test_missing_inline_checkout_is_verified_through_asaas_list(self):
        p={"id":PID,"subscription":SID,"customer":USER,"billingType":"CREDIT_CARD",
           "status":"CONFIRMED","value":100,"dueDate":"2026-12-07"}
        sub={"id":SID,"customer":USER,"value":100,"billingType":"CREDIT_CARD","cycle":"MONTHLY","status":"ACTIVE"}
        order={"id":ORDER,"checkout_id":CID,"amount_cents":10000,"customer_id":None}
        event={"event":"PAYMENT_CONFIRMED","payment":{"id":PID,"checkoutSession":"untrusted"}}
        for rows, expected in [([p],"granted"),([dict(p,customer="cus_other1")],"queued"),
                               ([dict(p,checkoutSession="wrong_ref")],"queued"),([],"queued")]:
            with self.subTest(expected=expected,rows=rows):
                result={"granted":True} if expected=="granted" else {"queued":True}
                with patch.object(m,"asaas",side_effect=[p,{"data":rows,"hasMore":False},sub]) as api, \
                     patch.object(m,"db",side_effect=[[],[order],result]) as db:
                    self.assertTrue(m.handle_event(event)[expected])
                    self.assertEqual(api.call_args_list[1].kwargs["filters"]["checkoutSession"],CID)
                    self.assertEqual(api.call_count,3 if expected=="granted" else 2)
                    self.assertEqual(db.call_args.args[0],"rpc/asaas_live_apply_payment" if expected=="granted"
                                     else "rpc/asaas_live_queue_review")

    def test_held_paid_event_requires_persistent_review(self):
        p={"id":PID,"subscription":SID,"customer":USER,"checkoutSession":CID,"billingType":"CREDIT_CARD",
           "status":"CONFIRMED","value":100,"dueDate":"2026-12-07"}
        sub={"id":SID,"customer":USER,"value":100,"billingType":"CREDIT_CARD","cycle":"MONTHLY","status":"ACTIVE"}
        order={"id":ORDER,"checkout_id":CID,"amount_cents":10000,"customer_id":None}
        event={"event":"PAYMENT_CONFIRMED","payment":{"id":PID}}
        for queued in (True,False):
            with patch.object(m,"asaas",side_effect=[p,sub]), \
                 patch.object(m,"db",side_effect=[[],[order],{"review":True},{"queued":queued}]) as db:
                if queued:
                    self.assertTrue(m.handle_event(event)["queued"])
                else:
                    with self.assertRaises(HTTPException) as ex: m.handle_event(event)
                    self.assertEqual(ex.exception.status_code,503)
                self.assertEqual(db.call_args.kwargs["body"]["p_reason"],"grant_held")

    def test_private_offer_only_for_configured_account_and_production_key(self):
        settings=env(ASAAS_PRODUCTION_API_KEY="$aact_prod_"+"x"*40)
        with patch.dict(os.environ,settings,clear=True):
            self.assertEqual(m.pilot_offer(UID),{"code":"essencial","amount_cents":10000})
            self.assertIsNone(m.pilot_offer(ORDER))
            with patch.dict(os.environ,{"RABBIT_SALES_ENABLED":"1"}):
                self.assertIsNone(m.pilot_offer(UID))
            with patch.dict(os.environ,{"ASAAS_PRODUCTION_API_KEY":"invalid"}):
                self.assertIsNone(m.pilot_offer(UID))
