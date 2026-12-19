const {chromium}=require("playwright");
const assert=require("node:assert/strict");
const origin="http://127.0.0.1:8782";
(async()=>{
 const b=await chromium.launch({...(process.env.TEST_CHROMIUM?{executablePath:process.env.TEST_CHROMIUM}:{}),args:["--no-sandbox"]});
 try{
  for(const width of [320,390,1440]){
   const ctx=await b.newContext({viewport:{width,height:820}});
   let foreign=0;
   await ctx.route("**/*",async r=>{
     const u=new URL(r.request().url());
     const json=(body)=>r.fulfill({json:body});
     if(u.hostname==="auth.test"&&u.pathname.startsWith("/auth/v1/"))return json({access_token:"fixture-token",refresh_token:"fixture-refresh",expires_in:3600});
     if(u.origin!==origin){foreign++;return r.abort();}
     if(u.pathname==="/api/config")return json({supabase_url:"https://auth.test",supabase_publishable_key:"fixture-public",welcome_minutes:10});
     if(u.pathname==="/api/me")return json({studio_access:true,available_minutes:1,oneoff_offers:["starter","essencial","creator"]});
     if(u.pathname==="/api/projects")return json({projects:[],worker_online:true,upload_limits:{max_bytes:200000000}});
     if(u.pathname==="/api/jobs")return json({jobs:[]});
     if(u.pathname==="/api/outputs")return json({outputs:[]});
     if(u.pathname==="/api/checkout/infinitepay/avulso/catalogo")return json({provider:"InfinitePay",billing:"one_off",credit_days:0,packages:[{code:"starter",amount_cents:3000,minutes:60},{code:"essencial",amount_cents:10000,minutes:410}]});
     if(u.pathname.startsWith("/api/"))return json({});
     return r.continue();
   });
   const p=await ctx.newPage();
   await p.goto(origin+"/primeiro-corte");
   await p.getByRole("link",{name:"Criar meu primeiro corte grátis"}).waitFor();
   assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
   await p.getByRole("button",{name:"Qual erro você cometeu quando começou a jogar?"}).click();
   await p.getByText("Uma lição de partida",{exact:true}).waitFor();
   if(width===390&&process.env.PREVIEW_PNG)await p.screenshot({path:process.env.PREVIEW_PNG,fullPage:true});
   await p.getByRole("link",{name:"Já gravei, quero enviar"}).click();
   await p.locator("#login-card[open]").waitFor();
   await p.locator("#auth-email").fill("teste@example.invalid");
   await p.locator("#auth-password").fill("teste-ficticio-123");
   await p.locator("#auth-submit").click();
   await p.waitForURL("**/studio#project-form");
   await p.getByText("Saldo disponível: 1 min.",{exact:true}).waitFor();
   if(process.env.TEST_MP4){
    await p.locator("#project-file").setInputFiles(process.env.TEST_MP4);
    await p.getByText("Mais 60 minutos",{exact:false}).waitFor();
    assert.match(await p.locator("#first-cut-suggested-offer a").getAttribute("href"),/pacote=starter/);
   }
   assert.equal(foreign,0,"network must remain inside fixture");
   console.log("OK",width);
   await ctx.close();
  }
 }finally{await b.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
