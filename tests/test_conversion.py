import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app
from app.conversion import checkout_milestone


class ConversionTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.headers = {"Origin": "https://app.rabbitdesign.com.br", "Sec-Fetch-Site": "same-origin", "Content-Type": "text/plain;charset=UTF-8"}
        self.path = "/api/public/conversion"

    def test_only_fixed_events_and_categories_get_logged(self):
        with patch("app.conversion.logger.info") as log:
            r = self.client.post(self.path, content="plans_view:meta", headers=self.headers)
            self.assertEqual(r.status_code, 204)
            self.assertEqual(r.headers["Cache-Control"], "no-store")
            log.assert_called_once_with("rabbit_conversion event=%s channel=%s", "plans_view", "meta")

    def test_starter_demo_and_login_are_coarse_first_party_events(self):
        with patch("app.conversion.logger.info") as log:
            for event in ("buy_starter","demo_play","login_complete"):
                self.assertEqual(self.client.post(self.path, content=event+":tiktok", headers=self.headers).status_code, 204)
                log.assert_called_with("rabbit_conversion event=%s channel=%s",event,"tiktok")
            for body in ("buy_starter:meta:123", "demo_play:https://example.test", "login_complete:viewer@example.test"):
                self.assertEqual(self.client.post(self.path, content=body, headers=self.headers).status_code, 422)
            checkout_milestone("purchase_confirmed","starter")
            log.assert_called_with("rabbit_conversion_server event=%s package=%s","purchase_confirmed","starter")

    def test_never_logs_private_fields_or_untrusted_origin(self):
        with patch("app.conversion.logger.info") as log:
            for body in ("plans_view:email@example.test", "purchase_confirmed:meta", "plans_view:meta\n", "plans_view:meta\n47"):
                self.assertEqual(self.client.post(self.path, content=body, headers=self.headers).status_code, 422)
            self.assertEqual(self.client.post(self.path, content="x"*65, headers=self.headers).status_code, 413)
            self.assertEqual(self.client.post(self.path, content="plans_view:meta", headers=self.headers | {"Origin":"https://other.example","Sec-Fetch-Site":"cross-site"}).status_code, 403)
            log.assert_not_called()

    def test_server_milestones_do_not_accept_extra_dimensions(self):
        with patch("app.conversion.logger.info") as log:
            checkout_milestone("purchase_confirmed", "creator")
            checkout_milestone("purchase_confirmed", "email@example.test")
            checkout_milestone("fake_key", "creator")
            log.assert_called_once_with("rabbit_conversion_server event=%s package=%s", "purchase_confirmed", "creator")

    def test_funnel_signals_never_accept_payloads_or_payment_claims(self):
        with patch("app.conversion.logger.info") as log:
            for e in ("guide_view","guide_cta","guide_login_cta","trial_cta","signup_cta","demo_progress","demo_plan_cta","demo_trial_cta","signup_response","signup_confirmation_required","auth_session","studio_ready","upload_attempt","upload_complete","upload_error","download_click"):
                self.assertEqual(self.client.post(self.path,content=e+":tiktok",headers=self.headers).status_code,204)
                log.assert_called_with("rabbit_conversion event=%s channel=%s",e,"tiktok")
            for body in ("download_click:tiktok:uuid", "upload_error:private.mp4", "auth_session:user@example.invalid","purchase_confirmed:tiktok","render_success:tiktok"):
                self.assertEqual(self.client.post(self.path,content=body,headers=self.headers).status_code,422)
