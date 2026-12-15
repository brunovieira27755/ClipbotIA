import os
from pathlib import Path
import subprocess
from unittest import TestCase, skipUnless
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.main import app
from tests import test_infinitepay_checkout_route as checkout

BODY = checkout.BODY

UID = "00000000-0000-4000-8000-000000000011"


class PartnerAPITest(TestCase):
    def setUp(self):
        self.client=TestClient(app)
        self.auth=self.enterContext(patch("app.main.verified_user",return_value=(
            {"id":UID,"email_confirmed_at":"2026-01-01T00:00:00Z","role":"authenticated","is_anonymous":False},"token")))
        self.rpc=self.enterContext(patch("app.partners.rpc",return_value={"coupons":[],"purchases":[]}))

    def test_customer_pages_do_not_link_to_the_private_partner_area(self):
        for path in ("/", "/dashboard", "/studio"):
            with self.subTest(path=path):
                r=self.client.get(path)
                self.assertEqual(r.status_code,200)
                self.assertNotIn('href="/parceiros',r.text)
                self.assertNotIn("Área do influenciador",r.text)
        dashboard=self.client.get("/dashboard").text
        self.assertIn('id="postpay-coupon-code"',dashboard)
        self.assertNotIn('id="oneoff-coupon"',dashboard)
        self.assertIn('data-buy-package="essencial"',dashboard)
        self.assertIn('data-buy-package="creator"',dashboard)
        self.assertIn('href="/parceiros?admin=1"',self.client.get("/admin").text)
        self.rpc.assert_not_called()

    def test_public_page_serves_no_buyer_data(self):
        r=self.client.get("/parceiros")
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.headers["cache-control"],"no-store")
        self.assertIn("Área do influenciador",r.text)
        self.rpc.assert_not_called()

    def test_report_uses_authenticated_identity_not_supplied_id(self):
        r=self.client.get("/api/partners/dashboard?p_admin=true&partner_id=other")
        self.assertEqual(r.status_code,200)
        self.rpc.assert_called_once_with("report",{"p_partner":UID,"p_admin":False})
        self.assertEqual(r.headers["cache-control"],"no-store")

    def test_unauthenticated_anonymous_and_non_partner_are_denied(self):
        self.auth.side_effect=HTTPException(401)
        self.assertEqual(self.client.get("/api/partners/dashboard").status_code,401)
        self.auth.side_effect=None
        self.auth.return_value[0]["is_anonymous"]=True
        self.assertEqual(self.client.get("/api/partners/dashboard").status_code,403)
        self.rpc.assert_not_called()
        self.auth.return_value[0]["is_anonymous"]=False
        self.rpc.return_value=None
        self.assertEqual(self.client.get("/api/partners/dashboard").status_code,403)

    def test_only_owner_can_create_or_view_all_codes(self):
        self.assertEqual(self.client.get("/api/admin/partners").status_code,403)
        self.assertEqual(self.client.post("/api/admin/partners",json={"code":"ABI","email":"test@example.invalid"}).status_code,403)
        self.rpc.assert_not_called()
        with patch("app.partners.require_owner") as owner:
            self.rpc.return_value={"result":"saved"}
            self.assertEqual(self.client.post("/api/admin/partners",json={"code":" abI ","email":" TEST@example.invalid "}).json(),{"code":"ABI"})
            owner.assert_called_once()
            self.rpc.assert_called_once_with("manage",{"p_code":"ABI","p_email":"test@example.invalid","p_active":None})


class PartnerCheckoutTest(checkout.CheckoutRouteTest):
    def test_coupon_passes_to_atomic_reservation_not_provider_price(self):
        r=self.post(BODY|{"coupon":" abc20 "})
        self.assertEqual(r.status_code,200)
        calls=[c.kwargs["payload"] for c in self.db.call_args_list if c.args[0].endswith("/rabbit_repeat_topup_reserve")]
        self.assertEqual(calls[0]["p_coupon"],"ABC20")
        self.assertEqual(self.provider.call_args.args[1]["items"][0]["price"],10000)
        self.assertNotIn("coupon",self.provider.call_args.args[1])

    def test_malformed_coupon_does_not_issue_a_link(self):
        self.assertEqual(self.post(BODY|{"coupon":"http://fake.invalid"}).status_code,422)
        self.provider.assert_not_called()


class PartnerDatabaseTest(TestCase):
    @skipUnless(os.getenv("RABBIT_PGLITE_MODULE"), "Offline PostgreSQL engine is not installed")
    def test_atomic_attribution_and_private_reports(self):
        subprocess.run(["node", str(Path(__file__).with_name("rabbit_partner_coupons.mjs"))],
                       check=True, timeout=60)

    @skipUnless(os.getenv("RABBIT_PGLITE_MODULE"), "Offline PostgreSQL engine is not installed")
    def test_repeat_topups_and_split_credit_lots(self):
        subprocess.run(["node", str(Path(__file__).with_name("rabbit_repeat_topups.mjs"))],
                       check=True, timeout=60)
