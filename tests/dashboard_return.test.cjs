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
 const {saved=store(),search="",hash="",pathname=route,active=false,mode=cfg.billing_mode,code=200,projects=[],projectsCode=200,oneoffEnabled=false,topup=null,orderHistory=null,welcomeMinutes=0}=params;
 const calls=[],nav=[],replaced=[],purchases=[],purchaseLinks=[{hidden:true,dataset:{oneoffBuy:"essencial"}},{hidden:true,dataset:{oneoffBuy:"creator"}}];
 const make=()=>({hidden:true,textContent:"",value:"",dataset:{},firstChild:{},classList:{toggle(){}},children:[],setAttribute(){},removeAttribute(){},addEventListener(){},focus(){},reset(){},showModal(){this.open=true;},close(){this.open=false;},replaceChildren(...children){this.children=children},append(...children){this.children.push(...children)}});
 const dom={"studio-entry":make(),"oneoff-package":Object.assign(make(),{value:"essencial"})};
 for(const item of purchaseLinks){item.setAttribute=()=>{};item.removeAttribute=()=>{};}
 const buys=["essencial","creator"].map(code=>Object.assign(make(),{dataset:{buyPackage:code}}));
 dom["oneoff-checkout"]=Object.assign(make(),{querySelectorAll:()=>buys});
 const get=id=>{
  if(pathname!=="/"&&id==="rd-catalog")return null;
  return dom[id]??=Object.assign(make(),{hidden:id!=="dashboard-plan-link"});};
 const ok=(data,status=200)=>({ok:status<300,status,json:async()=>data});
 const query={search,hash,pathname,origin:"https://rabbit.example",replace:x=>nav.push(x),assign:x=>nav.push(x)};
 const context={URL,URLSearchParams,Option:function(label,value){this.value=value;},crypto:require("node:crypto").webcrypto,location:query,
  history:{replaceState:(_s,_t,url)=>replaced.push(url)},
  sessionStorage:{getItem:k=>saved.get(k)??null,setItem:(k,v)=>saved.set(k,v),removeItem:k=>saved.delete(k)},
  document:{getElementById:get,createElement:make,addEventListener(){},querySelectorAll(selector){return selector==="[data-oneoff-buy]"?purchaseLinks:[];}},
  setTimeout:fn=>{queueMicrotask(fn);return 1;},
  fetch:async(p,opts)=>{
   calls.push([p,opts?.method||"GET"]);
   if(p==="/api/config")return ok({...cfg,billing_mode:mode,oneoff_sales_enabled:oneoffEnabled,oneoff_order_history:orderHistory!==null,welcome_minutes:welcomeMinutes});
   if(p.endsWith("/catalogo"))return (oneoffEnabled||topup)?ok({provider:"InfinitePay",billing:"one_off",terms_version:"rabbit-avulso-pj-v1",credit_days:0,packages:[
     {code:"essencial",name:"Essencial",amount_cents:10000,minutes:410},{code:"creator",name:"Creator",amount_cents:15000,minutes:815}
   ]}):ok({},503);
   if(p==="/api/plans"||p==="/api/projects/upload-limits")return ok({});
   if(p.startsWith(cfg.supabase_url+"/auth/v1/token?"))return ok({access_token:"new",refresh_token:"new-refresh"});
   if(p==="/api/payment-claims")return ok({claims:[]});
   if(p==="/api/projects")return ok({projects},projectsCode);
   if(p==="/api/me")return ok({subscription_active:active,editing_engine_online:active,
      ...(topup?{id:"fixture-buyer",oneoff_active:topup.active,oneoff_offers:["essencial","creator"]}:{})},code);
   if(orderHistory&&p.endsWith("/avulso/pedidos"))return ok({orders:orderHistory});
   if(topup&&p.endsWith("/oferta/essencial"))return ok({code:"essencial",amount_cents:10000,minutes:410,credit_days:0,version:"rabbit-avulso-pj-v1",terms_text:"teste",post_expiry_text:"teste"});
   if(topup&&p.endsWith("/avulso/rapido")){purchases.push(JSON.parse(opts.body));return ok(typeof topup.checkout==="function"?topup.checkout(purchases.length):topup.checkout);}
   if(topup&&p.endsWith("/avulso/verify"))return ok({status:topup.verification||"pending"});
   if(topup&&p.endsWith("/cupom"))return ok(opts?.method==="POST"
    ?{status:"applied",bonus_minutes:123}
    :{status:topup.verification==="credited"?"paid":"pending",eligible:topup.verification==="credited",bonus_minutes:0});
   throw Error("unexpected endpoint "+p);
  }
 };
 await runInNewContext(source+"\nRabbit."+fn+"();",context);
 await new Promise(setImmediate);
 return {dom,calls,nav,replaced,saved,purchaseLinks,purchases,buys};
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
 assert.match(home,/id="publicacao"[\s\S]*?href="\/studio#project-form">Ir para o upload/);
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

