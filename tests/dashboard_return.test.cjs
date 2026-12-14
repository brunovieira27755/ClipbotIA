const {test}=require("node:test");
const assert=require("node:assert/strict");
const {readFileSync}=require("node:fs");
const {runInNewContext}=require("node:vm");
const source=readFileSync("static/app.js","utf8");
const cfg={billing_mode:"asaas_public_subscription",supabase_url:"https://example.invalid",supabase_publishable_key:"fixture"};
const auth='{"access_token":"fixture"}';
const keep="rabbit_subscription_return";
const route="/dashboard";
const store=(entries={})=>new Map(Object.entries(entries));
async function run(fn,params={}){
 const {saved=store(),search="",hash="",pathname=route,active=false,mode=cfg.billing_mode,code=200,projects=[],projectsCode=200,oneoffEnabled=false,topup=null}=params;
 const calls=[],nav=[],replaced=[],purchases=[],purchaseLinks=[{hidden:true},{hidden:true}];
 const make=()=>({hidden:true,textContent:"",value:"",dataset:{},firstChild:{},classList:{toggle(){}},children:[],setAttribute(){},removeAttribute(){},addEventListener(){},focus(){},reset(){},showModal(){this.open=true;},replaceChildren(...children){this.children=children},append(...children){this.children.push(...children)}});
 const dom={"studio-entry":make(),"oneoff-package":Object.assign(make(),{value:"essencial"})};
 const get=id=>dom[id]??=Object.assign(make(),{hidden:id!=="dashboard-plan-link"});
 const ok=(data,status=200)=>({ok:status<300,status,json:async()=>data});
 const query={search,hash,pathname,origin:"https://rabbit.example",replace:x=>nav.push(x),assign:x=>nav.push(x)};
 const context={URL,URLSearchParams,Option:function(label,value){this.value=value;},crypto:require("node:crypto").webcrypto,location:query,
  history:{replaceState:(_s,_t,url)=>replaced.push(url)},
  sessionStorage:{getItem:k=>saved.get(k)??null,setItem:(k,v)=>saved.set(k,v),removeItem:k=>saved.delete(k)},
  document:{getElementById:get,createElement:make,addEventListener(){},querySelectorAll(selector){return selector==="[data-oneoff-buy]"?purchaseLinks:[];}},
  fetch:async(p,opts)=>{
   calls.push([p,opts?.method||"GET"]);
   if(p==="/api/config")return ok({...cfg,billing_mode:mode,oneoff_sales_enabled:oneoffEnabled});
   if(p==="/api/plans"||p==="/api/projects/upload-limits")return ok({});
   if(p.startsWith(cfg.supabase_url+"/auth/v1/token?"))return ok({access_token:"new",refresh_token:"new-refresh"});
   if(p==="/api/payment-claims")return ok({claims:[]});
   if(p==="/api/projects")return ok({projects},projectsCode);
   if(p==="/api/me")return ok({subscription_active:active,editing_engine_online:active,
      ...(topup?{id:"fixture-buyer",oneoff_active:topup.active,oneoff_offers:["essencial","creator"]}:{})},code);
   if(topup&&p.endsWith("/oferta/essencial"))return ok({code:"essencial",amount_cents:10000,minutes:410,credit_days:0,version:"rabbit-avulso-pj-v1",terms_text:"teste",post_expiry_text:"teste"});
   if(topup&&p.endsWith("/avulso/checkout")){purchases.push(JSON.parse(opts.body));return ok(typeof topup.checkout==="function"?topup.checkout(purchases.length):topup.checkout);}
   if(topup&&p.endsWith("/avulso/verify"))return ok({status:topup.verification||"pending"});
   throw Error("unexpected endpoint "+p);
  }
 };
 await runInNewContext(source+"\nRabbit."+fn+"();",context);
 await new Promise(setImmediate);
 return {dom,calls,nav,replaced,saved,purchaseLinks,purchases};
}
test("fresh payment return opens the login prompt with an allowlisted tab-local intent",async()=>{
 const s=store();
 const page=await run("initDashboard",{saved:s,search:"?asaas_return=1&next=https://example.invalid"});
 assert.deepEqual(page.nav,["/?auth=login"]);
 assert.deepEqual(page.replaced,["/dashboard"]);
 assert.deepEqual(page.calls,[]);
 assert.ok(Number(s.get(keep).split(":")[1])>0);
 const landing=await run("initLanding",{saved:s,pathname:"/",search:"?auth=login"});
 assert.equal(landing.dom["login-card"].open,true);
 await landing.dom["auth-form"].onsubmit({preventDefault(){}});
 assert.deepEqual(landing.nav,["/dashboard"]);
 const after=await run("initDashboard",{saved:s});
 assert.equal(after.dom["payment-return"].hidden,false);
 assert.equal(after.dom["studio-entry"].hidden,true);
 assert.match(after.dom["payment-return"].textContent,/não confirma/);
 assert.deepEqual(after.calls,[["/api/config","GET"],["/api/me","GET"]]);
});
test("Google callback and the server entitlement stay separate from the return marker",async()=>{
 const s=store({[keep]:"pending:"+Date.now(),rabbit_oauth_verifier:"fixture",rabbit_oauth_started:String(Date.now())});
 const google=await run("finishGoogleOAuth",{saved:s,search:"?code=fixture",pathname:"/auth/callback"});
 assert.deepEqual(google.nav,["/dashboard"]);
 const first=await run("initDashboard",{saved:s,active:false});
 assert.equal(first.dom["studio-entry"].hidden,true);
 const refresh=await run("initDashboard",{saved:s,active:true});
 assert.equal(refresh.dom["studio-entry"].hidden,false);
 assert.match(refresh.dom["payment-return"].textContent,/não é um comprovante/);
 assert.equal(refresh.dom["solicitacoes"],undefined);
 assert.ok(!refresh.calls.some(([url])=>url.includes("payment-claims")));
});
test("existing, expired, ordinary and stale sessions have safe distinct outcomes",async()=>{
 const s=store({rabbit_session:auth});
 const checkout=await run("initDashboard",{saved:s,search:"?asaas_return=1",code:401});
 assert.deepEqual(checkout.nav,["/?auth=login"]);
 assert.equal(s.has("rabbit_session"),false);
 const stale=await run("initDashboard",{saved:store({[keep]:String(Date.now()-1000000),rabbit_session:auth})});
 assert.equal(stale.dom["payment-return"].hidden,true);
 const normal=await run("initDashboard",{saved:store({rabbit_session:auth}),search:"?next=https://example.invalid"});
 assert.deepEqual(normal.nav,[]);
 assert.equal(normal.dom["payment-return"].hidden,true);
 const legacy=await run("initDashboard",{saved:store({rabbit_session:auth}),mode:"infinitepay_recurring_manual_reconciliation"});
 assert.equal(legacy.dom["solicitacoes"],undefined);
 assert.ok(!legacy.calls.some(([url])=>url==="/api/payment-claims"));
});


