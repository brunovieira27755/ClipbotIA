import unittest
from urllib.parse import urlsplit

from fastapi.testclient import TestClient

from app.main import SUPABASE_URL, app


class StudioMediaPolicyTests(unittest.TestCase):
    def test_studio_video_sources_include_only_self_blob_and_configured_storage(self):
        client = TestClient(app)
        storage = urlsplit(SUPABASE_URL)
        studio = client.get("/studio")
        policy = studio.headers["Content-Security-Policy"]
        directives = {line.strip().split()[0]: line.strip().split()[1:]
                      for line in policy.split(";") if line.strip()}
        self.assertEqual(studio.status_code, 200)
        self.assertEqual(studio.headers["Cache-Control"], "no-store")
        self.assertEqual(directives["media-src"], ["'self'", "blob:", f"{storage.scheme}://{storage.netloc}"])
        self.assertEqual(directives["default-src"], ["'self'"])
        self.assertEqual(directives["frame-ancestors"], ["'none'"])
        self.assertNotIn("media-src", client.get("/").headers["Content-Security-Policy"])
