import unittest
from unittest.mock import patch,Mock
from fastapi.testclient import TestClient
from app.main import app
from app import railway_multipart as rm

UID="11111111-1111-4111-8111-111111111111"
PID="22222222-2222-4222-8222-222222222222"
BASE=f"/api/projects/{PID}/multipart"
SIZE=1_999_000_000
HASH="a"*64
ROW={"id":PID,"status":"draft","source_path":f"{UID}/{PID}/source-s3-v1.mp4","source_size_bytes":SIZE,"source_fingerprint":HASH,"source_upload_id":"server-only"}
HEADERS={"Authorization":"Bearer fixture"}


class RailwayMultipart(unittest.TestCase):
    def setUp(self):
        self.c=TestClient(app)
        self.addCleanup(self.c.close)
        for ctx in (patch.object(rm.projects,"editor_customer",return_value=({"id":UID},{})),
            patch.object(rm.projects,"pilot_upload",return_value=True),patch.object(rm.projects,"railway_upload_mode",return_value=True)):
            ctx.start()
            self.addCleanup(ctx.stop)

    def test_resume_scopes_by_owner_and_returns_only_numbers(self):
        with patch.object(rm.projects,"service",return_value=[ROW]) as db,patch.object(rm,"call",return_value={"Parts":[{"PartNumber":1,"Size":32_000_000,"ETag":"private"}]}):
            r=self.c.post(BASE,headers=HEADERS,json={"fingerprint":HASH})
            self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(r.json(),{"received":[1],"part_bytes":32_000_000})
            self.assertEqual(db.call_args.args[1]["user_id"],"eq."+UID)

    def test_wrong_owner_or_changed_source_is_rejected(self):
        with patch.object(rm.projects,"service",return_value=[]),patch.object(rm,"call") as storage:
            self.assertEqual(self.c.post(BASE,headers=HEADERS,json={"fingerprint":HASH}).status_code,404)
            storage.assert_not_called()
        with patch.object(rm.projects,"service",return_value=[ROW]),patch.object(rm,"call") as storage:
            self.assertEqual(self.c.post(BASE,headers=HEADERS,json={"fingerprint":"b"*64}).status_code,409)
            storage.assert_not_called()

    def test_last_part_size_and_length_signature(self):
        s3=Mock()
        s3.generate_presigned_url.return_value="https://example.storageapi.dev/fixture?X-Amz-SignedHeaders=host%3Bcontent-length"
        with patch.object(rm.projects,"service",return_value=[ROW]),patch.object(rm,"client",return_value=(s3,"fixture")):
            r=self.c.post(BASE+"/sign",headers=HEADERS,json={"part":63})
            self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(r.json()["bytes"],15_000_000)
            self.assertEqual(s3.generate_presigned_url.call_args.kwargs["Params"]["ContentLength"],15_000_000)
            self.assertEqual(self.c.post(BASE+"/sign",headers=HEADERS,json={"part":64}).status_code,422)
            s3.generate_presigned_url.return_value="https://example.storageapi.dev?X-Amz-SignedHeaders=host"
            self.assertEqual(self.c.post(BASE+"/sign",headers=HEADERS,json={"part":1}).status_code,502)

    def test_incomplete_and_corrupt_parts_never_assemble(self):
        with patch.object(rm.projects,"service",return_value=[ROW]),patch.object(rm,"verify_assembled",return_value=False),patch.object(rm,"call",return_value={"Parts":[{"PartNumber":1,"Size":32000000,"ETag":"a"}]}) as storage:
            r=self.c.post(BASE+"/finish",headers=HEADERS)
            self.assertEqual(r.status_code,409)
            storage.assert_called_once()
            storage.return_value={"Parts":[{"PartNumber":1,"Size":33_000_000,"ETag":"a"}]}
            self.assertEqual(self.c.post(BASE+"/finish",headers=HEADERS).status_code,422)

    def test_partial_upload_does_not_charge_or_change_project(self):
        parts=[{"PartNumber":n,"Size":rm.multipart_size(n,SIZE),"ETag":str(n)} for n in range(1,64)]
        with patch.object(rm.projects,"service",return_value=[ROW]) as db,patch.object(rm,"verify_assembled",side_effect=[False,True]),patch.object(rm,"call",side_effect=[{"Parts":parts},{}]) as storage:
            self.assertEqual(self.c.post(BASE+"/finish",headers=HEADERS).json(),{"assembled":True})
            self.assertEqual(db.call_count,2)
            self.assertEqual(storage.call_args.args[0],"complete_multipart_upload")
            self.assertEqual(len(storage.call_args.kwargs["MultipartUpload"]["Parts"]),63)


    def test_cancel_cannot_touch_another_owner_or_a_queued_or_processing_project(self):
        for rows,status in (([],404),([ROW|{"status":"processing"}],409),([ROW|{"status":"queued"}],409)):
            with patch.object(rm.projects,"service",return_value=rows) as db,patch.object(rm,"call") as s3:
                response=self.c.post(BASE+"/cancel",headers=HEADERS)
                self.assertEqual(response.status_code,status,response.text)
                db.assert_called_once()
                self.assertEqual(db.call_args.args[1]["user_id"],"eq."+UID)
                s3.assert_not_called()

    def test_cancel_claims_only_owner_draft_then_cleans_and_can_retry(self):
        stopped=ROW|{"status":"cancelled","source_upload_id":"actual-latest"}
        with patch.object(rm.projects,"service",side_effect=[[ROW],[stopped],[stopped]]) as db,patch.object(rm,"call") as s3:
            self.assertEqual(self.c.post(BASE+"/cancel",headers=HEADERS).json(),{"status":"cancelled"})
            claim=db.call_args_list[1]
            self.assertEqual(claim.args[1],{"id":"eq."+PID,"user_id":"eq."+UID,"status":"eq.draft"})
            self.assertEqual(claim.kwargs["payload"],{"status":"cancelled"})
            self.assertEqual(s3.call_args_list[0].kwargs["UploadId"],"actual-latest")
            self.assertEqual(s3.call_args_list[1].args,("delete_object",))
            self.assertEqual(self.c.post(BASE+"/cancel",headers=HEADERS).json(),{"status":"cancelled"})
            self.assertEqual(db.call_count,3)

    def test_finish_racing_cancel_cleans_late_object_and_reports_conflict(self):
        parts=[{"PartNumber":n,"Size":rm.multipart_size(n,SIZE),"ETag":str(n)} for n in range(1,64)]
        with patch.object(rm.projects,"service",side_effect=[[ROW],[ROW|{"status":"cancelled"}]]),patch.object(rm,"verify_assembled",return_value=False),patch.object(rm,"call",side_effect=[{"Parts":parts},{},{},{}]) as storage:
            self.assertEqual(self.c.post(BASE+"/finish",headers=HEADERS).status_code,409)
            self.assertEqual([c.args[0] for c in storage.call_args_list],
                             ["list_parts","complete_multipart_upload","abort_multipart_upload","delete_object"])


    def test_only_unqueued_uploaded_project_can_be_discarded(self):
        uploaded=ROW|{"status":"uploaded"}
        cancelled=ROW|{"status":"cancelled"}
        with patch.object(rm.projects,"service",side_effect=[[uploaded],[cancelled]]) as db,patch.object(rm,"call") as s3:
            self.assertEqual(self.c.post(BASE+"/cancel",headers=HEADERS).status_code,200)
            self.assertEqual(db.call_args.args[1]["status"],"eq.uploaded")
            self.assertEqual(s3.call_args.args,("delete_object",))
        with patch.object(rm.projects,"service",side_effect=[[uploaded],[],[ROW|{"status":"queued"}]]) as db,patch.object(rm,"call") as s3:
            self.assertEqual(self.c.post(BASE+"/cancel",headers=HEADERS).status_code,409)
            s3.assert_not_called()
