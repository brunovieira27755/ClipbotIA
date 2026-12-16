from unittest import TestCase
from unittest.mock import patch
from fastapi.testclient import TestClient
from app.main import app

class LandingAnalyticsTest(TestCase):
    def setUp(self):
        self.client=TestClient(app)
        self.enterContext(patch.dict("os.environ",{"RABBIT_CLARITY_LANDING":"1"}))

    def test_public_html_has_only_first_party_loader_and_narrow_csp(self):
        for path in ("/","/?utm_source=instagram&utm_medium=paid_social&utm_campaign=rabbit_teste&utm_content=a02a"):
            res=self.client.get(path)
            self.assertIn('data-project="zu4dmz4jg4"',res.text)
            self.assertIn("/static/landing-analytics.js", res.text)
            self.assertNotIn("www.clarity.ms/tag/",res.text)
            csp=res.headers["Content-Security-Policy"]
            self.assertIn("script-src 'self' https://www.clarity.ms https://scripts.clarity.ms;",csp)
            self.assertIn("https://*.clarity.ms",csp)
            self.assertNotIn("bing.com",csp)

    def test_sensitive_routes_unknown_queries_and_markdown_never_allow_clarity(self):
        urls=["/?auth=signup&entry=teste", "/?auth=login&entry=oneoff", "/?email=qa@example.invalid",
              "/?utm_source=instagram&utm_medium=paid_social&utm_campaign=rabbit_teste&utm_content=a02a&fbclid=fake",
              "/?utm_source=instagram&utm_medium=paid_social&utm_campaign=rabbit_teste&utm_content=a02a&a02a=a02b",
              "/?utm_source=instagram&utm_medium=paid_social&utm_campaign=rabbit_teste&utm_content=test@example.invalid",
              "/dashboard", "/studio", "/admin", "/auth/callback", "/auth/reset", "/static/index.html"]
        for path in urls:
            response=self.client.get(path)
            self.assertNotIn("clarity.ms",response.headers["Content-Security-Policy"],path)
            self.assertNotIn("/static/landing-analytics.js",response.text,path)
        md=self.client.get("/",headers={"Accept":"text/markdown"})
        self.assertNotIn("clarity.ms",md.headers["Content-Security-Policy"])
        self.assertNotIn("zu4dmz4jg4",md.text)

    def test_kill_switch_is_fail_closed(self):
        with patch.dict("os.environ",{"RABBIT_CLARITY_LANDING":"0"}):
            res=self.client.get("/")
        self.assertNotIn("clarity.ms",res.headers["Content-Security-Policy"])
        self.assertNotIn("/static/landing-analytics.js",res.text)
