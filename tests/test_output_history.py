"""Scope and cursor contract at the real FastAPI routes with disposable data."""
import uuid
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import projects
from app.main import SUPABASE_URL, app


BUYER = str(uuid.UUID(int=100))
OTHER = str(uuid.UUID(int=101))
STAMP = "2026-12-12T11:22:58.123456+00:00"


class HistoryFixture:
    def __init__(self):
        self.rows = [
            {"id": str(uuid.UUID(int=i)), "project_id": str(uuid.UUID(int=1000+(i-1)//10)),
             "job_id": str(uuid.UUID(int=2000+(i-1)//10)), "duration_seconds": 80,
             "created_at": STAMP, "owner": BUYER}
            for i in range(1, 51)
        ]
        self.rows.append(dict(self.rows[0], id=str(uuid.UUID(int=51)), owner=OTHER))
        self.signed = []

    def customer(self, auth):
        if auth not in ("Bearer buyer-fixture", "Bearer other-fixture"):
            raise HTTPException(401, "Sessão inválida")
        return {"id": BUYER if auth == "Bearer buyer-fixture" else OTHER}, {}

    def service(self, path, params=None, payload=None, method="GET"):
        if path.startswith("/storage/v1/object/sign/"):
            assert method == "POST" and payload == {"expiresIn": 180}
            self.signed.append(path)
            return {"signedURL": "https://media.test/synthetic.mp4?token=stub"}
        assert method == "GET" and params and "user_id" in params
        rows = [r for r in self.rows if "eq."+r["owner"] == params["user_id"]]
        if path == "/rest/v1/projects":
            ids = params["id"].removeprefix("in.(").removesuffix(")").split(",")
            return [{"id": pid,"title": "Episódio "+str(uuid.UUID(pid).int-999)}
                    for pid in sorted(set(ids) & {r["project_id"] for r in rows})]
        assert path == "/rest/v1/video_outputs"
        if "id" in params:
            rows = [r for r in rows if "eq."+r["id"] == params["id"]]
            if params["select"] == "storage_path":
                return [{"storage_path": r["owner"]+"/"+r["id"]+".mp4"} for r in rows]
            if params["select"] == "editorial_report,editorial_feedback":
                return [{"editorial_report":{"title":"Corte de teste"}, "editorial_feedback":None} for _ in rows]
        if "or" in params:
            after = str(uuid.UUID(params["or"].split("id.lt.",1)[1][:-2]))
            assert params["or"] == f"(created_at.lt.{STAMP},and(created_at.eq.{STAMP},id.lt.{after}))"
            rows = [r for r in rows if (r["created_at"],r["id"]) < (STAMP,after)]
        if "order" in params:
            assert params["order"] == "created_at.desc,id.desc"
            rows.sort(key=lambda r:(r["created_at"],r["id"]), reverse=True)
        return [{key:r[key] for key in params["select"].split(",")} for r in rows[:int(params.get("limit",len(rows)))]]


class OutputHistoryTests(unittest.TestCase):
    def test_studio_allows_video_preview_from_configured_storage(self):
        with TestClient(app) as client:
            directives=client.get("/studio").headers["Content-Security-Policy"].split("; ")
        media=next(d for d in directives if d.startswith("media-src ")).split()
        self.assertEqual(media,["media-src","'self'","blob:",SUPABASE_URL])

    def test_older_run_discovery_and_private_download(self):
        fixture=HistoryFixture()
        buyer={"Authorization":"Bearer buyer-fixture"}
        other={"Authorization":"Bearer other-fixture"}
        with TestClient(app) as client, patch.object(projects,"customer",fixture.customer), patch.object(projects,"service",fixture.service):
            self.assertEqual(client.get("/api/outputs").status_code,401)
            first=client.get("/api/outputs",headers=buyer).json()
            self.assertEqual(len(first["outputs"]),40)
            self.assertNotIn("owner",first["outputs"][0])
            self.assertNotIn("storage_path",first["outputs"][0])
            oldest=str(uuid.UUID(int=1))
            self.assertNotIn(oldest,{r["id"] for r in first["outputs"]})
            cursor=first["next_after"]
            self.assertEqual(client.get("/api/outputs",params={"after":cursor},headers=other).status_code,404)
            self.assertEqual(client.get("/api/outputs",params={"after":"bad"},headers=buyer).status_code,422)
            fixture.rows.append(dict(fixture.rows[-2],id=str(uuid.UUID(int=99)),owner=BUYER))
            second=client.get("/api/outputs",params={"after":cursor},headers=buyer).json()
            self.assertEqual([r["id"] for r in second["outputs"]],[str(uuid.UUID(int=i)) for i in range(10,0,-1)])
            self.assertEqual(list(second["project_titles"].values()),["Episódio 1"])
            self.assertIsNone(second["next_after"])
            self.assertEqual(client.get("/api/outputs/"+oldest+"/download",headers=other).status_code,404)
            self.assertEqual(fixture.signed,[])
            self.assertEqual(client.get("/api/outputs/"+oldest+"/download",headers=buyer).json()["expires_in"],180)
            self.assertTrue(fixture.signed[0].endswith(BUYER+"/"+oldest+".mp4"))
