const test = require("node:test");
const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {runInNewContext} = require("node:vm");

const app = readFileSync("static/app.js", "utf8");
const html = readFileSync("static/dashboard.html", "utf8");
const css = readFileSync("static/styles.css", "utf8");

async function dashboard({me = {}, checkout = "", claimsFail = false, signedIn = true} = {}) {
  const ids=["editor-access-title","upload-state","account-status","payment-return","claim-list"];
  const elements=Object.fromEntries(ids.map(id=>[id,{textContent:"",hidden:true,replaceChildren(){}}]));
  const calls=[], history=[], redirects=[];
  const result=value=>({ok:true,status:200,json:async()=>value});
  const ctx={
    document:{addEventListener(){},getElementById:id=>elements[id]},
    URLSearchParams,
    location:{search:checkout,pathname:"/dashboard",replace:path=>redirects.push(path)},
    history:{replaceState:(...args)=>history.push(args.at(-1))},
    sessionStorage:{getItem:key=>signedIn&&key==="rabbit_session"?'{"access_token":"synthetic"}':null},
    fetch:async(path,options)=>{
      calls.push([path,options]);
      switch(path){
        case "/api/config":return result({sales_enabled:false,supabase_url:"https://example.invalid",supabase_publishable_key:"test"});
        case "/api/me":if(me instanceof Error)throw me;return result(me);
        case "/api/payment-claims":if(claimsFail)throw Error("indisponível");return result({claims:[]});
        case "/api/checkout/verify":return result({status:"pending"});
        default:assert.fail("Unexpected endpoint: "+path);
      }
    }
  };
  await runInNewContext(app+"\nRabbit.initDashboard();",ctx);
  return {elements,calls,history,redirects};
}

test("Studio entry is prominent and available without opening the account code",()=>{
  assert.match(html, /class="btn primary dashboard-studio-action" href="\/studio">Abrir estúdio/);
  assert.ok(html.indexOf("dashboard-studio-action") < html.indexOf('id="account-status"'));
  assert.match(html, /id="editor-access-title">Verificando o acesso ao editor/);
  assert.match(css, /@media\(max-width:650px\)\{\.dashboard-studio-action\{width:100%\}/);
  assert.doesNotMatch(html, /Processamento ainda não disponível/);
});

test("dashboard heading and description agree for ready, unavailable and preview states",async()=>{
  for(const [me,title,copy] of [
    [{subscription_active:true,editing_engine_online:true},"Editor disponível",/enviar um MP4/],
    [{subscription_active:true,editing_engine_online:false},"Processamento temporariamente indisponível",/Seu acesso está ativo/],
    [{subscription_active:false,editing_engine_online:true},"Estúdio em modo de visualização",/preciso ter acesso ativo/]
  ]){
    const {elements}=await dashboard({me});
    assert.equal(elements["editor-access-title"].textContent,title);
    assert.match(elements["upload-state"].textContent,copy);
  }
});

test("dashboard still handles both payment returns before reading editor status",async()=>{
  let out=await dashboard({checkout:"?abacate_return=1"});
  assert.deepEqual(out.history,["/dashboard"]);
  assert.equal(out.elements["payment-return"].hidden,false);
  assert.match(out.elements["payment-return"].textContent,/AbacatePay/);
  assert.equal(out.calls.some(([path])=>path==="/api/checkout/verify"),false);
  out=await dashboard({checkout:"?order_nsu=o&transaction_nsu=t&slug=s"});
  assert.deepEqual(out.history,["/dashboard"]);
  assert.equal(out.calls[1][0],"/api/checkout/verify");
  assert.equal(out.calls[1][1].method,"POST");
  assert.deepEqual(JSON.parse(out.calls[1][1].body),{order_nsu:"o",transaction_nsu:"t",slug:"s"});
});

test("unknown editor status and unavailable payment history stay distinct",async()=>{
  let out=await dashboard({me:Error("offline")});
  assert.equal(out.elements["editor-access-title"].textContent,"Não foi possível consultar o editor");
  out=await dashboard({me:{subscription_active:true,editing_engine_online:true},claimsFail:true});
  assert.equal(out.elements["editor-access-title"].textContent,"Editor disponível");
  assert.match(out.elements["claim-list"].textContent,/histórico/);
});

test("signed-out users still return to login without any account read",async()=>{
  const out=await dashboard({signedIn:false});
  assert.deepEqual(out.redirects,["/"]);
  assert.deepEqual(out.calls,[]);
});
