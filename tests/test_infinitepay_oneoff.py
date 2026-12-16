from datetime import datetime, timedelta, timezone
from unittest import TestCase
from unittest.mock import Mock

from app.infinitepay_oneoff import SealedQuote, request_payload, provider_headers, validate_link_url, verify_once


class InfiniteOneOffTests(TestCase):
    def setUp(self):
        now=datetime(2026,12,11,22,tzinfo=timezone.utc)
        self.a=SealedQuote("rabbit-infinite-oneoff-"+"a"*32,"rabbit-test-pj","essencial",
                           now+timedelta(minutes=40),now)
        self.b=SealedQuote("rabbit-infinite-oneoff-"+"b"*32,"rabbit-test-pj","creator",
                           now+timedelta(minutes=40),now)
        self.key="inchk_"+"testonly"*4
        self.paid={"paid":True,"success":True,"amount":10000,"paid_amount":10525,"capture_method":"credit_card"}

    def confirm(self, provider, **overrides):
        params=dict(order_nsu=self.a.order_ref,transaction_nsu="transaction-0001",invoice_slug="invoice-0001",
                    key=self.key,provider_post=provider)
        params.update(overrides)
        return verify_once(self.a,**params)

    def test_expiry_and_payload_are_sealed_and_payment_unique(self):
        a=request_payload(self.a); b=request_payload(self.b)
        self.assertEqual(a,request_payload(self.a))
        self.assertEqual(a["options"],{"single_payment":True,"require_delivery_address":False,"valid_until":"2026-12-11T22:40:00+00:00"})
        self.assertEqual((a["items"][0]["price"],b["items"][0]["price"]),(10000,15000))
        self.assertIn("sem vencimento",a["items"][0]["description"]); self.assertIn("sem vencimento",b["items"][0]["description"])
        self.assertEqual(a["handle"],"rabbit-test-pj")
        with self.assertRaises(ValueError):
            SealedQuote(self.a.order_ref,self.a.handle,"studio",self.a.valid_until,self.a.created_at)

    def test_only_verified_original_amount_is_credited(self):
        provider=Mock(return_value=self.paid)
        self.assertEqual(self.confirm(provider)["minutes"],820)
        self.assertEqual(provider.call_args.args[1]["handle"],self.a.handle)
        self.assertEqual(provider.call_args.args[1]["order_nsu"],self.a.order_ref)
        for changes in ({"amount":10525},{"amount":"10000"},{"paid":False},
                        {"capture_method":"transfer"},{"handle":"wrong"},{"order_nsu":self.b.order_ref}):
            with self.subTest(changes=changes):
                provider.return_value=dict(self.paid,**changes)
                self.assertIsNone(self.confirm(provider))

    def test_unrecognized_order_and_url_fail_closed(self):
        provider=Mock(return_value=self.paid)
        self.assertIsNone(self.confirm(provider,order_nsu=self.b.order_ref))
        provider.assert_not_called()
        self.assertEqual(validate_link_url("https://buy.infinitepay.io/rabbit-test/abc"),
                         "https://buy.infinitepay.io/rabbit-test/abc")
        for bad in ("https://buy.infinitepay.io.evil.example/p","http://buy.infinitepay.io/p",
                    "https://evil.example@buy.infinitepay.io/p","https://buy.infinitepay.io/p#fake",
                    "https://buy.infinitepay.io/p "+chr(10)):
            with self.assertRaises(ValueError):
                validate_link_url(bad)
        with self.assertRaises(ValueError):
            provider_headers("not-configured")

    def test_cabral_prices_are_sealed_and_old_payments_unchanged(self):
        from dataclasses import replace
        from app.infinitepay_oneoff import CABRAL_TERMS, CURRENT_TERMS, LEGACY_CABRAL_TERMS
        for base, normal, discounted, minutes in ((self.a,10000,7000,410),(self.b,15000,10500,815)):
            regular=replace(base,terms_version=CURRENT_TERMS)
            promo=replace(base,terms_version=LEGACY_CABRAL_TERMS)
            bonus=replace(base,terms_version=CABRAL_TERMS)
            self.assertEqual(request_payload(bonus)["items"][0]["price"],normal)
            proof=verify_once(bonus,order_nsu=bonus.order_ref,transaction_nsu="test-txn",invoice_slug="test-slug",key=self.key,provider_post=Mock(return_value=dict(self.paid,amount=normal)))
            self.assertEqual(proof["minutes"],533 if base.offer=="essencial" else 1060)
            self.assertEqual(request_payload(regular)["items"][0]["price"],normal)
            self.assertEqual(request_payload(promo)["items"][0]["price"],discounted)
            def check(price):
                return verify_once(promo, order_nsu=promo.order_ref, transaction_nsu="test-txn",
                    invoice_slug="test-slug",key=self.key,
                    provider_post=Mock(return_value=dict(self.paid,amount=price)))
            self.assertIsNone(check(normal))
            self.assertEqual(check(discounted)["minutes"],minutes)
        self.assertEqual(self.confirm(Mock(return_value=self.paid))["minutes"],820)

    def test_merchant_probe_can_read_only_nonexistent_payments(self):
        from unittest.mock import MagicMock, patch
        from app import infinitepay_confirmation as routes
        import json
        opener = MagicMock()
        response = opener.open.return_value.__enter__.return_value
        response.read.return_value = b'{"success":false,"paid":false,"extra":"never log this"}'
        response.status = 200
        with patch.object(routes,"new_merchant_credentials",return_value=("merchant-fixture",self.key)), patch.object(routes,"build_opener",return_value=opener), self.assertLogs(routes.__name__,level="WARNING") as logs:
            routes.read_only_merchant_probe()
        req=opener.open.call_args.args[0]
        self.assertEqual(req.full_url,routes.API+"/payment_check")
        self.assertEqual(req.get_method(),"POST")
        self.assertEqual(json.loads(req.data)["order_nsu"],"rabbit-read-only-probe")
        self.assertEqual(logs.output,["WARNING:app.infinitepay_confirmation:infinitepay_merchant_probe http=200 negative=True"])