test("landing uses the verified catalogue; no fallback prices or buy action appear on outage",async()=>{
 const html=readFileSync("static/index.html","utf8");
 assert.doesNotMatch(html,/Pro ilimitado|R\$ 100|R\$ 150/i);
 assert.match(html,/transcrição fornecida; não é depoimento de cliente/);
 assert.match(html,/rabbit-demo-web-corte\.mp4/);
 assert.match(html,/id="demo-sound"/);
 assert.doesNotMatch(html,/id="review-open"/);
 for(const oneoffEnabled of [false,true]){
  const page=await run("initLanding",{pathname:"/",oneoffEnabled});
  assert.equal(page.dom["rd-catalog"].children.length,oneoffEnabled?2:0);
  assert.equal(page.dom["oneoff-launch-status"].hidden,oneoffEnabled);
  assert.equal(page.dom["rd-catalog-retry"].hidden,oneoffEnabled);
 }
});

const ref="rabbit-infinite-oneoff-"+"a".repeat(32);
const link="https://buy.infinitepay.io/fixture/only";
const pending={status:"pending",checkout_url:link,order_ref:ref};
const proof="?infinitepay_return=1&order_nsu="+ref+"&transaction_nsu=tx-1&slug=slug-1";
const click={preventDefault(){}};

test("offer shows the current price and one click opens a fresh order",async()=>{
 const page=await run("initLanding",{pathname:"/",oneoffEnabled:true,saved:store({rabbit_session:auth}),topup:{checkout:pending}});
 const select=page.dom["rd-catalog"].children[1].children.at(-1);
 assert.match(page.dom["rd-catalog"].children[1].children[1].textContent,/150/);
 assert.equal(page.purchases.length,0);
 await select.onclick(click);
 assert.deepEqual(page.nav,[link]);
 assert.equal(page.purchases[0].offer,"creator");
 assert.deepEqual(Object.keys(page.purchases[0]).sort(),["accepted","attempt","offer","terms_version"]);
 await select.onclick(click);
 assert.notEqual(page.purchases[0].attempt,page.purchases[1].attempt);
 assert.ok(!page.calls.some(([path])=>path.includes("/oferta")||path.endsWith("/cupom")));
});

test("the buy button resumes after login with no intermediate screen",async()=>{
 const s=store();
 const landing=await run("initLanding",{pathname:"/",oneoffEnabled:true,saved:s});
 await landing.dom["rd-catalog"].children[0].children.at(-1).onclick(click);
 assert.deepEqual(landing.nav,["/?auth=login&entry=oneoff"]);
 assert.equal(landing.purchases.length,0);
 const login=await run("initLanding",{pathname:"/",search:"?auth=login&entry=oneoff",saved:s});
 await login.dom["auth-form"].onsubmit(click);
 assert.deepEqual(login.nav,["/dashboard#oneoff-checkout"]);
 const dashboard=await run("initDashboard",{saved:s,hash:"#oneoff-checkout",topup:{checkout:pending}});
 assert.deepEqual(dashboard.nav,[link]);
 assert.equal(dashboard.purchases[0].offer,"essencial");
});

test("paid return only shows the coupon after confirmation, then updates the exact order",async()=>{
 const s=store({rabbit_session:auth});
 const args={saved:s,search:proof,topup:{checkout:pending}};
 const uncertain=await run("initDashboard",args);
 assert.match(uncertain.dom["oneoff-return-state"].textContent,/Não pague novamente/);
 assert.equal(uncertain.dom["postpay-coupon"].open,undefined);
 const paid=await run("initDashboard",{...args,topup:{...args.topup,verification:"credited"}});
 assert.equal(paid.dom["postpay-coupon"].open,true);
 paid.dom["postpay-coupon-code"].value="cabral30";
 await paid.dom["postpay-coupon-form"].onsubmit(click);
 assert.equal(paid.dom["postpay-coupon"].open,false);
 assert.match(paid.dom["oneoff-return-state"].textContent,/\+123 minutos/);
 assert.ok(paid.calls.some(([path,method])=>path.endsWith("/"+ref+"/cupom")&&method==="POST"));
 assert.equal(paid.purchases.length,0);
});

test("signed-out provider return retains proof through login",async()=>{
 const s=store();
 const redirected=await run("initDashboard",{saved:s,search:proof});
 assert.deepEqual(redirected.nav,["/?auth=login"]);
 assert.deepEqual(redirected.replaced,["/dashboard"]);
 assert.ok(s.get("rabbit_oneoff_return").includes(ref));
 s.set("rabbit_session",auth);
 const paid=await run("initDashboard",{saved:s,topup:{verification:"credited"}});
 assert.ok(paid.calls.some(([path])=>path.endsWith("/verify")));
 assert.equal(paid.dom["postpay-coupon"].open,true);
});

