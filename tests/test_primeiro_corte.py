from unittest import TestCase
from fastapi.testclient import TestClient
from app.main import app

class FirstCutPreview(TestCase):
    def test_route_is_live_but_preview_file_is_not_mounted(self):
        client=TestClient(app)
        self.assertEqual(client.get("/primeiro-corte").status_code,200)
        self.assertEqual(client.get("/static/primeiro-corte.html").status_code,404)
        self.assertIn('href="/primeiro-corte"',client.get("/").text)

    def test_campaign_page_keeps_checkout_and_tracking_separate(self):
        client=TestClient(app)
        view=client.get("/primeiro-corte")
        self.assertEqual(view.status_code,200)
        self.assertEqual(view.headers.get("x-robots-tag"),"noindex")
        self.assertEqual(view.headers.get("cache-control"),"no-store")
        for term in ("auth=signup&amp;entry=primeiro-corte","Demonstração sintética","Ainda não sei o que gravar","exporte uma cópia em MP4"):
            self.assertIn(term,view.text)
        self.assertNotIn("clarity.ms",view.headers.get("content-security-policy",""))
