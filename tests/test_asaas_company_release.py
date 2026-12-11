import os
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import asaas_live as live, main, seller_identity as si


SAVED = {"legal_name": "Estúdio <Teste> Ltda", "cnpj": "12345678000195"}
CANDIDATE = {**SAVED, "address": "Endereço sintético autorizado"}
OWNER_PATH = "/api/admin/asaas-production-company-check"
ENV = {
    "RABBIT_PUBLIC_SELLER_KIND": "company",
    "RABBIT_PUBLIC_SELLER_COMPANY_SHA256": si.company_release_digest(CANDIDATE),
    "RABBIT_ASAAS_PUBLIC_CHECKOUT": "1",
    "RABBIT_ASAAS_LIVE_RECONCILE": "1",
    "ASAAS_PRODUCTION_API_KEY": "$aact_prod_" + "X" * 32,
    "ASAAS_PRODUCTION_WEBHOOK_TOKEN": "W" * 40,
    "RABBIT_PUBLIC_SELLER_ADDRESS": CANDIDATE["address"],
}


class CompanyReleaseTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)

    def test_draft_or_edited_record_does_not_publish_or_unlock(self):
        for rows, overrides in (([SAVED], {"RABBIT_PUBLIC_SELLER_COMPANY_SHA256": ""}),
                                ([{**SAVED, "legal_name": "Identidade alterada"}], {}),
                                ([SAVED], {"RABBIT_PUBLIC_SELLER_ADDRESS": "Endereço alterado"}),
                                ([SAVED], {"RABBIT_PUBLIC_SELLER_KIND": "invalid"}),
                                ([], {})):
            with patch.dict(os.environ, {**ENV, **overrides}, clear=True), patch.object(si, "db", return_value=rows), patch.object(si, "published_identity") as personal:
                self.assertFalse(main.config()["sales_enabled"])
                page = self.client.get("/ajuda").text
                self.assertNotIn("12.345.678/0001-95", page)
                self.assertNotIn("Dados do vendedor", page)
                personal.assert_not_called()

    def test_explicit_exact_company_release_displays_escaped_identity_no_cpf(self):
        with patch.dict(os.environ, ENV, clear=True), patch.object(si, "db", return_value=[SAVED]), patch.object(si, "published_identity") as personal:
            self.assertTrue(main.config()["sales_enabled"])
            response = self.client.get("/ajuda")
            self.assertIn("12.345.678/0001-95", response.text)
            self.assertIn("Estúdio &lt;Teste&gt; Ltda", response.text)
            self.assertNotIn("CPF:", response.text)
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            personal.assert_not_called()
            with patch.dict(os.environ, {"RABBIT_ASAAS_PUBLIC_CHECKOUT": "0"}):
                self.assertFalse(main.config()["sales_enabled"])

    def test_company_mismatch_blocks_before_order_write(self):
        for doc in (None, "529.982.247-25", "11.222.333/0001-81"):
            with patch.dict(os.environ, ENV, clear=True), patch.object(si, "db", return_value=[SAVED]), patch.object(live, "account_check", return_value={"ready": True}), patch.object(live, "asaas", return_value={"cpfCnpj": doc}) as provider, patch.object(live, "db") as orders:
                with self.assertRaises(HTTPException) as error:
                    live.start_checkout("owner", "essencial", pilot=False)
                self.assertEqual(error.exception.status_code, 503)
                orders.assert_not_called()
                provider.assert_called_once_with("myAccount/commercialInfo/")

    def test_matching_company_reaches_existing_checkout(self):
        def ledger(path, query=None, body=None, method=None):
            if path == "rpc/asaas_public_begin":
                return {"external_ref": body["p_external_ref"], "plan_code": "essencial", "user_id": "owner", "source": "public"}
            self.assertEqual(path, "asaas_live_orders")
            return [{"id": "fixture"}]
        with patch.dict(os.environ, ENV, clear=True), patch.object(si, "db", return_value=[SAVED]), patch.object(live, "account_check", return_value={"ready": True}), patch.object(live, "asaas", side_effect=[{"cpfCnpj": "12.345.678/0001-95"}, {"id": "checkout_fixture"}]) as provider, patch.object(live, "db", side_effect=ledger):
            result = live.start_checkout("owner", "essencial", pilot=False)
            self.assertFalse(result["sandbox"])
            self.assertEqual([x.args[0] for x in provider.call_args_list], ["myAccount/commercialInfo/", "checkouts"])

    def test_owner_diagnostics_only_states_and_match(self):
        self.assertEqual(self.client.get(OWNER_PATH).status_code, 401)
        with patch.object(main, "verified_user", return_value=({"id":"not-owner"}, "fixture")), patch.object(live, "company_account_check") as probe:
            self.assertEqual(self.client.get(OWNER_PATH).status_code, 403)
            probe.assert_not_called()
        for approved in (False, True):
            with patch.object(main, "verified_user", return_value=({"id":"owner"}, "fixture")), patch.object(main, "require_owner"), patch.object(si, "company_candidate", return_value=CANDIDATE), patch.object(live, "account_check", return_value={"ready": approved}), patch.object(live, "asaas", return_value={"cpfCnpj": SAVED["cnpj"], "private_value":"never echoed"}) as provider:
                result = self.client.get(OWNER_PATH)
                self.assertEqual(result.json(), {"account":{"ready":approved}, "company_saved":True, "company_matches":approved})
                self.assertEqual(result.headers["Cache-Control"], "no-store")
                self.assertEqual(provider.call_count, int(approved))

    def test_commercial_info_path_cannot_write(self):
        with patch.object(live, "build_opener") as client:
            with self.assertRaises(ValueError):
                live.asaas("myAccount/commercialInfo/", {"cpfCnpj": SAVED["cnpj"]})
            client.assert_not_called()
