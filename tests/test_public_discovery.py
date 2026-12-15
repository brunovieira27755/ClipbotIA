import json
import re
import unittest
from xml.etree import ElementTree as ET

from fastapi.testclient import TestClient

from app.main import app
from app.public_discovery import PUBLIC, PAGES, TOOL, VERSION


class PublicDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_home_canonical_graph_and_visible_navigation(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn('text/html', response.headers['content-type'])
        self.assertEqual(response.headers['vary'], 'Accept')
        self.assertIn('</home.md>; rel="alternate"; type="text/markdown"', response.headers['link'])
        self.assertIn(f'<link rel="canonical" href="{PUBLIC}/">', response.text)
        graph = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', response.text, re.S)[1])
        nodes = {n["@type"]: n for n in graph["@graph"]}
        self.assertTrue({"Organization", "WebSite", "WebPage", "WebApplication"} <= nodes.keys())
        self.assertEqual(nodes["Organization"]["email"], "conta@rabbitdesign.com.br")
        self.assertIn('597-rabbit-design', nodes["Organization"]["sameAs"][0])
        self.assertIn('script-src \'self\'', response.headers['content-security-policy'])
        for path in PAGES[1:]:
            self.assertIn(f'href="{path}"', response.text)
            page = self.client.get(path)
            self.assertEqual(page.status_code, 200)
            self.assertIn(f'<link rel="canonical" href="{PUBLIC}{path}">', page.text)

    def test_content_negotiation_and_head(self):
        for accept, expected in [
            ("text/markdown", "text/markdown"),
            ("text/markdown, */*;q=0.8", "text/markdown"),
            ("text/markdown;q=.5, text/html;q=.9", "text/html"),
            ("text/markdown;q=0, */*", "text/html"),
            ("*/*", "text/html"),
            ("text/html,text/markdown", "text/html"),
        ]:
            with self.subTest(accept=accept):
                r = self.client.get("/", headers={"Accept": accept})
                self.assertTrue(r.headers["content-type"].startswith(expected))
        text = self.client.get("/home.md").text
        r = self.client.get("/", headers={"Accept": "text/markdown"})
        self.assertEqual(r.text, text)
        self.assertNotIn("<html", text)
        self.assertIn("R$ 100 por 410 minutos", text)
        self.assertIn("R$ 150 por 815 minutos", text)
        self.assertIn("200 MB", text)
        head = self.client.head("/", headers={"Accept": "text/markdown"})
        self.assertEqual(head.status_code, 200)
        self.assertTrue(head.headers["content-type"].startswith("text/markdown"))
        self.assertEqual(head.content, b"")

    def test_crawl_discovery_excludes_private_pages(self):
        robots = self.client.get("/robots.txt")
        self.assertTrue(robots.headers["content-type"].startswith("text/plain"))
        self.assertIn("search=yes, ai-input=yes, ai-train=no", robots.text)
        self.assertIn(f"Sitemap: {PUBLIC}/sitemap.xml", robots.text)
        sitemap = self.client.get('/sitemap.xml')
        self.assertEqual(sitemap.headers["content-type"], "application/xml")
        locs = {n.text for n in ET.fromstring(sitemap.content).findall(".//{*}loc")}
        self.assertEqual(locs, {PUBLIC + path for path in PAGES})
        for path in ("/api/", "/admin", "/dashboard", "/studio", "/parceiros"):
            self.assertIn("Disallow: " + path, robots.text)
        self.assertIn(PUBLIC + "/home.md", self.client.get("/llms.txt").text)
        self.assertEqual(self.client.get("/api/me").status_code, 401)

    def rpc(self, method, params=None, headers=None):
        return self.client.post("/mcp", json={"jsonrpc": "2.0", "id": 1,
                                "method": method, "params": params or {}}, headers=headers)

    def test_server_card_and_read_only_mcp(self):
        card = self.client.get("/.well-known/mcp/server-card.json")
        self.assertEqual(card.status_code, 200)
        self.assertEqual(card.headers["access-control-allow-origin"], "*")
        self.assertEqual(card.json()["transport"], {"type": "streamable-http", "endpoint": PUBLIC + "/mcp"})
        self.assertEqual(card.json()["capabilities"], {"tools": {"listChanged": False}})
        self.assertEqual(self.rpc("initialize", {"protocolVersion": VERSION}).json()["result"]["protocolVersion"], VERSION)
        self.assertEqual(self.rpc("tools/list").json()["result"]["tools"], [TOOL])
        result = self.rpc("tools/call", {"name": TOOL["name"]}).json()["result"]
        self.assertEqual(json.loads(result["content"][0]["text"]), self.client.get("/agent-info.json").json())
        self.assertEqual(self.rpc("tools/call", {"name": "start_checkout"}).json()["error"]["code"], -32602)
        self.assertEqual(self.rpc("tools/call", {"name": TOOL["name"], "arguments": {"email": "x"}}).json()["error"]["code"], -32602)
        self.assertEqual(self.rpc("tools/list", headers={"Origin": "https://untrusted.example"}).status_code, 403)
        self.assertEqual(self.rpc("tools/list", headers={"Origin": "null"}).status_code, 403)
        self.assertEqual(self.client.get("/mcp").status_code, 405)
        n = self.client.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"})
        self.assertEqual(n.status_code, 202)
        self.assertEqual(n.content, b"")
        self.assertEqual(self.client.post("/mcp", content=b"["*9000, headers={"Content-Type": "application/json"}).status_code, 413)
        self.assertEqual(self.client.post("/mcp", content=b"x", headers={"Content-Type": "application/json"}).status_code, 400)
