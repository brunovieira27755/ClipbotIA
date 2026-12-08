import io
import os
import unittest
from urllib.error import HTTPError, URLError
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient
from app import asaas_contract_probe as qa, main


ENV={"RABBIT_ASAAS_SANDBOX":"1","ASAAS_SANDBOX_API_KEY":"$aact_hmlg_"+"fixture"*6}


class TrialContractTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(setattr,qa,"_next_run",qa._next_run)
        qa._next_run=0

    def test_no_merchant_io_for_non_owner_or_prod_key(self):
        c=TestClient(main.app)
        with patch.dict(os.environ,{**ENV,"ASAAS_SANDBOX_API_KEY":"$aact_prod_"+("fixture"*6)},clear=True),patch.object(qa,"_post") as io:
            with patch.object(main,"verified_user",return_value=({"id":"not-the-owner"},"fixture")):
                self.assertEqual(c.post("/api/admin/asaas-sandbox-contract").status_code,403)
            with patch.object(main,"verified_user",return_value=({"id":"fixture"},"fixture")),patch.object(main,"require_owner"):
                self.assertEqual(c.post("/api/admin/asaas-sandbox-contract").status_code,503)
            io.assert_not_called()

    def test_exact_checkout_and_cancel_only(self):
        reply={"id":"checkout_fixture","subscription":{"cycle":"MONTHLY","endDate":None}}
        with patch.dict(os.environ,ENV,clear=True),patch.object(qa,"_post",side_effect=[reply,{"id":"checkout_fixture","status":"CANCELED"}]) as api:
            self.assertEqual(qa.probe(),{"result":"accepted","recurring_without_end_date":True,"canceled":True})
            checkout,cancel=[a.args for a in api.call_args_list]
            self.assertEqual(checkout[0],"/v3/checkouts")
            self.assertEqual(checkout[1]["chargeTypes"],["RECURRENT"])
            self.assertNotIn("endDate",checkout[1]["subscription"])
            self.assertNotIn("customerData",checkout[1])
            self.assertNotIn("customer",checkout[1])
            self.assertEqual(cancel[:2],("/v3/checkouts/checkout_fixture/cancel",None))
            with self.assertRaises(HTTPException) as e:
                qa.probe()
            self.assertEqual(e.exception.status_code,429)
            self.assertEqual(api.call_count,2)

    def test_failure_redacts_provider_body_and_never_retries(self):
        for error,want in [(HTTPError(qa.ORIGIN,400,"invalid",{},io.BytesIO(b"subscription.endDate invalid hidden")), "end_date"),
                           (URLError("fixture timeout"),"uncertain")]:
            qa._next_run=0
            with patch.dict(os.environ,ENV,clear=True),patch.object(qa,"_post",side_effect=error) as api:
                self.assertEqual(qa.probe(),{"result":want})
                self.assertEqual(api.call_count,1)
