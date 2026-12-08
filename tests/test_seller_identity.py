import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from app import main
from app import seller_identity as si

SYNTHETIC={"full_name":"Nome Exemplo de Teste","cpf":"529.982.247-25","consent_to_publication":True}


class SellerIdentityTests(unittest.TestCase):
    def setUp(self):
        self.client=TestClient(main.app)
        self.path="/api/admin/seller-identity"

    def test_no_storage_for_anonymous_or_non_owner(self):
        with patch.object(si,"publish_identity") as write:
            self.assertEqual(self.client.post(self.path,json=SYNTHETIC).status_code,401)
            with patch.object(main,"verified_user",return_value=({"id":"not-the-owner"},"fixture")):
                self.assertEqual(self.client.post(self.path,json=SYNTHETIC).status_code,403)
            write.assert_not_called()

    def test_owner_must_consent_and_result_does_not_echo_data(self):
        with patch.object(main,"verified_user",return_value=({"id":"fixture"},"fixture")),patch.object(main,"require_owner"),patch.object(si,"seller_address",return_value="Endereço de exemplo autorizado"),patch.object(si,"servicekey",return_value={}),patch.object(si,"jsonrequest",return_value={}) as storage:
            denied=self.client.post(self.path,json={**SYNTHETIC,"consent_to_publication":False})
            self.assertEqual(denied.status_code,422)
            self.assertNotIn(SYNTHETIC["cpf"],denied.text)
            storage.assert_not_called()
            malformed=self.client.post(self.path,json={**SYNTHETIC,"cpf":"529.982.247-26"})
            self.assertEqual(malformed.status_code,422)
            self.assertNotIn("529.982.247-26",malformed.text)
            ok=self.client.post(self.path,json=SYNTHETIC)
            self.assertEqual(ok.json(),{"published":True})
            self.assertEqual(ok.headers["cache-control"],"no-store")
            self.assertEqual(storage.call_args.args[1]["cpf"],"52998224725")
            deleted=self.client.delete(self.path)
            self.assertEqual(deleted.json(),{"published":False})
            self.assertEqual(storage.call_args.kwargs["method"],"DELETE")

    def test_public_page_renders_identity_only_alongside_address(self):
        with patch.object(si,"seller_address",return_value=None),patch.object(si,"published_identity") as read:
            response=self.client.get("/ajuda")
            self.assertNotIn("CPF:</strong>",response.text)
            read.assert_not_called()
        with patch.object(si,"seller_address",return_value="Rua de exemplo, 100"),patch.object(si,"db",return_value=[{"full_name":SYNTHETIC["full_name"],"cpf":"52998224725"}]):
            response=self.client.get("/ajuda")
            self.assertIn(SYNTHETIC["cpf"],response.text)
            self.assertIn(SYNTHETIC["full_name"],response.text)
            self.assertTrue(si.public_disclosure_ready())
        with patch.object(si,"seller_address",return_value="Rua de exemplo, 100"),patch.object(si,"db",return_value=[]):
            self.assertFalse(si.public_disclosure_ready())
