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
