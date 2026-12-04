"""Offline public-route contract for tenant-owned projects and output signing."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
import os
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient

from app import main, projects


APP_STORAGE = "https://fixture.invalid"
SYNTHETIC_SERVICE_KEY = "synthetic-service-only"
ALFA = "10000000-0000-4000-8000-000000000001"
BETA = "10000000-0000-4000-8000-000000000002"
ALFA_PROJECT = "20000000-0000-4000-8000-000000000001"
BETA_PROJECT = "20000000-0000-4000-8000-000000000002"
ALFA_OUTPUT = "30000000-0000-4000-8000-000000000001"
BETA_OUTPUT = "30000000-0000-4000-8000-000000000002"
ALFA_HEADER = {"Authorization": "Bearer synthetic-session-alfa"}
BETA_HEADER = {"Authorization": "Bearer synthetic-session-beta"}


class SyntheticSupabase:
    """Apply filters received from the app, never pre-isolate the service-role request."""

    def __init__(self):
        self.sessions = {
            ALFA_HEADER["Authorization"]: ALFA,
            BETA_HEADER["Authorization"]: BETA,
        }
        self.tables = {
            "projects": [
                self.project(ALFA, ALFA_PROJECT, "Projeto Alfa"),
                self.project(BETA, BETA_PROJECT, "Projeto Beta"),
            ],
            "video_outputs": [
                self.output(ALFA, ALFA_PROJECT, ALFA_OUTPUT),
                self.output(BETA, BETA_PROJECT, BETA_OUTPUT),
            ],
        }
        self.privileged_requests = []
        self.signed = []

    @staticmethod
    def project(user_id, project_id, title):
        return {
            "id": project_id,
            "user_id": user_id,
            "status": "draft",
            "title": title,
            "source_path": f"{user_id}/{project_id}/source.mp4",
        }

    @staticmethod
    def output(user_id, project_id, output_id):
        return {
            "id": output_id,
            "user_id": user_id,
            "project_id": project_id,
            "storage_path": f"{user_id}/{project_id}/{output_id}/cut.mp4",
        }

    @staticmethod
    def response(payload):
        return BytesIO(json.dumps(payload).encode("utf-8"))

    @staticmethod
    def no_network(*args, **kwargs):
        raise AssertionError("tenant fixture must not issue external network requests")

    def request(self, request, *, timeout):
        del timeout
        target = urlsplit(request.full_url)
        assert (target.scheme, target.netloc) == ("https", "fixture.invalid"), target.netloc
        query = parse_qs(target.query)
        auth = request.get_header("Authorization")
        data = json.loads(request.data) if request.data else None
        method = request.get_method()

        if target.path == "/auth/v1/user":
            assert method == "GET"
            if auth not in self.sessions:
                raise HTTPError(request.full_url, 401, "Synthetic session rejected", {}, None)
            return self.response({"id": self.sessions[auth]})

        if target.path == "/rest/v1/subscriptions":
            assert method == "GET"
            assert query["user_id"] == ["eq." + self.sessions[auth]]
            period_end = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
            return self.response([{"plan_code": "essencial", "status": "active",
                                   "period_end": period_end}])

        if target.path == "/rest/v1/credit_wallets":
            assert method == "GET"
            assert query["user_id"] == ["eq." + self.sessions[auth]]
            return self.response([{"available_minutes": 10}])

        assert auth == "Bearer " + SYNTHETIC_SERVICE_KEY
        self.privileged_requests.append((method, target.path, query))

        if target.path.startswith("/rest/v1/"):
            table = target.path.removeprefix("/rest/v1/")
            rows = self.tables[table]
            matches = [
                row for row in rows if all(
                    query.get(key, ["eq." + row[key]]) == ["eq." + row[key]]
                    for key in ("id", "user_id", "status") if key in row
                )
            ]
            if method == "PATCH" and table == "projects":
                assert data == {"status": "uploaded"}
                for row in matches:
                    row.update(data)
            else:
                assert method == "GET"
            selected = query.get("select", [""])[0].split(",")
            return self.response([{k: v for k, v in row.items() if k in selected} for row in matches])

        if target.path.startswith("/storage/v1/object/info/videos-originais/"):
            assert method == "GET"
            assert any(target.path.endswith(row["source_path"]) for row in self.tables["projects"])
            return self.response({"size": 4096})

        if target.path.startswith("/storage/v1/object/sign/videos-editados/"):
            assert method == "POST"
            assert data == {"expiresIn": 180}
            path = target.path.removeprefix("/storage/v1/object/sign/videos-editados/")
            assert any(row["storage_path"] == path for row in self.tables["video_outputs"])
            self.signed.append((path, data["expiresIn"]))
            return self.response({"signedURL": f"/object/sign/videos-editados/{path}?token=synthetic"})

        raise AssertionError(f"unexpected synthetic Supabase call: {method} {target.path}")


class PreviewTenancyContract(unittest.TestCase):

    def setUp(self):
        self.storage = SyntheticSupabase()
        for replacement in (
            patch.dict(os.environ, {
                "RABBIT_WORKER_ENABLED": "0",
                "SUPABASE_SERVICE_ROLE_KEY": SYNTHETIC_SERVICE_KEY,
            }),
            patch("urllib.request.urlopen", self.storage.no_network),
            patch.object(main, "SUPABASE_URL", APP_STORAGE),
            patch.object(main, "SUPABASE_KEY", "synthetic-publishable"),
            patch.object(main, "urlopen", self.storage.request),
            patch.object(projects, "SUPA", APP_STORAGE),
            patch.object(projects, "urlopen", self.storage.request),
        ):
            replacement.start()
            self.addCleanup(replacement.stop)
        self.client = self.enterContext(TestClient(main.app))

    def test_each_tenant_sees_its_own_projects_and_outputs(self):
        for header, project_id, output_id in (
            (ALFA_HEADER, ALFA_PROJECT, ALFA_OUTPUT),
            (BETA_HEADER, BETA_PROJECT, BETA_OUTPUT),
        ):
            with self.subTest(project=project_id):
                project_list = self.client.get("/api/projects", headers=header)
                output_list = self.client.get("/api/outputs", headers=header)
                self.assertEqual(project_list.status_code, 200)
                self.assertEqual(output_list.status_code, 200)
                self.assertEqual([p["id"] for p in project_list.json()["projects"]], [project_id])
                self.assertEqual([o["id"] for o in output_list.json()["outputs"]], [output_id])
        self.assertEqual(self.storage.signed, [])

    def test_cross_tenant_upload_completion_cannot_advance_project(self):
        for header, project_id in (
            (ALFA_HEADER, BETA_PROJECT), (BETA_HEADER, ALFA_PROJECT),
        ):
            with self.subTest(project=project_id):
                before = deepcopy(self.storage.tables["projects"])
                path = f"/api/projects/{project_id}/upload-complete"
                response = self.client.post(path, headers=header)
                self.assertEqual(response.status_code, 404)
                self.assertEqual(self.storage.tables["projects"], before)
        self.assertEqual([req[:2] for req in self.storage.privileged_requests],
                         [("GET", "/rest/v1/projects")] * 2)

        owned = self.client.post(f"/api/projects/{ALFA_PROJECT}/upload-complete",
                                 headers=ALFA_HEADER)
        self.assertEqual(owned.status_code, 200)
        self.assertEqual(owned.json()["status"], "uploaded")
        self.assertEqual([r["status"] for r in self.storage.tables["projects"]],
                         ["uploaded", "draft"])

    def test_cross_tenant_download_returns_404_without_calling_signer(self):
        for header, allowed_user, allowed_project, allowed_output, other_output in (
            (ALFA_HEADER, ALFA, ALFA_PROJECT, ALFA_OUTPUT, BETA_OUTPUT),
            (BETA_HEADER, BETA, BETA_PROJECT, BETA_OUTPUT, ALFA_OUTPUT),
        ):
            with self.subTest(owner=allowed_user):
                prev = list(self.storage.signed)
                denied = self.client.get(f"/api/outputs/{other_output}/download", headers=header)
                self.assertEqual(denied.status_code, 404)
                self.assertNotIn("url", denied.json())
                self.assertEqual(self.storage.signed, prev)

                owned = self.client.get(f"/api/outputs/{allowed_output}/download", headers=header)
                path = f"{allowed_user}/{allowed_project}/{allowed_output}/cut.mp4"
                self.assertEqual(owned.status_code, 200)
                self.assertEqual(owned.json(), {
                    "url": f"{APP_STORAGE}/storage/v1/object/sign/videos-editados/{path}?token=synthetic",
                    "expires_in": 180,
                })
                self.assertEqual(self.storage.signed, prev + [(path, 180)])

    def test_missing_or_rejected_session_never_reaches_privileged_storage(self):
        for header in ({}, {"Authorization": "Bearer unknown-synthetic-session"}):
            response = self.client.get(f"/api/outputs/{ALFA_OUTPUT}/download", headers=header)
            self.assertEqual(response.status_code, 401)
            self.assertNotIn("url", response.json())
        self.assertEqual(self.storage.privileged_requests, [])
        self.assertEqual(self.storage.signed, [])