test("workspace projects only fetch after server grants Studio access",async()=>{
 const results=Array.from({length:5},(_,i)=>({title:i===0?"<img src=x>":("Projeto "+i),status:i===0?"completed":i===1?"processing":"draft",created_at:"2026-12-08T12:00:00Z"}));
 const anon=await run("initDashboard");
 assert.ok(!anon.calls.some(([path])=>path==="/api/projects"));
 const inactive=await run("initDashboard",{saved:store({rabbit_session:auth}),projects:results});
 assert.ok(!inactive.calls.some(([path])=>path==="/api/projects"));
 assert.match(inactive.dom["dashboard-projects"].children[0].textContent,/estiver ativo/);
 const active=await run("initDashboard",{saved:store({rabbit_session:auth}),active:true,projects:results});
 assert.ok(active.calls.some(([path,verb])=>path==="/api/projects"&&verb==="GET"));
 assert.equal(active.dom["studio-entry"].hidden,false);
 const rows=active.dom["dashboard-projects"].children[0].children;
 assert.equal(rows.length,4);
 assert.equal(rows[0].children[1].children[0].textContent,"<img src=x>");
 assert.equal(rows[0].children[2].textContent,"Concluído");
 assert.equal(rows[1].children[2].textContent,"Em edição");
 const failed=await run("initDashboard",{saved:store({rabbit_session:auth}),active:true,projectsCode:502});
 assert.equal(failed.dom["studio-entry"].hidden,false);
 assert.match(failed.dom["dashboard-projects"].children[0].textContent,/Não foi possível/);
});

