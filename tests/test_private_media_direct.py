import unittest
from unittest.mock import patch,Mock
from fastapi.testclient import TestClient
from app.main import app
from app import private_media_multipart as rm

UID="11111111-1111-4111-8111-111111111111"
PID="22222222-2222-4222-8222-222222222222"
BASE=f"/api/projects/{PID}/multipart"
SIZE=1_999_000_000
HASH="a"*64
ROW={"id":PID,"status":"draft","source_path":f"{UID}/{PID}/source-railway-multipart-v3.mp4","source_size_bytes":SIZE,"source_fingerprint":HASH,"source_upload_id":"server-only"}
HEADERS={"Authorization":"Bearer fixture"}


class RailwayMultipart(unittest.TestCase):
    def setUp(self):
        self.c=TestClient(app)
        self.addCleanup(self.c.close)
        for ctx in (patch.object(rm.projects,"editor_customer",return_value=({"id":UID},{})),
            patch.object(rm.private_media,"enabled",return_value=True),patch.object(rm.private_media,"origin",return_value="https://example.storageapi.dev")):
            ctx.start()
            self.addCleanup(ctx.stop)

    def test_resume_scopes_by_owner_and_returns_only_numbers(self):
        with patch.object(rm.projects,"service",return_value=[ROW]) as db,patch.object(rm,"call",return_value={"Parts":[{"PartNumber":1,"Size":32_000_000,"ETag":"private"}]}):
            r=self.c.post(BASE,headers=HEADERS,json={"fingerprint":HASH})
            self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(r.json(),{"received":[1],"part_bytes":32_000_000})
            self.assertEqual(db.call_args.args[1]["user_id"],"eq."+UID)

    def test_lost_claim_response_does_not_abort_winning_upload(self):
        from fastapi import HTTPException
        before=ROW|{"source_upload_id":None};after=ROW|{"source_upload_id":"our-upload"}
        with patch.object(rm.projects,"service",side_effect=[[before],HTTPException(502,"uncertain"),[after]]),patch.object(rm,"call",side_effect=[{"UploadId":"our-upload"},{"Parts":[]}]) as storage:
            self.assertEqual(self.c.post(BASE,headers=HEADERS,json={"fingerprint":HASH}).status_code,200)
            self.assertEqual([c.args[0] for c in storage.call_args_list],["create_multipart_upload","list_parts"])

    def test_wrong_owner_or_changed_source_is_rejected(self):
        with patch.object(rm.projects,"service",return_value=[]),patch.object(rm,"call") as storage:
            self.assertEqual(self.c.post(BASE,headers=HEADERS,json={"fingerprint":HASH}).status_code,404)
            storage.assert_not_called()
        with patch.object(rm.projects,"service",return_value=[ROW]),patch.object(rm,"call") as storage:
            self.assertEqual(self.c.post(BASE,headers=HEADERS,json={"fingerprint":"b"*64}).status_code,409)
            storage.assert_not_called()

    def test_last_part_size_and_length_signature(self):
        s3=Mock()
        s3.generate_presigned_url.return_value=f"https://example.storageapi.dev/{rm.key(ROW['source_path'])}?X-Amz-SignedHeaders=host%3Bcontent-length"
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
            self.assertEqual(storage.call_args.kwargs["IfNoneMatch"],"*")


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

class DirectProjectTests(unittest.TestCase):
    def setUp(self):
        self.c=TestClient(app);self.addCleanup(self.c.close)
        ctx=patch.object(rm.projects,'editor_customer',return_value=({'id':UID},{'subscription_active':True}));ctx.start();self.addCleanup(ctx.stop)
    def test_default_cap_still_200_mb(self):
        with patch.object(rm.private_media,'direct_upload_enabled',return_value=False),patch.object(rm.projects,'service') as db:
            r=self.c.post('/api/projects',headers=HEADERS,json={'title':'Test','source_size_bytes':2_000_000_000,'source_fingerprint':HASH})
            self.assertEqual(r.status_code,413);db.assert_not_called()
            self.assertEqual(self.c.get('/api/projects/upload-limits').json()['max_bytes'],200_000_000)
    def test_allowed_pilot_admission_and_resume(self):
        from unittest.mock import MagicMock
        project={'title':'Test','studio_settings':None,**ROW}
        with patch.object(rm.private_media,'direct_upload_enabled',return_value=True),patch.object(rm.private_media,'new_upload_enabled',return_value=True),patch.object(rm.private_media,'origin',return_value='https://example.storageapi.dev'),patch.object(rm.projects,'service',side_effect=[[],{}]) as db:
            r=self.c.post('/api/projects',headers=HEADERS,json={'title':'Test','source_size_bytes':2_000_000_000,'source_fingerprint':HASH})
            self.assertEqual(r.status_code,201,r.text);data=r.json();self.assertEqual(data['max_bytes'],2_000_000_000);self.assertEqual(data['resumable']['mode'],'railway-direct-v3');self.assertEqual(db.call_args.kwargs['payload']['source_size_bytes'],2_000_000_000)
        with patch.object(rm.private_media,'direct_upload_enabled',return_value=True),patch.object(rm.private_media,'new_upload_enabled',return_value=True),patch.object(rm.private_media,'origin',return_value='https://example.storageapi.dev'),patch.object(rm.projects,'service',return_value=[project]) as db:
            r=self.c.post('/api/projects',headers=HEADERS,json={'title':'Test','source_size_bytes':SIZE,'source_fingerprint':HASH});self.assertEqual(r.status_code,201,r.text);self.assertEqual(r.json()['id'],PID);db.assert_called_once()
            self.assertEqual(self.c.post('/api/projects',headers=HEADERS,json={'title':'Test','source_size_bytes':SIZE,'source_fingerprint':'b'*64}).status_code,409)
    def test_finalize_verifies_direct_object_size(self):
        row={**ROW,'lower_media_ext':None,'music_bytes':None};url=f'/api/projects/{PID}/upload-complete'
        with patch.object(rm.private_media,'enabled',return_value=True),patch.object(rm.private_media,'size',return_value=SIZE),patch.object(rm.projects,'service',side_effect=[[row],[row]]) as db:
            self.assertEqual(self.c.post(url,headers=HEADERS,json={'source_size_bytes':SIZE}).status_code,200);self.assertEqual(db.call_count,2)
        with patch.object(rm.private_media,'enabled',return_value=True),patch.object(rm.private_media,'size',return_value=SIZE-1),patch.object(rm.projects,'service',return_value=[row]) as db:
            self.assertEqual(self.c.post(url,headers=HEADERS,json={'source_size_bytes':SIZE}).status_code,422);db.assert_called_once()
    def test_worker_fingerprint_matches_composite_sha256(self):
        import hashlib,tempfile,os,importlib
        with patch.dict(os.environ,{'SUPABASE_URL':'https://example.invalid','SUPABASE_SERVICE_ROLE_KEY':'fixture'}):runner=importlib.import_module('worker.runner')
        with tempfile.TemporaryDirectory() as folder:
            from pathlib import Path
            file=Path(folder)/'fake';data=b'a'*(6*1024*1024)+b'b';file.write_bytes(data)
            expect=hashlib.sha256(hashlib.sha256(data[:-1]).digest()+hashlib.sha256(b'b').digest()).hexdigest()
            self.assertEqual(runner.direct_fingerprint(file),expect)
            file.write_bytes(data[:-1]+b'c');self.assertNotEqual(runner.direct_fingerprint(file),expect)
