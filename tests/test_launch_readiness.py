"""Release gate contracts without merchant keys, live media, or an external database."""
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import main, projects


class LaunchReadinessTests(unittest.TestCase):
    def setUp(self):
        self.web = TestClient(main.app)

    def test_liveness_is_independent_of_worker_readiness(self):
        with patch.object(projects, "worker_available", return_value=False) as worker:
            self.assertEqual(self.web.get("/api/health").status_code, 200)
            worker.assert_not_called()
            response = self.web.get("/api/health/editor")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"status": "unavailable", "worker_online": False})
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_readiness_uses_worker_check_and_no_private_fields(self):
        with patch.object(projects, "worker_available", return_value=True):
            response = self.web.get("/api/health/editor")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ready", "worker_online": True})

    def test_editor_access_requires_session_and_entitlement(self):
        self.assertEqual(self.web.get("/api/editor/access").status_code, 401)
        with patch.object(main, "me", return_value={"subscription_active": False}):
            self.assertEqual(self.web.get("/api/editor/access").status_code, 403)
        with patch.object(main, "me", return_value={"subscription_active": True, "editing_engine_online": True}):
            self.assertTrue(self.web.get("/api/editor/access").json()["editing_engine_online"])

    def test_landing_hides_file_check_and_verifies_prices(self):
        response = self.web.get("/")
        self.assertNotIn('id="file-check-button"', response.text)
        self.assertNotIn("Meu podcast de duas horas cabe?", response.text)
        self.assertIn('id="rd-catalog"', response.text)
        self.assertNotIn("200 MB por arquivo", response.text)
        self.assertIn('id="oneoff-launch-status" role="status"', response.text)
        self.assertIn("Consultando os pacotes disponíveis", response.text)
        self.assertNotIn("Pré-lançamento", response.text)
        self.assertIn("Checkout pela InfinitePay", response.text)
        self.assertNotIn("R$ 100", response.text)
        self.assertIn("Consulte na InfinitePay as formas de pagamento disponíveis", response.text)
