const test=require("node:test");
const assert=require("node:assert/strict");
const {readFileSync}=require("node:fs");
const {runInNewContext}=require("node:vm");

const html=readFileSync("static/admin.html","utf8");
const app=readFileSync("static/app.js","utf8");
const sample={worker_online:true,sales_enabled:false,jobs_window_hours:24,jobs:{queued:2,processing:1,completed:12,failed:0,partial:0,cancelled:1}};

async function render(session,status=200,result=sample){
  const elements=Object.fromEntries(Array.from(html.matchAll(/id="([^"]+)"/g),m=>[m[1],{hidden:true,textContent:"",disabled:false,reset(){},scrollIntoView(){}}]));
  const calls=[], events={};
  const response=(code,data)=>({ok:code===200,status:code,json:async()=>data});
  await runInNewContext(app+"\nRabbit.initAdmin();",{
    document:{addEventListener(){},getElementById:id=>elements[id]},
    window:{addEventListener:(name,fn)=>{events[name]=fn;}},location:{hash:"#cadastro-empresa"},
    sessionStorage:{getItem:()=>JSON.stringify(session)},
    fetch:async(path,opts)=>{
      calls.push({path,opts});
      return path==="/api/config"
        ?response(200,{supabase_url:"https://example.invalid",supabase_publishable_key:"test"})
        :path==="/api/admin/seller-company-draft"?response(200,{saved:opts.method==="POST"}):response(status,result);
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
    document:{addEventListener(){},getElementById(){return {hidden:true,textContent:"",disabled:false,reset(){},scrollIntoView(){}}}},
    window:{addEventListener(){}},
    sessionStorage:{getItem:()=>stored,setItem:(key,value)=>{stored=value}},
    fetch:async(path)=>({ok:true,status:200,json:async()=>path==="/api/config"?{supabase_url:"https://example.invalid",supabase_publishable_key:"test"}:sample})
  });
  assert.deepEqual(JSON.parse(stored),{access_token:"fixture",refresh_token:"fixture-refresh",expires_at:9999999999});
});
test("an in-flight refresh cannot restore the session after logout",async()=>{
  let stored=JSON.stringify({access_token:"old",refresh_token:"old-refresh",expires_at:1});
  const elements=Object.fromEntries(Array.from(html.matchAll(/id="([^"]+)"/g),m=>[m[1],{hidden:true,textContent:"",disabled:false,reset(){},scrollIntoView(){}}]));
  let resolveRefresh, announceRefresh;
  const started=new Promise(res=>{announceRefresh=res;});
  const refresh=new Promise(res=>{resolveRefresh=res;});
  const response=(data)=>({ok:true,status:200,json:async()=>data});
  let overviewRequests=0;
  const location={};
  const running=runInNewContext(app+"\nRabbit.initAdmin();",{
    document:{addEventListener(){},getElementById:id=>elements[id]},
    window:{addEventListener(){}},location,
    sessionStorage:{getItem:()=>stored,setItem:(k,v)=>{stored=v;},removeItem:()=>{stored=null;}},
    fetch:async(path)=>{
      if(path==="/api/config")return response({supabase_url:"https://example.invalid",supabase_publishable_key:"fixture"});
      if(path.endsWith("grant_type=refresh_token")){announceRefresh();return refresh;}
      if(path.endsWith("/auth/v1/logout"))return response({});
      overviewRequests++;
      return response(sample);
    }
  });
  await started;
  await elements.logout.onclick();
  assert.equal(stored,null);
  resolveRefresh(response({access_token:"new",refresh_token:"new-refresh"}));
  await running;
  assert.equal(stored,null);
  assert.equal(overviewRequests,0);
  assert.equal(elements["admin-overview"].hidden,true);
  assert.equal(location.href,"/");
});

test("CPF starts hidden, requires explicit consent, and is not on the public landing",()=>{
  assert.match(html,/id="cadastro-cpf"[^>]*hidden/);
  assert.match(html,/id="seller-cpf-form"[^>]*hidden/);
  assert.match(html,/id="seller-cpf-consent"[^>]*required/);
  assert.match(html,/id="seller-cpf-submit"[^>]*disabled/);
  assert.doesNotMatch(readFileSync("static/index.html","utf8"),/seller-cpf-form|admin-seller\.js/);
});
test("company form remains separate and submits private draft only",async()=>{
  const {elements,calls,events}=await render({access_token:"qa"});
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(elements["company-form"].hidden,false);
  elements["company-cnpj"].value="12.345.678/0001-95";
  elements["company-name"].value="Empresa de teste LTDA";
  await elements["company-form"].onsubmit({preventDefault(){}});
  const saved=calls.find(c=>c.opts.method==="POST");
  assert.equal(saved.path,"/api/admin/seller-company-draft");
  assert.deepEqual(JSON.parse(saved.opts.body),{legal_name:"Empresa de teste LTDA",cnpj:"12.345.678/0001-95"});
  assert.match(elements["company-status"].textContent,/Rascunho privado salvo/);
  assert.equal(elements["admin-sales"].textContent,"Desativadas");
  events.pagehide();
  assert.equal(elements["company-form"].hidden,true);
});
