import unittest
from unittest.mock import patch

from fastapi import HTTPException
from app import asaas_qa_cycles as c

CID = "00000000-0000-0000-0000-000000000001"
SUB = "sub_000001"
PAY = "pay_000001"
PAYMENT = dict(id=PAY, subscription=SUB, checkoutSession=CID, value=100,
               billingType="CREDIT_CARD", status="CONFIRMED", dueDate="2027-01-04",
               customer="cus_test_fixture")
SUBSCRIPTION = dict(id=SUB, billingType="CREDIT_CARD", cycle="MONTHLY",
                    customer=PAYMENT["customer"], value=100)
ORDER = [dict(state="paid", amount_cents=10000)]


class AsaasCycleTests(unittest.TestCase):
    @patch.dict("os.environ", {"RABBIT_ASAAS_SANDBOX": "1", "ASAAS_SANDBOX_API_KEY": "$aact_hmlg_test-only"})
    def test_first_payment_links_only_by_provider_checkout(self):
        with patch.object(c,"jsonrequest",side_effect=[PAYMENT,SUBSCRIPTION]) as api, patch.object(c,"db",side_effect=[[],ORDER,{"recorded":True}]) as db:
            self.assertTrue(c.accept_payment_event({"payment":{"id":PAY,"value":1}})["recorded"])
            self.assertEqual(db.call_args.kwargs["body"]["p_state"],"paid")
            self.assertEqual(db.call_args.kwargs["body"]["p_checkout"],CID)
            self.assertTrue(db.call_args.kwargs["body"]["p_direct"])
            self.assertTrue(all(u.args[0].startswith("https://api-sandbox.asaas.com/") for u in api.call_args_list))

    @patch.dict("os.environ", {"RABBIT_ASAAS_SANDBOX": "1", "ASAAS_SANDBOX_API_KEY": "$aact_hmlg_test-only"})
    def test_renewal_requires_previously_linked_subscription(self):
        renewal = dict(PAYMENT, checkoutSession=None)
        with patch.object(c,"jsonrequest",return_value=renewal), patch.object(c,"db",side_effect=[[]]) as db:
            self.assertTrue(c.reconcile(PAY)["ignored"])
            self.assertEqual(db.call_count,1)
        with patch.object(c,"jsonrequest",return_value=renewal), patch.object(c,"db",side_effect=[[{"checkout_id":CID}],ORDER,{}]) as db:
            c.reconcile(PAY)
            self.assertFalse(db.call_args.kwargs["body"]["p_direct"])

    @patch.dict("os.environ", {"RABBIT_ASAAS_SANDBOX": "1", "ASAAS_SANDBOX_API_KEY": "$aact_hmlg_test-only"})
    def test_disagreement_rejected_and_partial_refund_not_paid(self):
        with patch.object(c,"jsonrequest",return_value=PAYMENT), patch.object(c,"db",return_value=[{"checkout_id":"different"}]) as db:
            with self.assertRaises(HTTPException): c.reconcile(PAY)
            self.assertEqual(db.call_count,1)
        with patch.object(c,"jsonrequest",return_value=dict(PAYMENT,refunds=[{}])), patch.object(c,"db",side_effect=[[{"checkout_id":CID}],ORDER,{}]) as db:
            c.reconcile(PAY)
            self.assertEqual(db.call_args.kwargs["body"]["p_state"],"disputed")
