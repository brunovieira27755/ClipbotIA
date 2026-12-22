from unittest import TestCase
from app.asaas_detached_offer import detached_checkout_payload, settled_detached_payment


class DetachedOfferTests(TestCase):
    def setUp(self):
        self.order = dict(offer_code="creator", amount_cents=15000, granted_minutes=1630,
                          external_ref="rabbit-asaas-oneoff-"+"a"*32,
                          state="reserved", checkout_id="chk_this_test")
        self.paid = dict(id="pay_test000001", value="150.00", status="RECEIVED", billingType="PIX",
                         checkoutSession=self.order["checkout_id"], externalReference=self.order["external_ref"])

    def test_contract_has_no_installment_or_recurrence(self):
        p = detached_checkout_payload(self.order)
        self.assertEqual(p["chargeTypes"], ["DETACHED"])
        self.assertNotIn("installment", p)
        self.assertNotIn("subscription", p)
        self.assertEqual(p["items"][0]["value"], 150)
        self.assertIn("1.630 min · equivalente a 13 podcasts de 2h + 70 min", p["items"][0]["description"])
        self.assertIn("até 10 cortes por podcast (130 nos episódios completos)", p["items"][0]["description"])

    def test_essencial_fixed_price_and_allowance(self):
        p = detached_checkout_payload(dict(self.order,offer_code="essencial",amount_cents=10000,granted_minutes=820))
        self.assertEqual(p["items"][0]["value"],100)
        self.assertIn("820 min · equivalente a 6 podcasts de 2h + 100 min",p["items"][0]["description"])
        self.assertIn("até 10 cortes por podcast (60 nos episódios completos)",p["items"][0]["description"])

    def test_rejects_pro_and_mutated_quota(self):
        with self.assertRaises(ValueError):
            detached_checkout_payload(dict(self.order,offer_code="studio"))
        with self.assertRaises(ValueError):
            detached_checkout_payload(dict(self.order,granted_minutes=1631))

    def test_rejects_bad_payment_proofs(self):
        self.assertTrue(settled_detached_payment(self.order,self.paid))
        for k,v in dict(id="random_id",value="149.99",status="PENDING",checkoutSession="some-other",
                        billingType="BOLETO",externalReference="unrelated",
                        subscription="sub_1234",installment="ins_1234",paymentLink="lnk_1234",
                        deleted=True,refunds=[{"status":"DONE"}]).items():
            with self.subTest(k=k):
                self.assertFalse(settled_detached_payment(self.order,dict(self.paid,**{k:v})))
        self.assertFalse(settled_detached_payment(self.order,{"status":"RECEIVED"}))
        self.assertFalse(settled_detached_payment(dict(self.order,state="fulfilled"),self.paid))