test("each Asaas return reaches login and then displays its own notice after fresh OAuth",async()=>{
 for(const [raw,state,message] of [["1","pending",/voltou do Asaas/],["expired","expired",/expirada/],["cancelled","cancelled",/cancelada/]]){
  const s=store();
  const returned=await run("initDashboard",{saved:s,search:"?asaas_return="+raw+"&next=https://example.invalid"});
  assert.deepEqual(returned.nav,["/?auth=login"]);
  assert.deepEqual(returned.replaced,["/dashboard"]);
  assert.deepEqual(returned.calls,[]);
  assert.ok(s.get(keep).startsWith(state+":"));
  const login=await run("initLanding",{saved:s,pathname:"/",search:"?auth=login"});
  assert.equal(login.dom["login-card"].open,true);
  s.set("rabbit_oauth_verifier","fixture");
  s.set("rabbit_oauth_started",String(Date.now()));
  const google=await run("finishGoogleOAuth",{saved:s,pathname:"/auth/callback",search:"?code=fixture"});
  assert.deepEqual(google.nav,["/dashboard"]);
  const dash=await run("initDashboard",{saved:s});
  assert.equal(dash.dom["payment-return"].hidden,false);
  assert.match(dash.dom["payment-return"].textContent,message);
  assert.match(dash.dom["payment-return"].textContent,/não confirma.*sem pagar novamente/);
  assert.equal(dash.dom["studio-entry"].hidden,true);
  assert.equal(dash.dom["dashboard-plan-link"].hidden,true);
  assert.deepEqual(dash.calls,[["/api/config","GET"],["/api/me","GET"]]);
 }
});
test("an Asaas hint cannot revoke existing access or approve a payment",async()=>{
 const s=store({rabbit_session:auth});
 const dash=await run("initDashboard",{saved:s,active:true,search:"?asaas_return=cancelled&order_nsu=1&transaction_nsu=2&slug=3"});
 assert.match(dash.dom["payment-return"].textContent,/não é cancelamento.*não é um comprovante/);
 assert.equal(dash.dom["studio-entry"].hidden,false);
 assert.ok(dash.calls.every(([,verb])=>verb==="GET"));
 const unavailable=await run("initDashboard",{saved:s,code:502});
 assert.equal(unavailable.dom["dashboard-plan-link"].hidden,true);
 assert.equal(unavailable.dom["studio-entry"].hidden,true);
});
test("unrecognized, duplicate and expired Asaas hints are ignored",async()=>{
 for(const search of ["?asaas_return=paid","?asaas_return=__proto__","?asaas_return=1&asaas_return=expired","?asaas_return=1&abacate_return=1","?abacate_return=1","?order_nsu=abc&transaction_nsu=def&slug=ghi"]){
  const page=await run("initDashboard",{search});
  assert.deepEqual(page.nav,["/"]);
  assert.deepEqual(page.replaced,[]);
  assert.equal(page.saved.has(keep),false);
 }
 const s=store({[keep]:"pending:"+(Date.now()-1000000),rabbit_session:auth});
 const page=await run("initDashboard",{saved:s});
 assert.equal(page.dom["payment-return"].hidden,true);
 assert.equal(s.has(keep),false);
});

test("publication upload link lands on the Studio form after email login",async()=>{
 const studio=await run("initStudio",{pathname:"/studio",hash:"#project-form"});
 assert.deepEqual(studio.nav,["/?auth=login&entry=studio-upload"]);
 assert.deepEqual(studio.calls,[]);
 const saved=store();
 const landing=await run("initLanding",{saved,pathname:"/",search:"?auth=login&entry=studio-upload&next=https://example.invalid"});
 assert.equal(landing.dom["login-card"].open,true);
 await landing.dom["auth-form"].onsubmit({preventDefault(){}});
 assert.deepEqual(landing.nav,["/studio#project-form"]);
 const returning=await run("initLanding",{saved,pathname:"/",search:"?auth=login&entry=studio-upload"});
 assert.deepEqual(returning.nav,["/studio#project-form"]);
 const inactive=await run("initStudio",{saved,pathname:"/studio",hash:"#project-form"});
 assert.equal(inactive.dom["upload-btn"].disabled,true);
 assert.ok(!inactive.calls.some(([path])=>path==="/api/projects"));
 const ordinary=await run("initStudio",{pathname:"/studio"});
 assert.deepEqual(ordinary.nav,["/"]);
});

test("Google returns to the upload form only with this tab's current PKCE intent",async()=>{
 const saved=store({rabbit_oauth_verifier:"fixture",rabbit_oauth_started:String(Date.now()),rabbit_oauth_studio_upload:"1"});
 const result=await run("finishGoogleOAuth",{saved,search:"?code=fixture&next=https://example.invalid",pathname:"/auth/callback"});
 assert.deepEqual(result.nav,["/studio#project-form"]);
 assert.equal(saved.has("rabbit_oauth_studio_upload"),false);
 const withoutIntent=await run("finishGoogleOAuth",{saved:store({rabbit_oauth_verifier:"fixture",rabbit_oauth_started:String(Date.now())}),search:"?code=fixture&entry=studio-upload"});
 assert.deepEqual(withoutIntent.nav,["/dashboard"]);
});

