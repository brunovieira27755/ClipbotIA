import os
import unittest
from unittest.mock import patch

from scripts import stripe_sandbox_checkout as probe


class StripeSandboxProbeTests(unittest.TestCase):
    def test_rejects_production_before_network(self):
        for key in ("", "pk_test_x", "sk_live_x", "rk_live_x"):
            with patch.dict(os.environ, {"RABBIT_STRIPE_TEST_KEY": key}), patch.object(probe, "build_opener") as network:
                with self.assertRaises(probe.ProbeError):
                    probe.create("essencial", "round-001")
                network.assert_not_called()

    def test_checkout_prices_in_brl_per_month(self):
        for plan, amount in {"essencial": 10_000, "creator": 15_000, "pro": 25_000}.items():
            fields = probe.plan_fields(plan)
            self.assertEqual(fields["line_items[0][price_data][unit_amount]"], str(amount))
            self.assertEqual(fields["line_items[0][price_data][currency]"], "brl")
            self.assertEqual(fields["line_items[0][price_data][recurring][interval]"], "month")
            self.assertEqual(fields["mode"], "subscription")

    def session(self, **overrides):
        return {"id": "cs_test_fixture1", "livemode": False, "mode": "subscription",
                "metadata": {"rabbit_probe": "sandbox_only", "rabbit_plan": "essencial"},
                "url": "https://checkout.stripe.com/c/pay/cs_test_fixture1#fixture",
                "currency": "brl", "amount_total": 10000, "status": "complete", "payment_status": "paid",
                "line_items": {"has_more": False, "data": [{"quantity": 1, "price": {
                    "currency": "brl", "unit_amount": 10000,
                    "recurring": {"interval": "month", "interval_count": 1}}}]}, **overrides}

    def test_create_uses_idempotency_and_checks_host_and_mode(self):
        with patch.object(probe, "stripe", return_value=self.session()) as client:
            self.assertEqual(probe.create("essencial", "round-001")["id"], "cs_test_fixture1")
            self.assertEqual(client.call_args.kwargs["idempotency"], "rabbit-sandbox-v1-essencial-round-001")
        for extra in ({"livemode": True}, {"url": "https://checkout.stripe.com.example/c/pay/cs_test_fixture1"},
                      {"url": "https://checkout.stripe.com/c/pay/cs_live_other"}):
            with patch.object(probe, "stripe", return_value={**self.session(), **extra}), self.assertRaises(probe.ProbeError):
                probe.create("essencial", "round-001")

    def test_paid_test_session_does_not_grant_studio(self):
        for status, billing, expected in (("complete", "paid", True), ("open", "unpaid", False)):
            with patch.object(probe, "stripe", return_value=self.session(status=status, payment_status=billing)):
                checked = probe.inspect("essencial", "cs_test_fixture1")
                self.assertEqual(checked["test_payment_confirmed"], expected)
                self.assertFalse(checked["studio_activated"])

    def test_inspection_fails_on_wrong_session_or_price(self):
        for extra in ({"id": "cs_test_different"}, {"amount_total": 15000}, {"currency": "usd"}):
            with patch.object(probe, "stripe", return_value={**self.session(), **extra}), self.assertRaises(probe.ProbeError):
                probe.inspect("essencial", "cs_test_fixture1")
