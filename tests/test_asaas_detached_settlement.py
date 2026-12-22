from unittest import TestCase
from unittest.mock import Mock
from app.asaas_detached_settlement import reconcile_detached


class DetachedSettlementTests(TestCase):
    def setUp(self):
        self.order = dict(id="order-1", external_ref="rabbit-asaas-oneoff-"+"e"*32,
                          checkout_id="chk_real", offer_code="essencial", state="reserved",
                          amount_cents=10000, granted_minutes=820)
        self.payment = dict(id="pay_real001", externalReference=self.order["external_ref"],
                            checkoutSession="chk_real", status="RECEIVED", billingType="PIX", value=100)
        self.reader = Mock(return_value=self.payment)
        self.db = Mock(side_effect=[[self.order],{"granted":True}])

    def run_event(self):
        return reconcile_detached("pay_real001",read_payment=self.reader,database=self.db,duration_days=30)

    def test_only_canonical_payment_grants_correct_order(self):
        self.assertEqual(self.run_event(),{"granted":True})
        self.reader.assert_called_once_with("payments/pay_real001")
        self.assertEqual(self.db.call_args.args,("rpc/asaas_detached_promo_settle",))
        self.assertEqual(self.db.call_args.kwargs["body"]["p_order"],"order-1")
        self.assertEqual(self.db.call_args.kwargs["body"]["p_amount"],10000)

    def test_wrong_reference_never_calls_fulfillment(self):
        self.payment["externalReference"]="other"
        self.assertEqual(self.run_event(),{"ignored":True})
        self.assertEqual(self.db.call_count,1)

    def test_refund_calls_only_targeted_hold(self):
        self.payment["status"]="REFUNDED"
        self.run_event()
        self.assertEqual(self.db.call_args.args,("rpc/asaas_detached_promo_hold",))
        self.assertEqual(self.db.call_args.kwargs["body"],dict(p_checkout="chk_real",p_payment="pay_real001"))
