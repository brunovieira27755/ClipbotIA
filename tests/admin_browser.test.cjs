const test=require("node:test");
const assert=require("node:assert/strict");
const {readFileSync}=require("node:fs");
const {runInNewContext}=require("node:vm");

const html=readFileSync("static/admin.html","utf8");
const app=readFileSync("static/app.js","utf8");
const sample={worker_online:true,sales_enabled:false,jobs_window_hours:24,jobs:{queued:2,processing:1,completed:12,failed:0,partial:0,cancelled:1}};

async function render(session,status=200,result=sample){
  const elements=Object.fromEntries(Array.from(html.matchAll(/id="([^"]+)"/g),m=>[m[1],{hidden:true,textContent:"",disabled:false}]));
  const calls=[], events={};
  const response=(code,data)=>({ok:code===200,status:code,json:async()=>data});
  await runInNewContext(app+"\nRabbit.initAdmin();",{
    document:{addEventListener(){},getElementById:id=>elements[id]},
    window:{addEventListener:(name,fn)=>{events[name]=fn;}},
    sessionStorage:{getItem:()=>JSON.stringify(session)},
    fetch:async(path,opts)=>{
      calls.push({path,opts});
      return path==="/api/config"
        ?response(200,{supabase_url:"https://example.invalid",supabase_publishable_key:"test"})
        :response(status,result);
    }
  });
  return {elements,calls,events};
}

test("admin shell contains no payment approval and hides data in initial markup",()=>{
  assert.match(html,/id="admin-overview" hidden/);
  assert.doesNotMatch(html,/admin-approval-form|approve-recurring-payment/);
});
test("anonymous admin shell never requests privileged data",async()=>{
  const {calls,elements}=await render(null);
  assert.equal(calls.length,0);
  assert.equal(elements["admin-overview"].hidden,true);
  assert.equal(elements["admin-login"].hidden,false);
});
test("403 and malformed data leave no metrics, no raw errors",async()=>{
  for(const [status,result] of [[403,{detail:"DO NOT LEAK <img src=x>"}],[200,{...sample,jobs:{...sample.jobs,queued:"<img src=x>"}}]]){
    const {elements}=await render({access_token:"qa"},status,result);
    assert.equal(elements["admin-overview"].hidden,true);
    assert.equal(elements["admin-queued"].textContent,"—");
    assert.doesNotMatch(elements["admin-status"].textContent,/LEAK|<img/);
  }
});
test("approved response renders typed metrics and back history scrubs them",async()=>{
  const {calls,elements,events}=await render({access_token:"qa"});
  assert.equal(calls[1].path,"/api/admin/overview");
  assert.equal(calls[1].opts.headers.Authorization,"Bearer qa");
  assert.equal(calls[1].opts.cache,"no-store");
  assert.equal(calls[1].opts.credentials,"omit");
  assert.equal(elements["admin-overview"].hidden,false);
  assert.equal(elements["admin-queued"].textContent,"2");
  assert.equal(elements["admin-sales"].textContent,"Desativadas");
  events.pagehide();
  assert.equal(elements["admin-overview"].hidden,true);
  assert.equal(elements["admin-queued"].textContent,"—");
});
test("old browser sessions discard Google provider credentials when read",async()=>{
  let stored=JSON.stringify({access_token:"fixture",refresh_token:"fixture-refresh",expires_at:9999999999,provider_token:"must-not-persist",user:{email:"hidden@example.invalid"}});
  await runInNewContext(app+"\nRabbit.initAdmin();",{
    document:{addEventListener(){},getElementById(){return {hidden:true,textContent:"",disabled:false}}},
    window:{addEventListener(){}},
    sessionStorage:{getItem:()=>stored,setItem:(key,value)=>{stored=value}},
    fetch:async(path)=>({ok:true,status:200,json:async()=>path==="/api/config"?{supabase_url:"https://example.invalid",supabase_publishable_key:"test"}:sample})
  });
  assert.deepEqual(JSON.parse(stored),{access_token:"fixture",refresh_token:"fixture-refresh",expires_at:9999999999});
});
