from unittest import TestCase
from unittest.mock import patch
from fastapi.testclient import TestClient
from app import main, seller_identity as si, infinitepay_confirmation as pay
from app.infinitepay_oneoff import PJ_TERMS, PJ_CABRAL_TERMS

ROW={"legal_name":"Empresa de teste Ltda","cnpj":"12345678000195","public_address":"Rua somente fictícia, 123","merchant_handle":"rabbit-pj-fixture"}
FORM={**ROW,"consent_to_publication":True}
MODE={"RABBIT_INFINITEPAY_ONEOFF_NEW_MERCHANT":"PJ","RABBIT_INFINITEPAY_PJ_HANDLE":"rabbit-pj-fixture","RABBIT_INFINITEPAY_TERMS_VERSION":PJ_TERMS}

class InfinitePayPJ(TestCase):
    def test_owner_only_and_consent(self):
        client=TestClient(main.app); path="/api/admin/seller-company-public"
        self.assertEqual(client.post(path,json=FORM).status_code,401)
        with patch.object(main,"verified_user",return_value=({"id":"ordinary"},"token")):
            self.assertEqual(client.post(path,json=FORM).status_code,403)
        with patch.object(main,"verified_user",return_value=({"id":"owner"},"token")),patch.object(main,"require_owner"),patch.dict(si.os.environ,{"RABBIT_INFINITEPAY_ONEOFF_NEW_MERCHANT":"PF"}),patch.object(si,"servicekey",return_value={}),patch.object(si,"jsonrequest") as write:
            self.assertEqual(client.post(path,json={**FORM,"consent_to_publication":False}).status_code,422)
            write.assert_not_called()
            response=client.post(path,json=FORM)
            self.assertEqual(response.json(),{"saved":True})
            self.assertNotIn(ROW["cnpj"],response.text)

    def test_pj_public_never_falls_back_to_cpf(self):
        client=TestClient(main.app)
        with patch.dict(si.os.environ,MODE),patch.object(si,"db",return_value=[ROW]),patch.object(si,"published_identity",side_effect=AssertionError("PF disclosure")):
            self.assertTrue(si.public_disclosure_ready())
            self.assertIn("12.345.678/0001-95",client.get("/ajuda").text)
        with patch.dict(si.os.environ,{**MODE,"RABBIT_INFINITEPAY_PJ_HANDLE":"wrong-company"}),patch.object(si,"db",return_value=[ROW]),patch.object(si,"published_identity",side_effect=AssertionError("PF disclosure")):
            self.assertFalse(si.public_disclosure_ready())
            self.assertNotIn("12.345.678/0001-95",client.get("/ajuda").text)

    def test_terms_use_same_merchant_and_new_bonus(self):
        def service(url,params=None,**_):
            if url.endswith("/infinitepay_studio_ready"):return True
            return [{"version":params["version"][3:],"credit_days":0}]
        with patch.dict(pay.os.environ,MODE),patch.object(si,"db",return_value=[ROW]),patch.object(pay,"worker_available",return_value=True),patch.object(pay,"service",side_effect=service),patch.object(pay,"new_merchant_credentials",return_value=(ROW["merchant_handle"],"fixture")),patch.object(pay,"offers_for_user",return_value=["essencial","creator"]):
            for sku,price,base,bonus in [("essencial",10000,410,533),("creator",15000,815,1060)]:
                for coupon,minutes,version in [(None,base,PJ_TERMS),("CABRAL30",bonus,PJ_CABRAL_TERMS)]:
                    o,*_=pay.current_offer({"id":"fixture"},sku,coupon)
                    self.assertEqual((o["amount_cents"],o["minutes"],o["version"]),(price,minutes,version))
