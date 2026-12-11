"""The web review request must select authorized candidates without altering other jobs."""
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import projects
from app.main import app


class ReviewTrimTests(unittest.TestCase):
    JOB = "15000000-0000-4000-9000-000000000001"
    OWNER = "15000000-0000-4000-9000-000000000002"
    URL = "/api/jobs/" + JOB + "/plan"

    def test_without_session_never_reaches_the_rpc(self):
        with TestClient(app) as client, patch.object(projects, "service") as store:
            response = client.post(self.URL, json={"choices": [0], "trims": [self.trim()]})
            self.assertIn(response.status_code, (401, 403))
            store.assert_not_called()

    @staticmethod
    def trim(index=0, start_ms=10250, end_ms=70475):
        return {"index": index, "start_ms": start_ms, "end_ms": end_ms}

    def test_valid_post_uses_verified_user_and_exact_milliseconds(self):
        with TestClient(app) as client, patch.object(projects, "customer", return_value=({"id": self.OWNER}, {})), patch.object(projects, "service", return_value=True) as store:
            trim = self.trim()
            self.assertEqual(client.post(self.URL, json={"choices": [1, 0], "trims": [trim]}).json(), {"saved": True})
            store.assert_called_once_with("/rest/v1/rpc/studio_decide_trimmed_plan", payload={
                "p_user": self.OWNER, "p_job": self.JOB, "p_choices": [1, 0], "p_trims": [trim]}, method="POST")

    def test_out_of_bounds_as_decided_by_locked_plan_is_conflict(self):
        with TestClient(app) as client, patch.object(projects, "customer", return_value=({"id": self.OWNER}, {})), patch.object(projects, "service", return_value=False):
            response = client.post(self.URL, json={"choices": [0], "trims": [self.trim(end_ms=90001)]})
            self.assertEqual(response.status_code, 409)

    def test_bad_payload_does_not_write(self):
        bad = [{}, {"trims": [self.trim()]}, {"choices": None, "trims": [self.trim()]},
               {"choices": [0], "trims": [self.trim(index=1)]},
               {"choices": [0], "trims": [self.trim(), self.trim()]},
               {"choices": [0, 0], "trims": [self.trim()]},
               {"choices": [0], "trims": [self.trim(start_ms=-1)]},
               {"choices": [0], "trims": [self.trim(end_ms=10250)]},
               {"choices": [0], "trims": [self.trim(end_ms=24000)]},
               {"choices": [0], "trims": [self.trim(end_ms=150000)]},
               {"choices": [0], "trims": [self.trim(start_ms=10.25)]},
               {"choices": [0], "user_id": "not-trusted", "trims": [self.trim()]}]
        with TestClient(app) as client, patch.object(projects, "customer", return_value=({"id": self.OWNER}, {})), patch.object(projects, "service") as store:
            for payload in bad:
                with self.subTest(payload=payload):
                    self.assertEqual(client.post(self.URL, json=payload).status_code, 422)
            store.assert_not_called()

    def test_regular_choice_and_explicit_cancel_keep_legacy_rpc(self):
        with TestClient(app) as client, patch.object(projects, "customer", return_value=({"id": self.OWNER}, {})), patch.object(projects, "service", return_value=True) as store:
            for choices in ([0], None):
                self.assertEqual(client.post(self.URL, json={"choices": choices}).status_code, 200)
                store.assert_called_with("/rest/v1/rpc/studio_decide_plan", payload={
                    "p_user": self.OWNER, "p_job": self.JOB, "p_choices": choices}, method="POST")
