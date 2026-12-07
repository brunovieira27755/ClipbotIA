"""Exercise the preview upload contract without contacting Supabase."""
from pathlib import Path
import shutil
import subprocess
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import projects
from app.main import app


UID = "11111111-1111-4111-8111-111111111111"
PID = "22222222-2222-4222-8222-222222222222"
SOURCE = f"{UID}/{PID}/source.mp4"
AUTH = {"Authorization": "Bearer test-only"}
START = "/api/projects"
FINISH = f"{START}/{PID}/upload-complete"


class ProjectUploadContractTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        patcher = patch.object(
            projects, "customer", return_value=({"id": UID}, {"subscription_active": True})
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        self.draft = {"id": PID, "status": "draft", "source_path": SOURCE}

    def test_public_limits_require_no_account_or_storage_access(self):
        with patch.object(projects, "customer") as customer, patch.object(projects, "service") as storage:
            r = self.client.get(START + "/upload-limits")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"min_bytes": 1024, "max_bytes": 200_000_000})
        customer.assert_not_called()
        storage.assert_not_called()

    def test_declaration_is_validated_before_creating_draft(self):
        for invalid, status in [(0, 422), (-1, 422), ("2048", 422), (True, 422), (200_000_001, 413)]:
            with self.subTest(invalid=invalid), patch.object(projects, "service") as service:
                r = self.client.post(START, headers=AUTH, json={"title": "Demo", "source_size_bytes": invalid})
                self.assertEqual(r.status_code, status)
                service.assert_not_called()
        with patch.object(projects, "service", return_value=[]) as service:
            r = self.client.post(START, headers=AUTH, json={"title": "Demo", "source_size_bytes": 200_000_000})
            self.assertEqual(r.status_code, 201)
            self.assertEqual(r.json()["max_bytes"], 200_000_000)
            self.assertEqual(service.call_args.kwargs["payload"]["status"], "draft")

    def test_legacy_clients_may_complete_drafts_without_new_size_field(self):
        with patch.object(projects, "service", side_effect=[[self.draft], {"size": 4096}, [{"id": PID}]]) as service:
            r = self.client.post(FINISH, headers=AUTH)
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.json()["status"], "uploaded")
            self.assertTrue(service.call_args_list[1].args[0].endswith(SOURCE))
            self.assertEqual(
                service.call_args_list[2].args[1], {"id": "eq." + PID, "user_id": "eq." + UID, "status": "eq.draft"}
            )

    def test_large_upload_uses_private_parts_and_validates_each_part(self):
        size = 141_877_269
        with patch.object(projects, "service", return_value=[]):
            project = self.client.post(START, headers=AUTH, json={"title": "Teste", "source_size_bytes": size,
                "lower_media_ext": "mp4", "lower_size_bytes": size}).json()
        sizes = [32_000_000] * 4 + [13_877_269]
        for field, filename in [("source_parts", "source.mp4"), ("lower_parts", "bottom.mp4")]:
            self.assertEqual([p["size"] for p in project[field]], sizes)
            for idx, part in enumerate(project[field]):
                self.assertTrue(part["url"].endswith(f"/project-upload-parts/{UID}/{project['id']}/{filename}/part-{idx}"))
        draft = {**self.draft, "source_size_bytes": size}
        for last_size, expected in [(sizes[-1], 200), (1024, 422)]:
            replies = [[draft], *({"size": n} for n in sizes[:-1]), {"size": last_size}, [{"id": PID}]]
            with patch.object(projects, "service", side_effect=replies):
                self.assertEqual(self.client.post(FINISH, headers=AUTH, json={"source_size_bytes": size}).status_code, expected)

    def test_split_upload_requires_the_selected_project_asset(self):
        with patch.object(projects, "service", return_value=[]):
            response = self.client.post(START, headers=AUTH, json={"title": "Exemplo", "lower_media_ext": "png"})
            self.assertEqual(response.status_code, 201)
            project = response.json()
            self.assertTrue(project["lower_storage_url"].endswith(f"/project-lower-media/{UID}/{project['id']}/bottom.png"))
        draft = {**self.draft, "lower_media_ext": "png"}
        for size, status in [(320, 200), (1000, 422), (0, 422), (200_000_001, 422)]:
            with self.subTest(size=size), patch.object(projects, "service",
                    side_effect=[[draft], {"size": 4096}, {"size": size}, [{"id": PID}]]) as storage:
                response = self.client.post(FINISH, headers=AUTH, json={"source_size_bytes": 4096, "lower_size_bytes": 320})
                self.assertEqual(response.status_code, status)
                self.assertTrue(storage.call_args_list[2].args[0].endswith(f"/{UID}/{PID}/bottom.png"))
                self.assertEqual(storage.call_count, 4 if status == 200 else 3)

    def test_reject_missing_empty_too_large_or_mismatched_storage_size(self):
        cases = [
            ({}, 4096, 502),
            ({"metadata": {"size": 4096}}, 4096, 502),
            ({"size": True}, 4096, 502),
            ({"size": 0}, 4096, 422),
            ({"size": 200_000_001}, 4096, 413),
            ({"size": 2048}, 4096, 422),
        ]
        for metadata, declared, expected_status in cases:
            with self.subTest(metadata=metadata), patch.object(projects, "service", side_effect=[[self.draft], metadata]) as service:
                r = self.client.post(FINISH, headers=AUTH, json={"source_size_bytes": declared})
                self.assertEqual(r.status_code, expected_status, r.text)
                # No PATCH, credit reservation, or job has taken place.
                self.assertEqual(service.call_count, 2)

    def test_draft_is_not_finalized_if_its_state_changed(self):
        with patch.object(projects, "service", side_effect=[[self.draft], {"size": 4096}, []]):
            r = self.client.post(FINISH, headers=AUTH, json={"source_size_bytes": 4096})
        self.assertEqual(r.status_code, 409)

    @unittest.skipUnless(shutil.which("node"), "Node.js unavailable for browser behavior test")
    def test_browser_shows_cap_and_sends_matching_file_size(self):
        root = Path(__file__).resolve().parents[1]
        script = r"""
const assert=require("node:assert/strict");
const fs=require("node:fs"),vm=require("node:vm");
const el=(tag)=>({tag,dataset:{},children:[],append(...items){this.children.push(...items)},replaceChildren(){this.children=[]},reset(){}});
const nodes={};
for(const id of ["plan-grid","upload-note","project-form","project-file","project-title","studio-status","studio-projects","studio-jobs","studio-outputs","upload-btn","upload-message"])nodes[id]=el(id);
nodes["project-title"].value="Vídeo";
const label=el("label"), requests=[];
const cap=Number(process.argv[1]), large=cap===2000000000;
const labelPattern=large?/2 GB/:/200 MB/;
const limits={min_bytes:1024,max_bytes:cap};
const parts=large?Array.from({length:63},(_,i)=>({url:"https://example.invalid/part-"+i,size:i===62?16000000:32000000})):[];
let renewals=0, rejected=false;
const response=(data)=>({ok:true,status:200,json:async()=>data});
const context=vm.createContext({
  URLSearchParams, location:{search:""},
  document:{addEventListener(){},getElementById:id=>nodes[id],createElement:el,querySelector:()=>label},
  sessionStorage:{getItem:key=>key==="rabbit_session"?'{"access_token":"unit-test","refresh_token":"refresh-test"}':null,setItem(){}},
  fetch:async(url,opt={})=>{
    if(url==="/api/config")return response({supabase_url:"https://example.invalid",supabase_publishable_key:"unit-test"});
    if(url==="/api/plans")return response({});
    if(url==="/api/projects/upload-limits")return response(limits);
    if(url==="/api/me")return response({subscription_active:true});
    if(url==="/api/jobs")return response({jobs:[]});
    if(url==="/api/outputs")return response({outputs:[]});
    if(url==="/api/projects"&&!opt.method)return response({projects:[],upload_limits:limits,worker_online:true});
    if(url==="/api/projects"&&opt.method==="POST"){
      const data=JSON.parse(opt.body);requests.push(["draft",data.source_size_bytes]);
      return response({...limits,id:"test",storage_url:"https://example.invalid/upload",source_parts:parts});
    }
    if(url.includes("grant_type=refresh_token")){
      renewals++;return response({access_token:"new-token",refresh_token:"new-refresh"});
    }
    if(url.startsWith("https://example.invalid/part-")){
      const n=Number(url.split("-").at(-1));
      if(n===47&&!rejected){rejected=true;return {status:401,ok:false};}
      assert.equal(opt.headers.Authorization,n>=47?"Bearer new-token":"Bearer unit-test");
      requests.push([n,opt.body.offset,opt.body.size]);return response({});
    }
    if(url==="https://example.invalid/upload"){
      requests.push(["storage",opt.body.size]);return response({});
    }
    if(url==="/api/projects/test/upload-complete"){
      requests.push(["finalize",JSON.parse(opt.body).source_size_bytes]);return response({});
    }
    throw Error("Unexpected URL: "+url);
  }
});
(async()=>{
  const js=fs.readFileSync("static/app.js","utf8");
  await vm.runInContext(js+"\nRabbit.initLanding();",context);
  assert.match(nodes["upload-note"].textContent,labelPattern);
  await vm.runInContext("Rabbit.initStudio();",context);
  assert.match(label.textContent,labelPattern);
  const submit=()=>nodes["project-form"].onsubmit({preventDefault(){}});
  nodes["project-file"].files=[{name:"grande.mp4",type:"video/mp4",size:cap+1}];
  await submit();
  assert.equal(requests.length,0);
  assert.match(nodes["upload-message"].textContent,labelPattern);
  nodes["project-file"].files=[{name:"vazio.mp4",type:"video/mp4",size:0}];
  await submit();
  assert.equal(requests.length,0);
  assert.match(nodes["upload-message"].textContent,/vazio/);
  nodes["project-file"].files=[{name:"aceito.mp4",type:"video/mp4",size:cap,slice(offset,end,type){return {offset,size:end-offset,type}}}];
  await submit();
  assert.deepEqual(requests,[["draft",cap],...(large?parts.map((p,i)=>[i,i*32000000,p.size]):[["storage",cap]]),["finalize",cap]]);
  assert.equal(renewals,large?1:0);
})().catch(err=>{console.error(err);process.exitCode=1;});
"""
        for cap in (200_000_000,2_000_000_000):
            with self.subTest(cap=cap):
                result = subprocess.run(["node", "-e", script, str(cap)], cwd=root, capture_output=True, text=True, check=False, timeout=15)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