test("both publication sections point to the same upload form, not a posting action",()=>{
 const home=readFileSync("static/index.html","utf8");
 const studio=readFileSync("static/studio.html","utf8");
 assert.match(home,/id="publicacao"[\s\S]*?href="https:\/\/app\.rabbitdesign\.com\.br\/studio#project-form">Ir para o upload/);
 assert.match(studio,/id="publicacao"[\s\S]*?href="\/studio#project-form">Ir para o upload/);
 assert.match(studio,/<form id="project-form">/);
 assert.match(studio,/id="auto-post-field" hidden/);
 assert.doesNotMatch(studio,/<input id="auto-post"[^>]* checked/);
});

test("coupon link carries only a validated code through the existing login intent",async()=>{
 const s=store();
 const page=await run("initDashboard",{saved:s,search:"?cupom=abc20",hash:"#oneoff-checkout"});
 assert.deepEqual(page.nav,["/?auth=login&entry=oneoff"]);
 assert.equal(JSON.parse(s.get("rabbit_partner_coupon")).code,"ABC20");
 const dup=store();
 await run("initDashboard",{saved:dup,search:"?cupom=abc20&cupom=other"});
 assert.equal(dup.has("rabbit_partner_coupon"),false);
 const google=await run("finishGoogleOAuth",{saved:store({rabbit_oauth_partners:"admin",rabbit_oauth_verifier:"fixture",rabbit_oauth_started:String(Date.now())}),search:"?code=fixture",pathname:"/auth/callback"});
 assert.deepEqual(google.nav,["/parceiros?admin=1"]);
});

test("each price card sends its own package through login; only known packages are stored",async()=>{
 const html=readFileSync("static/index.html","utf8");
 const dashboard=readFileSync("static/dashboard.html","utf8");
 assert.doesNotMatch(html,/Pro ilimitado/i);
 assert.doesNotMatch(dashboard,/Pro: minutos ilimitados/i);
 for(const sku of ["essencial","creator"]){
  assert.ok(html.includes('/dashboard?pacote='+sku+'#oneoff-checkout'));
  const s=store();
  const start=await run("initDashboard",{saved:s,search:"?pacote="+sku+"&cupom=CABRAL30",hash:"#oneoff-checkout"});
  assert.deepEqual(start.nav,["/?auth=login&entry=oneoff"]);
  assert.equal(JSON.parse(s.get("rabbit_oneoff_package")).code,sku);
  assert.equal(JSON.parse(s.get("rabbit_partner_coupon")).code,"CABRAL30");
  const reentry=await run("initLanding",{saved:s,pathname:"/",search:"?auth=login&entry=oneoff"});
  await reentry.dom["auth-form"].onsubmit({preventDefault(){}});
  assert.deepEqual(reentry.nav,["/dashboard#oneoff-checkout"]);
  assert.equal(JSON.parse(s.get("rabbit_oneoff_package")).code,sku);
 }
 for(const search of ["?pacote=studio","?pacote=essencial&pacote=creator","?pacote=https://example.invalid"]){
  const s=store();
  await run("initDashboard",{saved:s,search,hash:"#oneoff-checkout"});
  assert.equal(s.has("rabbit_oneoff_package"),false);
 }
});

test("landing has current copy and only presents buying links when enabled",async()=>{
 const html=readFileSync("static/index.html","utf8");
 assert.doesNotMatch(html,/pré-lançamento|em desenvolvimento|quando as vendas abrirem|Pro ilimitado/i);
 assert.match(html,/Exemplo ilustrativo/);
 assert.match(html,/R\$ 100/);
 assert.match(html,/R\$ 150/);
 assert.equal((html.match(/data-oneoff-buy[^>]* hidden/g)||[]).length,2);
 for(const oneoffEnabled of [false,true]){
  const page=await run("initLanding",{pathname:"/",oneoffEnabled});
  assert.ok(page.purchaseLinks.every(link=>link.hidden===!oneoffEnabled));
  assert.equal(page.dom["oneoff-launch-status"]?.hidden??true,oneoffEnabled);
 }
});

