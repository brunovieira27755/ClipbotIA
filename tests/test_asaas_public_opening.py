import os
import unittest
from unittest.mock import patch
from fastapi import HTTPException
from app import asaas_live as live, main
from app.checkout_models import CheckoutPlan


ENV={"RABBIT_ASAAS_PUBLIC_CHECKOUT":"1","RABBIT_ASAAS_LIVE_RECONCILE":"1",
     "ASAAS_PRODUCTION_API_KEY":"$aact_prod_"+"X"*32,
     "ASAAS_PRODUCTION_WEBHOOK_TOKEN":"W"*40}
USER="11111111-1111-4111-8111-111111111111"


class PublicAsaasTests(unittest.TestCase):
    def test_requires_explicit_official_selection_without_legacy_or_pilot(self):
        for overrides,want in [({},True),({"RABBIT_SALES_ENABLED":"1"},False),
                ({"RABBIT_ASAAS_LIVE_PILOT":"1"},False),
                ({"RABBIT_ASAAS_LIVE_RECONCILE":"0"},False),
                ({"RABBIT_ASAAS_PUBLIC_CHECKOUT":"0"},False),
                ({"ASAAS_PRODUCTION_API_KEY":""},False)]:
            with self.subTest(overrides=overrides),patch.dict(os.environ,{**ENV,**overrides},clear=True),patch("app.seller_identity.public_disclosure_ready",return_value=True):
                self.assertEqual(live.public_checkout_ready(),want)
                self.assertEqual(main.config()["sales_enabled"],want)
                if not want:
                    with patch.object(main,"verified_user") as auth:
                        with self.assertRaises(HTTPException) as err:
                            live.create_public_checkout(CheckoutPlan(plan_code="essencial"),None)
                        self.assertEqual(err.exception.status_code,503)
                        auth.assert_not_called()

    def test_three_prices_are_server_side_and_created_orders_do_not_grant_entitlements(self):
        for plan,price in (("essencial",100),("creator",150),("studio",250)):
            def dp(path,query=None,body=None,method=None):
                if path=="rpc/asaas_public_begin":
                    self.assertEqual(body["p_amount"],price*100)
                    return {"external_ref":body["p_external_ref"],"plan_code":plan,"user_id":USER,"source":"public"}
                self.assertEqual(path,"asaas_live_orders")
                self.assertEqual(body,{"checkout_id":"checkout_fixture","state":"pending"})
                return [body]
            with patch.dict(os.environ,ENV,clear=True),patch("app.seller_identity.public_disclosure_ready",return_value=True),patch.object(main,"verified_user",return_value=({"id":USER},"fixture")),patch.object(live,"db",side_effect=dp),patch.object(live,"account_check",return_value={"ready":True}),patch.object(live,"asaas",return_value={"id":"checkout_fixture"}) as merchant:
                result=live.create_public_checkout(CheckoutPlan(plan_code=plan),"Bearer fixture")
                self.assertEqual(result["checkout_url"],"https://asaas.com/checkoutSession/show?id=checkout_fixture")
                self.assertFalse(result["pilot"])
                payload=merchant.call_args.args[1]
                self.assertEqual(payload["items"][0]["value"],price)
                self.assertEqual(payload["subscription"]["cycle"],"MONTHLY")
                self.assertNotIn("endDate",payload["subscription"])

    def test_public_never_reuses_historical_pilot_or_uncertain_checkout(self):
        for source,state in (("pilot","pending"),("public","creating"),("public","review")):
            row={"user_id":USER,"plan_code":"creator","external_ref":"other",
                "source":source,"state":state,"checkout_id":"checkout_fixture",
                "valid_until":"2099-01-01T00:00:00+00:00"}
            with patch.object(live,"db",return_value=row),patch.object(live,"asaas") as merchant,patch.object(live,"account_check",return_value={"ready":True}):
                with self.assertRaises(HTTPException) as err:
                    live.start_checkout(USER,"creator",pilot=False)
                self.assertEqual(err.exception.status_code,409)
                merchant.assert_not_called()

    def test_terminal_signal_must_match_payload_and_exact_checkout(self):
        with patch.object(live,"db",return_value={"closed_unpaid":True}) as db:
            with self.assertRaises(HTTPException):
                live.handle_event({"event":"CHECKOUT_EXPIRED","checkout":{"id":"checkout_fixture","status":"PAID"}})
            db.assert_not_called()
            r=live.handle_event({"event":"CHECKOUT_EXPIRED","checkout":{"id":"checkout_fixture","status":"EXPIRED"}})
            self.assertTrue(r["closed_unpaid"])
            self.assertEqual(db.call_args.kwargs["body"],{"p_checkout":"checkout_fixture","p_status":"EXPIRED","p_external_ref":None})
