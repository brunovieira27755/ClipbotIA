const test = require("node:test");
const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {runInNewContext} = require("node:vm");

test("Rabbit checkout opens only the exact provider sandbox URL", async () => {
  const good = "https://sandbox.asaas.com/000/checkoutSession/show/01234567-89ab-cdef-1234-56789abcdef0";
  for (const [link, flag, shouldOpen] of [
    [good,true,true], [good,false,false],
    [good.replace("sandbox.asaas.com","asaas.com"),true,false],
    [good+"?redirect=example.com",true,false],
    [good.replace("/000/","/other/"),true,false],
    [good.replace("https://","https://qa@"),true,false]
  ]) {
    const elements = {};
    const element = tag => ({tag, dataset:{}, children:[], append(...x){this.children.push(...x)}, replaceChildren(){this.children=[]}});
    elements["plan-grid"] = element("grid");
    const opened=[], alerts=[];
    const response = data => ({ok:true,status:200,json:async()=>data});
    const canvas={
      URL, URLSearchParams, alert: message=>alerts.push(message),
      document:{addEventListener(){},getElementById:id=>elements[id],createElement:element},
      sessionStorage:{getItem:k=>k==="rabbit_session"?'{"access_token":"qa"}':null},
      location:{search:"?asaas_test=1",assign:url=>opened.push(url)},
      fetch:async(url,opts)=>{
        if(url==="/api/plans") return response({});
        if(url==="/api/config") return response({asaas_sandbox_enabled:true,sales_enabled:false,supabase_url:"https://example.invalid",supabase_publishable_key:"test"});
        assert.equal(url,"/api/asaas/sandbox/checkout");
        assert.equal(JSON.parse(opts.body).plan_code,"essencial");
        return response({checkout_url:link,sandbox:flag});
      }
    };
    await runInNewContext(readFileSync("static/app.js","utf8")+"\nRabbit.initLanding();",canvas);
    await elements["plan-grid"].children[0].children.find(item=>item.tag==="button").onclick();
    assert.deepEqual(opened,shouldOpen?[good]:[]);
    assert.equal(alerts.length,shouldOpen?0:1);
  }
});

test("closed, unknown and legacy routes do not route customers to payments", async()=>{
 const app=readFileSync("static/app.js","utf8");
 assert.doesNotMatch(app,/invoice\.infinitepay\.io|window\.open\(CHECKOUTS/);
 const url="https://app.abacatepay.com/pay/bill_fixture01";
 for(const [status,search,mode,testFlag,opened] of [
  [false,"","abacatepay_subscription",false,false],
  [true,"","infinitepay_recurring_manual_reconciliation",false,false],
  [true,"?asaas_test=1","abacatepay_subscription",false,false],
  [true,"","abacatepay_subscription",true,false],
  [true,"","abacatepay_subscription",false,true],
  [false,"?abacate_test=1","abacatepay_sandbox",true,true],
  [false,"?abacate_test=1","abacatepay_sandbox",false,false],
  [false,"","abacatepay_sandbox",true,false],
 ]){
  const element=tag=>({tag,dataset:{},children:[],append(...v){this.children.push(...v)},replaceChildren(){this.children=[]}});
  const grid=element("grid"), routes=[], nav=[];
  const ok=data=>({ok:true,status:200,json:async()=>data});
  await vmRun();
  async function vmRun(){
   await runInNewContext(app+"\nRabbit.initLanding();",{
    URL,URLSearchParams,alert(){},document:{addEventListener(){},getElementById:id=>id==="plan-grid"?grid:undefined,createElement:element},
    sessionStorage:{getItem:()=>JSON.stringify({access_token:"fixture"})},
    location:{search,assign:u=>nav.push(u)},
    fetch:async(p)=>{
     if(p==="/api/plans"||p==="/api/projects/upload-limits")return ok({});
     if(p==="/api/config")return ok({sales_enabled:status,billing_mode:mode,supabase_url:"https://example.invalid",supabase_publishable_key:"test"});
     routes.push(p);
     return ok({checkout_url:url,sandbox:testFlag});
    }
   });
   const button=grid.children[0].children.find(child=>child.tag==="button");
   const expectedRoute=mode==="abacatepay_subscription"&&status&&!search||mode==="abacatepay_sandbox"&&search;
   assert.equal(button.disabled,!expectedRoute);
   await button.onclick(); // Verify the handler also fails closed.
   assert.deepEqual(routes,expectedRoute?["/api/abacatepay/checkout"]:[]);
   assert.deepEqual(nav,opened?[url]:[]);
  }
 }
});

test("all three official plans send only their code and reject noncanonical destinations", async()=>{
 const app=readFileSync("static/app.js","utf8");
 const good="https://asaas.com/checkoutSession/show?id=fixture_checkout";
 for(const [link,pilot,sandbox,expected] of [[good,false,false,true],[good,true,false,false],[good,false,true,false],
 [good+"&next=example.com",false,false,false],[good+"#extra",false,false,false],[good.replace("https://","https://fixture@"),false,false,false],
 [good.replace("asaas.com","sandbox.asaas.com"),false,false,false]]){
  const element=tag=>({tag,dataset:{},children:[],append(...v){this.children.push(...v)},replaceChildren(){this.children=[]}});
  const grid=element("grid"),routes=[],nav=[];
  const ok=data=>({ok:true,status:200,json:async()=>data});
  await runInNewContext(app+"\nRabbit.initLanding();",{
   URL,URLSearchParams,alert(){},document:{addEventListener(){},getElementById:id=>id==="plan-grid"?grid:undefined,createElement:element},
   sessionStorage:{getItem:()=>JSON.stringify({access_token:"fixture"})},
   location:{search:"",assign:u=>nav.push(u)},
   fetch:async(p,opts)=>{
    if(p==="/api/plans"||p==="/api/projects/upload-limits")return ok({});
    if(p==="/api/config")return ok({sales_enabled:true,billing_mode:"asaas_public_subscription",supabase_url:"https://example.invalid",supabase_publishable_key:"fixture"});
    routes.push([p,JSON.parse(opts.body)]);
    return ok({checkout_url:link,pilot,sandbox});
   }
  });
  for(const card of grid.children)await card.children.find(x=>x.tag==="button").onclick();
  assert.deepEqual(routes,["essencial","creator","studio"].map(plan_code=>["/api/asaas/production/checkout",{plan_code}]));
  assert.deepEqual(nav,expected?[good,good,good]:[]);
 }
});
