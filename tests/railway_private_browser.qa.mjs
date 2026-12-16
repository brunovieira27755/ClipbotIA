import {chromium} from "playwright-core";
import {createServer} from "node:http";
import {Readable} from "node:stream";
import {writeFileSync,truncateSync} from "node:fs";

const lab=process.env.QA_LAB_ENV, supa=process.env.QA_LAB_SUPABASE;
const host=process.env.QA_LAB_API, origin="http://127.0.0.1:47815";
const owner=process.env.QA_OWNER_ID, other=process.env.QA_OTHER_ID;
const size=201_000_000; const pause=(ms)=>new Promise(r=>setTimeout(r,ms));
const log=(step,value=true)=>console.log(JSON.stringify({rabbit_browser_qa:step,value}));
let step="identify_lab", runtime, browser, base, cfg;
const check=(ok)=>{if(!ok)throw Error("unexpected_result")};
function waitResponse(page,p,method="POST"){
  return page.waitForResponse(res=>new URL(res.url()).pathname===p&&res.request().method()===method,{timeout:90000});
}
async function main(){
  check(lab&&host?.endsWith(".railway.internal")&&new URL(supa).hostname.endsWith(".supabase.co")&&owner&&other&&owner!==other&&process.env.RAILWAY_ENVIRONMENT_ID===lab);
  step="wake_private_api";
  for(let attempt=0;attempt<7&&!cfg;attempt++){
    for(const port of [8000,8080]){
      try{
        const candidate="http://"+host+":"+port;
        const r=await fetch(candidate+"/api/config",{signal:AbortSignal.timeout(5500)});
        log("private_api_http",{port,status:r.status});
        if(r.ok){cfg=await r.json();base=candidate;break}
      }catch(e){if(attempt===0||attempt===6)log("private_api_connect",{port,error:e?.code||e?.name});}
    }
    if(!cfg)await pause(1200);
  }
  check(cfg);
  step="guard_lab_config";
  check(cfg.supabase_url===supa&&!cfg.sales_enabled&&!cfg.oneoff_sales_enabled);
  const auth=async(prefix,id)=>{
    const r=await fetch(supa+"/auth/v1/token?grant_type=password",{method:"POST",
      headers:{apikey:cfg.supabase_publishable_key,"content-type":"application/json"},
      body:JSON.stringify({email:process.env[prefix],password:process.env[prefix+"_PASSWORD"]}),
      signal:AbortSignal.timeout(12000)});
    if(!r.ok)throw Error("http_"+r.status);const j=await r.json();check(j.user.id===id);return j.access_token;
  };
  const req=async(t,path,body,wanted=200)=>{
    const r=await fetch(base+path,{method:body===undefined?"GET":"POST",headers:{authorization:"Bearer "+t,
      "content-type":"application/json"},body:body===undefined?undefined:JSON.stringify(body),signal:AbortSignal.timeout(35000)});
    if(![wanted].flat().includes(r.status))throw Error("http_"+r.status);
    return r.json();
  };
  step="fixture_accounts"; const t=await auth("QA_OWNER",owner), t2=await auth("QA_OTHER",other);
  const oldBal=(await req(t,"/api/me")).available_minutes;
  const snapshot=await req(t,"/api/projects");
  check(oldBal>=10&&snapshot.upload_limits.max_bytes===2_000_000_000);
  const leftovers=snapshot.projects.filter(v=>v.status==="draft"&&/^QA navegador [0-9]{13} [AB]$/.test(v.title));
  check(leftovers.length<=1);
  for(const row of leftovers){
    const stopped=await req(t,"/api/projects/"+row.id+"/multipart/cancel",{});
    check(stopped.status==="cancelled");
    log("previous_synthetic_draft_discarded");
  }
  step="synthetic_input";
  const source=await fetch(supa+"/storage/v1/object/authenticated/rabbit-qa-source/synthetic.mp4",
    {headers:{apikey:cfg.supabase_publishable_key,authorization:"Bearer "+t}});
  check(source.ok); const head=Buffer.from(await source.arrayBuffer());check(head.length===276157);
  const atom=Buffer.alloc(8);atom.writeUInt32BE(size-head.length);atom.write("free",4);
  const fixture="/tmp/rabbit-qabrowser-201m.mp4";writeFileSync(fixture,Buffer.concat([head,atom]));truncateSync(fixture,size);
  const stamp="QA navegador "+Date.now();

  runtime=createServer(async (incoming, outgoing)=>{
    try{
      const p=new URL(incoming.url,origin);
      if(!(p.pathname==="/studio"||p.pathname.startsWith("/static/")||p.pathname.startsWith("/api/"))){
        outgoing.writeHead(404).end();return;
      }
      const headers=new Headers();
      for(const [k,v] of Object.entries(incoming.headers))if(v!==undefined&&!["host","accept-encoding","connection","transfer-encoding"].includes(k))headers.set(k,Array.isArray(v)?v.join(", "):v);
      headers.set("accept-encoding","identity");
      const same=await fetch(base+p.pathname+p.search,{method:incoming.method,headers,redirect:"manual",
        body:["GET","HEAD"].includes(incoming.method)?undefined:Readable.toWeb(incoming),duplex:"half"});
      const out=Object.fromEntries(same.headers);
      for (const k of ["connection","transfer-encoding"])delete out[k];
      if(out["content-encoding"]){delete out["content-encoding"];delete out["content-length"];}
      outgoing.writeHead(same.status,out);
      if(same.body) Readable.fromWeb(same.body).pipe(outgoing);else outgoing.end();
    }catch{if(!outgoing.headersSent)outgoing.writeHead(502);outgoing.end();}
  });
  await new Promise((resolve,reject)=>{runtime.once("error",reject);runtime.listen(47815,"127.0.0.1",resolve);});
  step="launch_chromium";
  browser=await chromium.launch({headless:true,
    args:["--no-sandbox","--disable-dev-shm-usage"],
    env:Object.fromEntries(Object.entries(process.env).filter(([k,v])=>["PATH","HOME","TMPDIR","LD_LIBRARY_PATH","FONTCONFIG_PATH"].includes(k)&&typeof v==="string"))});
  const page=await browser.newPage({viewport:{width:390,height:940}});
  await page.addInitScript(tok=>sessionStorage.setItem("rabbit_session",JSON.stringify({access_token:tok})),t);
  let breakPart=true;
  await page.route("https://**.storageapi.dev/**",async r=>{
    const u=new URL(r.request().url());
    if(breakPart&&r.request().method()==="PUT"&&u.searchParams.get("partNumber")==="2"){await r.abort("failed");return;}
    await r.continue();
  });
  page.on("console",msg=>{if(msg.type()==="error"&&/CORS policy|Access-Control-Allow-Origin/i.test(msg.text()))log("browser_cors_rejected");});
  page.on("requestfailed",r=>{const u=new URL(r.url());if(u.hostname.endsWith(".storageapi.dev"))log("storage_request_failed",{
    method:r.method(),part:Number(u.searchParams.get("partNumber"))||null,reason:r.failure()?.errorText?.slice(0,60)
  });});
  async function studio(title){
    await page.goto(origin+"/studio",{waitUntil:"domcontentloaded"});
    await page.locator("#studio-step-next").waitFor({state:"visible"});
    check((await page.locator('label[for="project-file"]').innerText()).includes("2 GB"));
    await page.locator("#project-title").fill(title);
    await page.locator("#project-file").setInputFiles(fixture);
    await page.locator("#studio-step-next").click();
    await page.locator("#studio-step-next").click();
    await page.locator("#studio-source-rights").check();
  }
  step="upload_first_part";
  await studio(stamp+" A");
  const aResponse=waitResponse(page,"/api/projects");
  await page.locator("#upload-btn").click();
  const ar=await aResponse;check(ar.status()===201);const a=await ar.json();
  await page.locator("#upload-message.error").waitFor({timeout:90000});
  const resume=await req(t,"/api/projects/"+a.id+"/multipart",{fingerprint:a.resumable.fingerprint});
  log("real_parts_received",resume.received); check(resume.received.length===1&&resume.received[0]===1);
  step="recover_after_reload";
  await studio(stamp+" A");
  const sameResponse=waitResponse(page,"/api/projects");
  await page.locator("#upload-btn").click();
  const sr=await sameResponse;check(sr.status()===201&&(await sr.json()).id===a.id);
  await page.locator("#upload-message.error").waitFor({timeout:90000});log("resumed_same_project");
  step="discard_and_replace";
  await req(t2,"/api/projects/"+a.id+"/multipart/cancel",{},[403,404]);
  await studio(stamp+" B");
  await page.locator("#upload-btn").click();
  await page.locator("#discard-large-draft").waitFor({state:"visible"});
  page.once("dialog",d=>d.accept());
  const discardResponse=waitResponse(page,"/api/projects/"+a.id+"/multipart/cancel");
  await page.locator("#discard-large-draft").click();
  const discarded=await discardResponse;check(discarded.ok()&&(await discarded.json()).status==="cancelled");
  check((await req(t,"/api/me")).available_minutes===oldBal);log("discarded_no_credit_charge");
  breakPart=false;
  const bResponse=waitResponse(page,"/api/projects");
  await page.locator("#upload-btn").click();
  const br=await bResponse;check(br.status()===201);const b=await br.json();check(b.id!==a.id);
  const completeResponse=waitResponse(page,"/api/projects/"+b.id+"/upload-complete");
  check((await completeResponse).ok());log("browser_upload_complete",size);
  step="queue";
  const job=await req(t,"/api/projects/"+b.id+"/queue",{requested_clips:1,clip_duration_target:80});
  let jobDone=false;
  for(let i=0;i<90;i++){
    const result=(await req(t,"/api/jobs")).jobs.find(v=>v.id===job.job_id);
    if(result?.status==="completed"){jobDone=true;break}
    if(["failed","cancelled","partial"].includes(result?.status))throw Error("job_"+result.status);
    await pause(5000);
  }
  check(jobDone);log("browser_upload_processed");
  step="private_download";
  const clip=(await req(t,"/api/outputs")).outputs.find(v=>v.job_id===job.job_id);
  check(clip?.duration_seconds>=70&&clip.duration_seconds<=90);
  const output=await req(t,"/api/outputs/"+clip.id+"/download");
  const uri=new URL(output.url);check(uri.origin===supa&&uri.pathname.includes("/object/sign/videos-editados/"));
  await req(t2,"/api/outputs/"+clip.id+"/download",undefined,[403,404]);
  await page.goto(origin+"/studio",{waitUntil:"domcontentloaded"});
  await page.evaluate(async url=>{const v=document.createElement("video");v.src=url;v.preload="metadata";v.muted=true;v.id="rabbit-fixture-qavideo";document.body.append(v);},output.url);
  await page.waitForFunction(()=>{const v=document.getElementById("rabbit-fixture-qavideo");return v?.duration>70&&v.duration<90;},{},{timeout:35000});
  log("private_playback_and_other_denied",clip.duration_seconds);log("complete");
}
try{await main();}catch(err){log("failed",{stage:step,error:/^(http_|job_|unexpected_result)/.test(err?.message)?err.message:String(err?.name||"Error")});process.exitCode=1}
finally{await browser?.close();runtime?.closeAllConnections();runtime?.close();}
