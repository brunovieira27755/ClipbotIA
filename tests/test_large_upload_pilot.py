from os import environ
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient
from app import projects
from app.main import app
from media_uploads import MAX_FILE_BYTES, PILOT_BUCKET, PILOT_MAX_BYTES, storage_objects

OWNER="11111111-1111-4111-8111-111111111111"
OTHER="11111111-1111-4111-8111-111111111112"
ID="22222222-2222-4222-8222-222222222222"
PATH=f"{OWNER}/{ID}/source-tus-v1.mp4"
HASH="a"*64
SIZE=1_999_000_000
AUTH={"Authorization":"Bearer local-fixture"}
ACCOUNT={"subscription_active":True}


class LargeUploadPilot(TestCase):
    def setUp(self):
        self.client=TestClient(app)
        self.addCleanup(self.client.close)
        self.draft={"id":ID,"status":"draft","source_path":PATH,"source_size_bytes":SIZE,"title":"Teste"}
        self.payload={"title":"Teste","source_size_bytes":SIZE,"source_fingerprint":HASH}
        for ctx in (
          patch.dict(environ,{"RABBIT_TUS_LARGE_UPLOAD":"1","RABBIT_TUS_PILOT_USERS":OWNER}),
          patch.object(projects,"SUPA","https://pilot.supabase.co"),
          patch.object(projects,"editor_customer",return_value=({"id":OWNER},ACCOUNT)),
        ):
            ctx.start()
            self.addCleanup(ctx.stop)

    def test_standard_public_limit_is_unchanged(self):
        response=self.client.get("/api/projects/upload-limits")
        self.assertEqual(response.json()["max_bytes"], MAX_FILE_BYTES)
        self.assertEqual(projects.project_upload_limits(OTHER)["max_bytes"],MAX_FILE_BYTES)
        self.assertEqual(projects.project_upload_limits(OWNER)["max_bytes"],PILOT_MAX_BYTES)

    def test_oversize_and_non_pilot_cannot_create_storage_draft(self):
        for who,size in ((OWNER,PILOT_MAX_BYTES+1),(OTHER,SIZE)):
            with patch.object(projects,"editor_customer",return_value=({"id":who},ACCOUNT)), patch.object(projects,"service") as service:
                r=self.client.post("/api/projects",headers=AUTH,json=self.payload|{"source_size_bytes":size})
                self.assertEqual(r.status_code,413)
                service.assert_not_called()

    def test_same_file_resumes_owner_draft_without_a_write(self):
        with patch.object(projects,"service",return_value=[self.draft]) as service:
            r=self.client.post("/api/projects",headers=AUTH,json=self.payload)
            self.assertEqual(r.status_code,201,r.text)
            self.assertEqual(r.json()["id"],ID)
            self.assertEqual(r.json()["resumable"]["endpoint"],"https://pilot.storage.supabase.co/storage/v1/upload/resumable")
            filters=service.call_args.args[1]
            self.assertEqual(filters["user_id"],"eq."+OWNER)
            self.assertEqual(filters["source_fingerprint"],"eq."+HASH)
            service.assert_called_once()
        with patch.object(projects,"service",return_value=[self.draft]):
            self.assertEqual(self.client.post("/api/projects",headers=AUTH,json=self.payload|{"title":"Outro"}).status_code,409)

    def test_partial_or_foreign_upload_never_finalizes(self):
        with patch.object(projects,"service",side_effect=[[self.draft],{"size":SIZE-1}]) as service:
            r=self.client.post(f"/api/projects/{ID}/upload-complete",headers=AUTH,json={"source_size_bytes":SIZE})
            self.assertEqual(r.status_code,422,r.text)
            self.assertEqual(service.call_count,2)
        with patch.object(projects,"editor_customer",return_value=({"id":OTHER},ACCOUNT)), patch.object(projects,"service",return_value=[]):
            self.assertEqual(self.client.post(f"/api/projects/{ID}/upload-complete",headers=AUTH).status_code,404)

    def test_finalization_only_marks_uploaded_and_uses_private_bucket(self):
        with patch.object(projects,"service",side_effect=[[self.draft],{"size":SIZE},[{"id":ID}]]) as service:
            r=self.client.post(f"/api/projects/{ID}/upload-complete",headers=AUTH,json={"source_size_bytes":SIZE})
            self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(service.call_args_list[2].kwargs["payload"],{"status":"uploaded"})
            self.assertIn(PILOT_BUCKET,service.call_args_list[1].args[0])
        self.assertEqual(storage_objects("videos-originais",PATH,SIZE),[(PILOT_BUCKET,PATH,SIZE)])
        with self.assertRaises(ValueError):
            storage_objects("videos-originais",PATH.replace("source-tus-v1","source"),SIZE)


    def test_railway_conflict_surfaces_only_owner_draft_and_does_not_hold_queued_jobs(self):
        row=self.draft|{"source_path":f"{OWNER}/{ID}/source-s3-v1.mp4"}
        with patch.object(projects,"railway_upload_mode",return_value=True),patch.object(projects,"pilot_origin",return_value="https://bucket.example"),patch.object(projects,"service",side_effect=[[],[row]]) as db:
            r=self.client.post("/api/projects",headers=AUTH,json=self.payload)
            self.assertEqual(r.status_code,409,r.text)
            self.assertEqual(r.json()["detail"]["project_id"],ID)
            filters=db.call_args.args[1]
            self.assertEqual(filters["user_id"],"eq."+OWNER)
            self.assertEqual(filters["status"],"in.(draft,uploaded)")
            self.assertEqual(db.call_count,2)


    def test_railway_conflict_after_upload_still_offers_discard_before_queueing(self):
        row=self.draft|{"status":"uploaded","source_path":f"{OWNER}/{ID}/source-s3-v1.mp4"}
        with patch.object(projects,"railway_upload_mode",return_value=True),patch.object(projects,"pilot_origin",return_value="https://bucket.example"),patch.object(projects,"service",side_effect=[[],[row]]):
            r=self.client.post("/api/projects",headers=AUTH,json=self.payload)
            self.assertEqual(r.status_code,409,r.text)
            self.assertEqual(r.json()["detail"]["code"],"large_draft_open")
            self.assertEqual(r.json()["detail"]["project_id"],ID)
