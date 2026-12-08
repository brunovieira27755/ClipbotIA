import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from app.main import app, BASE_DIR


class PublicHelpTests(unittest.TestCase):
    def test_help_without_authentication_has_clear_approved_contact(self):
        r=TestClient(app,base_url="https://testserver").get("/ajuda")
        self.assertEqual(r.status_code,200)
        self.assertIn("text/html",r.headers["Content-Type"])
        self.assertIn("frame-ancestors 'none'",r.headers["Content-Security-Policy"])
        self.assertIn("mailto:conta@rabbitdesign.com.br",r.text)
        self.assertIn("Cancelar a renovação",r.text)
        self.assertIn("Solicitar reembolso ou arrependimento",r.text)
        self.assertNotIn("<script",r.text)
        self.assertNotRegex(r.text,r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b")

    def test_help_discoverable_before_and_after_login(self):
        for page in ("index.html","dashboard.html"):
            self.assertIn('href="/ajuda"',(Path(BASE_DIR)/"static"/page).read_text(encoding="utf-8"))
