"""Three-gigabyte boundary tests. No hosted Storage or credentials."""
from pathlib import Path
import os
from unittest.mock import patch

from media_uploads import PART_BUCKET, storage_objects
from tests import test_project_upload_contract as contract
from tests.test_project_upload_contract import AUTH, FINISH, PID, SOURCE, START
from unittest import TestCase

class LargeOriginalTests(TestCase):
    def setUp(self):
        self.base=contract.ProjectUploadContractTests()
        self.base.setUp()
        self.addCleanup(self.base.doCleanups)
        self.client=self.base.client

    def test_3gb_draft_and_boundary(self):
        with patch.dict(os.environ,{"RABBIT_LARGE_SOURCE_UPLOADS":"1"}), patch("app.projects.service") as service:
            self.assertEqual(self.client.get(START+"/upload-limits").json()["max_bytes"],2_000_000_000)
            r=self.client.post(START,headers=AUTH,json={"title":"X","source_size_bytes":2_000_000_000})
            self.assertEqual(r.status_code,201,r.text)
            parts=r.json()["source_parts"]
            self.assertEqual(len(parts),63)
            self.assertEqual(sum(p["size"] for p in parts),2_000_000_000)
            self.assertEqual(parts[-1]["size"],16_000_000)
            self.assertTrue(parts[-1]["url"].endswith("/source.mp4/part-62"))
            self.assertEqual(service.call_args.kwargs["payload"]["source_size_bytes"],2_000_000_000)
            service.reset_mock()
            self.assertEqual(self.client.post(START,headers=AUTH,json={"title":"X","source_size_bytes":2_000_000_001}).status_code,413)
            self.assertEqual(self.client.post(START,headers=AUTH,json={"title":"X","source_size_bytes":4096,"lower_media_ext":"mp4","lower_size_bytes":200_000_001}).status_code,422)
            service.assert_not_called()

    def test_finalization_checks_all_parts_and_graceful_flag_rollback(self):
        draft={**self.base.draft,"source_size_bytes":2_000_000_000}
        objects=storage_objects("videos-originais",SOURCE,draft["source_size_bytes"])
        sizes={f"/storage/v1/object/info/{b}/{k}":n for b,k,n in objects}
        for missing, expected in [(None,200),(29,422)]:
            def reply(path,*args,**kw):
                if kw.get("method")=="PATCH": return [{"id":PID}]
                if path=="/rest/v1/projects": return [draft]
                return {"size":sizes[path]-(path.endswith(f"/part-{missing}"))}
            with patch.dict(os.environ,{"RABBIT_LARGE_SOURCE_UPLOADS":"0"}),patch("app.projects.service",side_effect=reply) as service:
                r=self.client.post(FINISH,headers=AUTH,json={"source_size_bytes":2_000_000_000})
                self.assertEqual(r.status_code,expected,r.text)
                self.assertEqual(any(c.kwargs.get("method")=="PATCH" for c in service.call_args_list),expected==200)
                checked={c.args[0] for c in service.call_args_list if c.args[0] in sizes}
                if expected==200:
                    self.assertEqual(checked,set(sizes))
                else:
                    self.assertIn(f"/storage/v1/object/info/{PART_BUCKET}/{SOURCE}/part-{missing}",checked)

    def test_worker_download_walks_all_63_parts_in_order_without_buffering_original(self):
        with patch.dict(os.environ,{"SUPABASE_URL":"https://example.invalid","SUPABASE_SERVICE_ROLE_KEY":"test-only"}):
            from worker import runner
        opened=[]
        written=0
        class Response:
            def __init__(self,left): self.left=left
            def __enter__(self): return self
            def __exit__(self,*unused): return False
            def read(self,block):
                n=min(self.left,block);self.left-=n
                return sample if n==len(sample) else memoryview(sample)[:n]
        class Sink:
            def __enter__(self): return self
            def __exit__(self,*unused): return False
            def write(self,data):
                nonlocal written
                self_len=len(data)
                assert 0<self_len<=1024*1024
                written+=self_len
        sample=b'\0'*(1024*1024)
        def fetch(req,timeout):
            i=int(req.full_url.rsplit("-",1)[-1]);opened.append(i)
            self.assertIn(f"/{PART_BUCKET}/{SOURCE}/",req.full_url)
            return Response(16_000_000 if i==62 else 32_000_000)
        with patch.object(runner,"urlopen",side_effect=fetch),patch.object(runner,"open",return_value=Sink(),create=True):
            runner.download_storage(SOURCE,Path("not-written"),declared_size=2_000_000_000)
        self.assertEqual(opened,list(range(63)))
        self.assertEqual(written,2_000_000_000)
