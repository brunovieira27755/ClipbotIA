"""Offline acceptance for stage-only resumable uploads without paid or live resources."""
import os
from pathlib import Path
import shutil
import subprocess
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import projects
from app.main import app


UID = "11111111-1111-4111-8111-111111111111"
OTHER = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
PID = "22222222-2222-4222-8222-222222222222"
SOURCE = f"{UID}/{PID}/source.mp4"
PROJECT = "abcdefghijklmnopqrst"
SUPABASE = f"https://{PROJECT}.supabase.co"
DIRECT = f"https://{PROJECT}.storage.supabase.co"
AUTH = {"Authorization": "Bearer synthetic"}
FLAG = {"RABBIT_TUS_UPLOADS_ENABLED": "1", "RABBIT_TUS_UPLOADS_TEST_USER_IDS": UID}


class ResumableUploadTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def test_tus_offer_requires_active_user_valid_origin_flag_and_size(self):
        cases = [
            ({"RABBIT_TUS_UPLOADS_ENABLED": "0", "RABBIT_TUS_UPLOADS_TEST_USER_IDS": UID}, UID, SUPABASE, 6_000_001, False),
            ({"RABBIT_TUS_UPLOADS_ENABLED": "1", "RABBIT_TUS_UPLOADS_TEST_USER_IDS": ""}, UID, SUPABASE, 6_000_001, False),
            (FLAG, OTHER, SUPABASE, 6_000_001, False),
            (FLAG, UID, SUPABASE, 6_000_000, False),
            (FLAG, UID, SUPABASE, None, False),
            (FLAG, UID, "https://unrecognized.example", 6_000_001, False),
            (FLAG, UID, SUPABASE, 6_000_001, True),
            (FLAG, UID, SUPABASE, 50_000_000, True),
        ]
        for env, identity, origin, length, expected in cases:
            with self.subTest(env=env, identity=identity, origin=origin, length=length), patch.dict(os.environ, env), \
                 patch.object(projects, "SUPA", origin), patch.object(projects, "customer", return_value=({"id": identity}, {})), \
                 patch.object(projects, "service", return_value=[]):
                response = self.client.post("/api/projects", json={"title": "QA", "source_size_bytes": length}, headers=AUTH)
                self.assertEqual(response.status_code, 201, response.text)
                payload = response.json()
                self.assertEqual("resumable_upload" in payload, expected)
                self.assertEqual(payload["max_bytes"], 50_000_000)
                self.assertEqual(payload["source_path"], f"{identity}/{payload['id']}/source.mp4")
                if expected:
                    self.assertEqual(payload["resumable_upload"], {
                        "endpoint": DIRECT + "/storage/v1/upload/resumable", "chunk_bytes": 6 * 1024 * 1024,
                    })
                    self.assertIn("/storage/v1/object/videos-originais/", payload["storage_url"])

    def test_unsigned_or_unentitled_upload_cannot_create_project(self):
        with patch.dict(os.environ, FLAG), patch.object(projects, "service") as service:
            response = self.client.post("/api/projects", json={"title": "QA", "source_size_bytes": 7_000_000})
            self.assertEqual(response.status_code, 401)
            service.assert_not_called()
        with patch.dict(os.environ, FLAG), patch("app.main.verified_user", return_value=({"id": UID}, None)), \
             patch("app.main.me", return_value={"subscription_active": False}), patch.object(projects, "service") as service:
            response = self.client.post("/api/projects", headers=AUTH, json={"title": "QA", "source_size_bytes": 7_000_000})
            self.assertEqual(response.status_code, 403)
            service.assert_not_called()

    def test_studio_csp_adds_only_project_storage_origin_when_enabled(self):
        with patch.object(projects, "SUPA", SUPABASE), patch.dict(os.environ, FLAG):
            studio = self.client.get("/studio").headers["Content-Security-Policy"]
            landing = self.client.get("/").headers["Content-Security-Policy"]
        with patch.object(projects, "SUPA", SUPABASE), patch.dict(os.environ, {**FLAG, "RABBIT_TUS_UPLOADS_ENABLED": "0"}):
            disabled = self.client.get("/studio").headers["Content-Security-Policy"]
        self.assertIn(" " + DIRECT + ";", studio)
        self.assertNotIn(DIRECT, landing)
        self.assertEqual(studio.replace(" " + DIRECT, ""), disabled)

    def test_already_finalized_project_can_recheck_authoritative_storage(self):
        completed = {"id": PID, "status": "uploaded", "source_path": SOURCE}
        for declaration, expected in [(4096, 200), (2048, 422)]:
            with self.subTest(declaration=declaration), patch.object(projects, "customer", return_value=({"id": UID}, {})), \
                 patch.object(projects, "service", side_effect=[[completed], {"size": 4096}]) as service:
                response = self.client.post(
                    f"/api/projects/{PID}/upload-complete", headers=AUTH, json={"source_size_bytes": declaration}
                )
                self.assertEqual(response.status_code, expected, response.text)
                self.assertEqual(service.call_count, 2)
                self.assertEqual(service.call_args_list[0].args[1]["user_id"], "eq." + UID)

    @unittest.skipUnless(shutil.which("node"), "Node.js unavailable")
    def test_browser_resume_fixture(self):
        root = Path(__file__).resolve().parents[1]
        node = subprocess.run(["node", "--test", "tests/project_resumable_upload_browser.test.cjs"], cwd=root,
                              capture_output=True, text=True, check=False, timeout=15)
        self.assertEqual(node.returncode, 0, node.stdout + node.stderr)


if __name__ == "__main__":
    unittest.main()