test("existing credits do not hide repeat purchases or imply a new payment was confirmed",async()=>{
 const ref="rabbit-infinite-oneoff-"+"a".repeat(32);
 const s=store({rabbit_session:auth});
 const args={saved:s,topup:{active:true,checkout:{status:"pending",checkout_url:"https://buy.infinitepay.io/fixture/only",order_ref:ref}}};
 const page=await run("initDashboard",args);
 assert.equal(page.dom["oneoff-checkout"].hidden,false);
 page.dom["oneoff-accepted"].checked=true;
 await page.dom["oneoff-pay"].onclick();
 assert.deepEqual(page.nav,["https://buy.infinitepay.io/fixture/only"]);
 assert.match(page.purchases[0].attempt,/^[a-f0-9-]{36}$/);
 const reload=await run("initDashboard",args);
 reload.dom["oneoff-accepted"].checked=true;
 await reload.dom["oneoff-pay"].onclick();
 assert.notEqual(reload.purchases[0].attempt,page.purchases[0].attempt);
 const search="?infinitepay_return=1&order_nsu="+ref+"&transaction_nsu=tx-1&slug=slug-1";
 const uncertain=await run("initDashboard",{...args,search});
 assert.match(uncertain.dom["oneoff-return-state"].textContent,/Não pague novamente/);
 assert.equal(uncertain.dom["oneoff-checkout"].hidden,false);
 const confirmed=await run("initDashboard",{...args,search,topup:{...args.topup,verification:"credited"}});
 assert.match(confirmed.dom["oneoff-return-state"].textContent,/Pagamento confirmado/);
 assert.equal(confirmed.dom["oneoff-checkout"].hidden,false);
 confirmed.dom["oneoff-accepted"].checked=true;
 await confirmed.dom["oneoff-pay"].onclick();
 assert.notEqual(confirmed.purchases[0].attempt,page.purchases[0].attempt);
});

test("confirmed InfinitePay checkout URL redirects in the same tab",async()=>{
 const ref="rabbit-infinite-oneoff-"+"b".repeat(32);
 for(const [host,redirect] of [["checkout.infinitepay.io",true],["checkout.infinitepay.io.evil.example",false]]){
  const link="https://"+host+"/fixture/order";
  const s=store({rabbit_session:auth});
  const page=await run("initDashboard",{saved:s,topup:{active:true,checkout:{status:"pending",checkout_url:link,order_ref:ref}}});
  page.dom["oneoff-accepted"].checked=true;
  await page.dom["oneoff-pay"].onclick();
  assert.deepEqual(page.nav,redirect?[link]:[]);
 }
});

test("retry keeps the order id, but an explicit separate purchase gets a new id",async()=>{
 const ref="rabbit-infinite-oneoff-"+"c".repeat(32);
 const link="https://checkout.infinitepay.io/fixture/second";
 const s=store({rabbit_session:auth});
 const page=await run("initDashboard",{saved:s,topup:{active:true,checkout:n=>(
   n<3?{status:"verification_required"}:{status:"pending",checkout_url:link,order_ref:ref}
 )}});
 const button=page.dom["oneoff-pay"], accepted=page.dom["oneoff-accepted"];
 accepted.checked=true;
 await button.onclick();
 await button.onclick();
 assert.equal(page.purchases[0].attempt,page.purchases[1].attempt);
 assert.equal(page.nav.length,0);
 assert.equal(page.dom["oneoff-new-attempt"].hidden,false);
 page.dom["oneoff-new-attempt"].onclick();
 assert.equal(accepted.checked,false);
 accepted.checked=true;
 await button.onclick();
 assert.notEqual(page.purchases[2].attempt,page.purchases[0].attempt);
 assert.deepEqual(page.nav,[link]);
 assert.equal(accepted.checked,false);
});

test("expired checkout gives a fresh purchase without replaying the old order",async()=>{
 const ref="rabbit-infinite-oneoff-"+"d".repeat(32);
 const link="https://checkout.infinitepay.io/fixture/new";
 const page=await run("initDashboard",{saved:store({rabbit_session:auth}),topup:{active:true,checkout:n=>(
   n===1?{status:"expired"}:{status:"pending",checkout_url:link,order_ref:ref}
 )}});
 const button=page.dom["oneoff-pay"], accepted=page.dom["oneoff-accepted"];
 accepted.checked=true;
 await button.onclick();
 assert.match(page.dom["oneoff-feedback"].textContent,/expirou/);
 assert.equal(accepted.checked,false);
 accepted.checked=true;
 await button.onclick();
 assert.notEqual(page.purchases[1].attempt,page.purchases[0].attempt);
 assert.deepEqual(page.nav,[link]);
});
