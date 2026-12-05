"""API authorization and fail-closed regression tests (no real tokens or network)."""
import os
import uuid
import unittest
from unittest.mock import patch
from fastapi import HTTPException
from pydantic import ValidationError
from app import assistant, projects, main
from tests.test_admin_owner import OWNER, owner_user

UID=OWNER
CID=uuid.UUID("22222222-2222-4222-8222-222222222222")

class SecurityTests(unittest.TestCase):
    def test_assistant_requires_auth_even_if_disabled(self):
        with self.assertRaises(HTTPException) as ctx:
            assistant.status(None)
        self.assertEqual(ctx.exception.status_code,401)

    def test_no_openai_calls_when_disabled(self):
        with patch.dict(os.environ,{"RABBIT_ASSISTANT_ENABLED":"0","OPENAI_API_KEY":"test-only"}):
            with self.assertRaises(HTTPException) as ctx:
                assistant._answer([{"role":"user","content":"Oi"}])
        self.assertEqual(ctx.exception.status_code,503)

    def test_conversation_belongs_to_authenticated_user(self):
        with patch.object(assistant,"_db",return_value=[]):
            with self.assertRaises(HTTPException) as ctx:
                assistant._owner(UID,CID)
        self.assertEqual(ctx.exception.status_code,404)

    def test_assistant_paid_entitlement(self):
        with patch.object(assistant,"_identity",return_value={"id":UID}),\
             patch.object(main,"me",return_value={"subscription_active":False}),\
             patch.dict(os.environ,{"RABBIT_ASSISTANT_TEST_USER_IDS":""}):
            with self.assertRaises(HTTPException) as ctx:
                assistant._entitled("Bearer fake")
        self.assertEqual(ctx.exception.status_code,403)

    def test_qa_allowlist_is_server_side(self):
        with patch.object(assistant,"_identity",return_value={"id":UID}),\
             patch.dict(os.environ,{"RABBIT_ASSISTANT_TEST_USER_IDS":UID}):
            self.assertEqual(assistant._entitled("Bearer fake")["id"],UID)

    def test_queue_rejects_short_duration(self):
        with self.assertRaises(ValidationError):
            projects.QueueJob(requested_clips=2,clip_duration_target=60)
        self.assertEqual(projects.QueueJob(requested_clips=1,clip_duration_target=80).clip_duration_target,80)

    def test_worker_flag_without_heartbeat_is_not_online(self):
        with patch.dict(os.environ,{"RABBIT_WORKER_ENABLED":"1"}),\
             patch.object(projects,"service",return_value=[]):
            self.assertFalse(projects.worker_available())
        with patch.dict(os.environ,{"RABBIT_WORKER_ENABLED":"0"}),\
             patch.object(projects,"service",side_effect=AssertionError("should not query DB")):
            self.assertFalse(projects.worker_available())

    def test_admin_billing_denies_unauthorized_user(self):
        payload=main.AdminRecurringApproval(
          claim_id=str(CID),provider_payment_id="paid_real_12345",
          amount_cents=10000,confirmed_email="qa@example.org")
        with patch.object(main,"verified_user",return_value=({"id":UID},None)),\
             patch.dict(os.environ,{"RABBIT_ADMIN_USER_IDS":"","RABBIT_MANUAL_BILLING_ENABLED":"1"}):
            with self.assertRaises(HTTPException) as ctx:
                main.admin_approve_recurring_payment(payload,"Bearer fake")
        self.assertEqual(ctx.exception.status_code,403)

    def test_billing_flag_denies_admin_before_external_calls(self):
        payload=main.AdminRecurringApproval(
          claim_id=str(CID),provider_payment_id="paid_real_12345",
          amount_cents=10000,confirmed_email="qa@example.org")
        with patch.object(main,"verified_user",return_value=(owner_user(),None)),\
             patch.dict(os.environ,{"RABBIT_ADMIN_OWNER_USER_ID":UID,"RABBIT_MANUAL_BILLING_ENABLED":"0"}):
            with self.assertRaises(HTTPException) as ctx:
                main.admin_approve_recurring_payment(payload,"Bearer fake")
        self.assertEqual(ctx.exception.status_code,503)

if __name__=="__main__":
    unittest.main()