test("invalid provider host is never followed, and another purchase is always possible",async()=>{
 const page=await run("initDashboard",{saved:store({rabbit_session:auth}),topup:{checkout:n=>n===1
  ?{...pending,checkout_url:"https://buy.infinitepay.io.example.invalid/"}:pending}});
 assert.equal(page.dom["oneoff-checkout"].hidden,false);
 await page.buys[0].onclick();
 assert.deepEqual(page.nav,[]);
 await page.buys[0].onclick();
 assert.deepEqual(page.nav,[link]);
 assert.equal(page.purchases[0].attempt,page.purchases[1].attempt);
 await page.buys[0].onclick();
 assert.notEqual(page.purchases[1].attempt,page.purchases[2].attempt);
});


test("a fresh tab finds old orders without issuing or settling anything",async()=>{
 const paidRef="rabbit-infinite-oneoff-"+"f".repeat(32);
 const expiredRef="rabbit-infinite-oneoff-"+"a".repeat(32);
 const fixture={offer:"essencial",amount_cents:10000,minutes:410,created_at:"2026-12-15T13:00:00Z"};
 const result=await run("initDashboard",{saved:store({rabbit_session:auth}),topup:{active:true,verification:"credited"},
   orderHistory:[{...fixture,order_ref:paidRef,state:"confirmed"},{...fixture,order_ref:expiredRef,state:"expired_link"}]});
 assert.equal(result.dom["oneoff-history"].hidden,false);
 const list=result.dom["oneoff-history-list"].children;
 assert.equal(list.length,2);
 list[1].children[1].onclick();
 assert.match(result.dom["oneoff-return-state"].textContent,/Link expirado/);
 assert.match(result.dom["oneoff-return-reference"].textContent,new RegExp(expiredRef));
 assert.equal(result.dom["postpay-coupon-open"].hidden,true);
 assert.equal(result.calls.some(([p])=>p.endsWith(expiredRef+"/cupom")),false);
 list[0].children[1].onclick();
 await new Promise(setImmediate);
 assert.match(result.dom["oneoff-return-state"].textContent,/Pagamento confirmado/);
 assert.match(result.dom["oneoff-return-reference"].textContent,new RegExp(paidRef));
 assert.ok(result.calls.some(([p,m])=>p.endsWith(paidRef+"/cupom")&&m==="GET"));
 assert.equal(result.calls.some(([,m])=>m==="POST"),false);
});


test("buy login uses the verified package price and clear signup/login paths",async()=>{
 const page=await run("initLanding",{pathname:"/",search:"?auth=login&entry=oneoff",oneoffEnabled:true,
   saved:store({rabbit_oneoff_package:JSON.stringify({code:"creator",at:Date.now(),approved:true})})});
 assert.equal(page.dom["login-card"].open,true);
 assert.equal(page.dom["tab-login"].textContent,"Já tenho conta");
 assert.equal(page.dom["tab-signup"].textContent,"Criar conta");
 assert.match(page.dom["plan-hint"].textContent,/Creator.*150,00.*815/);
 page.dom["tab-signup"].onclick();
 assert.match(page.dom["plan-hint"].textContent,/Creator.*150,00.*815/);
 assert.equal(page.purchases.length,0);
});


test("free CTA opens signup with no payment and falls back when the welcome offer is off",async()=>{
 const page=await run("initLanding",{pathname:"/",oneoffEnabled:true,welcomeMinutes:10});
 assert.equal(page.dom["hero-trial"].hidden,false);
 assert.equal(page.dom["hero-packages"].hidden,true);
 let intercepted=false;
 page.dom["hero-trial"].onclick({preventDefault(){intercepted=true;}});
 assert.ok(intercepted);
 assert.equal(page.dom["login-card"].open,true);
 assert.equal(page.dom["auth-title"].textContent,"Crie sua conta");
 assert.equal(page.dom["auth-trial-note"].hidden,false);
 page.dom["tab-login"].onclick();
 assert.equal(page.dom["auth-trial-note"].hidden,true);
 assert.equal(page.purchases.length,0);
 const direct=await run("initLanding",{pathname:"/",search:"?auth=signup&entry=teste",welcomeMinutes:10});
 assert.equal(direct.dom["login-card"].open,true);
 assert.equal(direct.dom["auth-title"].textContent,"Crie sua conta");
 assert.equal(direct.dom["auth-trial-note"].hidden,false);
 const off=await run("initLanding",{pathname:"/",oneoffEnabled:true});
 assert.equal(off.dom["hero-trial"].hidden,true);
 assert.equal(off.dom["hero-packages"].hidden,false);
});
