const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const ref = "abcdefghijklmnopqrst";
const projectId = "22222222-2222-4222-8222-222222222222";
const source = "11111111-1111-4111-8111-111111111111/" + projectId + "/source.mp4";
const base = "https://" + ref + ".supabase.co";
const endpoint = "https://" + ref + ".storage.supabase.co/storage/v1/upload/resumable";
const localLocation = endpoint + "/test_upload_resource";
const chunk = 6 * 1024 * 1024;
const limits = {min_bytes:1024,max_bytes:50000000};
const size = 2 * chunk + 129;
const old_js = fs.readFileSync("static/app.js","utf8");
const response = (json={}, status=200, headers={}) => ({ok:status>=200&&status<300,status,headers:new Headers(headers),json:async()=>json});
const makeFile = bytes => ({name:"historia.mp4",type:"video/mp4",size:bytes,slice(start,end){return{start,end,size:end-start}}});

async function fixture(mode,offeredEndpoint=endpoint) {
  let draftCount=0,finalizeCount=0,committed=0,failures=0,networkBack=false,storageCalls=[];
  const dom={};
  const makeEl=()=>({replaceChildren(){},reset(){}});
  for(const id of ["project-title","project-form","project-file","upload-btn","studio-status","studio-projects","studio-jobs","studio-outputs","upload-message"])dom[id]=makeEl();
  dom["project-title"].value="Vídeo para homologação";
  dom["project-file"].files=[makeFile(size)];
  const context=vm.createContext({
    URL,URLSearchParams,btoa,location:{search:"",replace(){}},
    setTimeout:callback=>callback(),
    document:{addEventListener(){},getElementById:id=>dom[id],querySelector:()=>null},
    sessionStorage:{getItem:()=>JSON.stringify({access_token:"test-bearer"})},
    fetch:async(url,opt={})=>{
      if(url==="/api/config")return response({supabase_url:base,supabase_publishable_key:"synthetic"});
      if(url==="/api/me")return response({subscription_active:true});
      if(url==="/api/projects"&&!opt.method)return response({projects:[],worker_online:true,upload_limits:limits});
      if(url==="/api/jobs")return response({jobs:[]});
      if(url==="/api/outputs")return response({outputs:[]});
      if(url==="/api/projects"&&opt.method==="POST"){
        draftCount++;
        assert.equal(JSON.parse(opt.body).source_size_bytes,size);
        return response({...limits,id:projectId,source_path:source,
          resumable_upload:{endpoint:offeredEndpoint,chunk_bytes:chunk}});
      }
      if(url==="/api/projects/"+projectId+"/upload-complete"){
        assert.equal(committed,size,"no project finalization before all source bytes are confirmed");
        assert.equal(JSON.parse(opt.body).source_size_bytes,size);
        finalizeCount++;
        return response({status:"uploaded"});
      }
      let start=opt.headers["Upload-Offset"];
      if(start!==undefined)start=Number(start);
      storageCalls.push([opt.method,url,start,opt.body?.size]);
      assert.match(url,/^https:\/\/abcdefghijklmnopqrst\.storage\.supabase\.co\//);
      assert.equal(opt.redirect,"error");
      assert.equal(opt.credentials,"omit");
      assert.equal(opt.headers.Authorization,"Bearer test-bearer");
      assert.equal(opt.headers["Tus-Resumable"],"1.0.0");
      assert.equal(opt.headers["x-upsert"],undefined);
      if(opt.method==="POST"){
        assert.equal(url,endpoint);
        assert.equal(opt.headers["Upload-Length"],String(size));
        assert.equal(opt.headers["Upload-Metadata"],
          "bucketName "+btoa("videos-originais")+",objectName "+btoa(source)+",contentType "+btoa("video/mp4"));
        assert.equal(opt.body,undefined);
        return response({},201,{Location:mode==="foreign"?"https://different.example/upload/test":localLocation});
      }
      assert.equal(url,localLocation);
      if(opt.method==="HEAD"){
        if(mode==="manual"&&!networkBack)throw new TypeError("network unavailable");
        return response({},200,{"Upload-Length":String(size),"Upload-Offset":String(mode==="wrong-offset"?size:committed)});
      }
      assert.equal(opt.method,"PATCH");
      assert.equal(opt.headers["Content-Type"],"application/offset+octet-stream");
      assert.equal(start,committed,"no duplicate byte retransmission after successful storage");
      assert.equal(opt.body.start,start);
      assert.equal(opt.body.size,Math.min(chunk,size-start));
      if(start===chunk&&!failures++){
        if(mode==="auto")committed+=opt.body.size;
        throw new TypeError("connection lost");
      }
      committed+=opt.body.size;
      return response({},204,{"Upload-Offset":String(committed)});
    }
  });
  await vm.runInContext(old_js+"\nRabbit.initStudio();",context);
  return {
    submit:()=>dom["project-form"].onsubmit({preventDefault(){}}),
    reconnect(){networkBack=true},
    status:()=>dom["upload-message"].textContent,
    state:()=>({draftCount,finalizeCount,committed,storageCalls})
  };
}

test("after a lost PATCH response, HEAD discovers accepted bytes and skips them",async()=>{
  const ui=await fixture("auto");
  await ui.submit();
  const r=ui.state();
  assert.equal(r.draftCount,1);
  assert.equal(r.finalizeCount,1);
  assert.equal(r.committed,size);
  assert.deepEqual(r.storageCalls.map(([m,,offset,length])=>[m,offset,length]),[
    ["POST",undefined,undefined],["PATCH",0,chunk],["PATCH",chunk,chunk],["HEAD",undefined,undefined],["PATCH",2*chunk,129]
  ]);
});

test("after a prolonged outage, retry in the same tab resumes the same authorized draft",async()=>{
  const ui=await fixture("manual");
  await ui.submit();
  assert.match(ui.status(),/envio pausado/i);
  assert.equal(ui.state().finalizeCount,0);
  assert.equal(ui.state().committed,chunk);
  ui.reconnect();
  await ui.submit();
  const r=ui.state();
  assert.equal(r.draftCount,1);
  assert.equal(r.finalizeCount,1);
  assert.deepEqual(r.storageCalls.filter(x=>x[0]==="PATCH").map(x=>x[2]),[0,chunk,chunk,2*chunk]);
});

test("untrusted endpoint or creation Location never receives the bearer or media",async()=>{
  const wrongEndpoint=await fixture("other","https://different.example/storage/v1/upload/resumable");
  await wrongEndpoint.submit();
  assert.match(wrongEndpoint.status(),/destino/i);
  assert.equal(wrongEndpoint.state().storageCalls.length,0);
  const wrongLocation=await fixture("foreign");
  await wrongLocation.submit();
  assert.match(wrongLocation.status(),/destino/i);
  assert.deepEqual(wrongLocation.state().storageCalls.map(x=>x[0]),["POST"]);
  assert.equal(wrongLocation.state().finalizeCount,0);
});

test("a remote cursor beyond bytes attempted cannot finalize a partial video",async()=>{
  const ui=await fixture("wrong-offset");
  await ui.submit();
  assert.match(ui.status(),/progresso/i);
  assert.equal(ui.state().finalizeCount,0);
});
