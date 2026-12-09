import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from app import main,seller_identity as si

PATH="/api/admin/seller-company-draft"
DATA={"legal_name":"Empresa de teste LTDA","cnpj":"12.345.678/0001-95"}
class CompanySellerDraftTests(unittest.TestCase):
    def setUp(self):
        self.client=TestClient(main.app)

    def test_all_routes_require_owner(self):
        for method in ("GET","POST","DELETE"):
            kw={"json": DATA} if method=="POST" else {}
            self.assertEqual(self.client.request(method,PATH,**kw).status_code,401)
            with patch.object(main,"verified_user",return_value=({"id":"not-owner"},"token")):
                self.assertEqual(self.client.request(method,PATH,**kw).status_code,403)

    def test_no_echo_and_no_publication(self):
        with patch.object(main,"verified_user",return_value=({"id":"fixture"},"fixture")),patch.object(main,"require_owner"),patch.object(si,"servicekey",return_value={}),patch.object(si,"jsonrequest",return_value=None) as wr,patch.object(si,"db",return_value=[{"id":1}]) as rd:
            bad=self.client.post(PATH,json={**DATA,"cnpj":"12.345.678/0001-94"})
            self.assertEqual(bad.status_code,422)
            wr.assert_not_called()
            ok=self.client.post(PATH,json=DATA)
            self.assertEqual(ok.json(),{"saved":True})
            self.assertEqual(ok.headers["Cache-Control"],"no-store")
            self.assertEqual(wr.call_args.args[1]["cnpj"],"12345678000195")
            self.assertTrue(wr.call_args.args[0].endswith("/rabbit_seller_company_draft?on_conflict=id"))
            self.assertEqual(self.client.get(PATH).json(),{"saved":True})
            self.assertEqual(rd.call_args.args[1]["select"],"id")
            self.assertEqual(self.client.delete(PATH).json(),{"saved":False})
            with patch.object(si,"published_identity",return_value=None),patch.object(si,"seller_address",return_value="Endereço de teste"):
                self.assertNotIn(DATA["cnpj"],self.client.get("/ajuda").text)
                self.assertFalse(si.public_disclosure_ready())
