// Browser smoke test on Linux runners with Chrome. Only local fixture data is used.
const {test}=require("node:test");
const assert=require("node:assert/strict");
const fs=require("node:fs");
const path=require("node:path");
const os=require("node:os");
const {pathToFileURL}=require("node:url");
const {spawnSync}=require("node:child_process");
const chrome=["/usr/bin/google-chrome","/usr/bin/google-chrome-stable","/usr/lib/chromium/chromium"].find(p=>fs.existsSync(p));

test("mobile plan fits at 375px and posts the chosen millisecond from real DOM controls",
     {skip:chrome?false:"Chrome unavailable"},()=>{
  const work=fs.mkdtempSync(path.join(os.tmpdir(),"rabbit-review-"));
  try{
    const script=name=>'<script src="'+pathToFileURL(path.resolve("static",name)).href+'"></script>';
    const stylesheet=name=>'<link rel="stylesheet" href="'+pathToFileURL(path.resolve("static",name)).href+'">';
    const html=path.join(work,"mobile.html");
    fs.writeFileSync(html,`<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
      <meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src file: 'unsafe-inline'; style-src file: 'unsafe-inline'; media-src blob:">
      ${stylesheet("studio.css")}${stylesheet("rabbit-workspace-v2.css")}
      <style>body{margin:0}main{width:375px;max-width:100%;padding:16px;box-sizing:border-box}*{box-sizing:border-box}</style>
      </head><body data-page="studio" class="rabbit-work-v2"><main>
      <section id="review-panel" hidden><div id="review-body"></div></section></main>
      ${script("review-tools.js")}${script("studio.js")}
      <script>
      (async()=>{
        const check=(ok,why)=>{if(!ok)throw Error(why)};
        let sent;
        const request=async(_,opt)=>{
          if(opt){sent=JSON.parse(opt.body);return {}}
          return {candidates:[{start:0,end:80,reason:"Podcast",lines:[
            {start_ms:0,end_ms:2700,text:"Olá, pessoal!"},
            {start_ms:5025,end_ms:7900,text:"Eu perdi tudo em 24 horas."},
            {start_ms:8100,end_ms:12400,text:"Aprendi a começar de novo."}
          ]}]};
        };
        await ClipStudio.openPlan({id:"job",project_id:"project"},request,async()=>{},{id:"project"});
        const panel=document.querySelector(".hook-picker");
        check(panel,"gancho ausente");
        panel.open=true;
        const pick=panel.querySelector(".suggested-hook");
        check(pick&&pick.offsetWidth,"sugestões invisíveis");
        pick.click();
        check(pick.getAttribute("aria-pressed")==="true","seleção");
        const query=panel.querySelector('input[type=search]');
        query.value="comecar";query.dispatchEvent(new Event("input"));
        check(panel.querySelectorAll(".hook-choice:not([hidden])").length===1,"busca");
        query.value="";query.dispatchEvent(new Event("input"));
        const main=document.querySelector("main");
        check(main.scrollWidth<=main.clientWidth+1,"largura "+main.scrollWidth+" de "+main.clientWidth);
        const controls=[...main.querySelectorAll("button")];
        check(controls.some(b=>b.textContent==="Ver início · 5 s"&&b.offsetHeight>=44),"prévia");
        controls.find(b=>b.textContent==="Aprovar e gerar MP4").click();
        check(sent?.trims?.[0]?.start_ms===5025&&sent.trims[0].end_ms===80000,"aprovação");
        document.body.dataset.validated="yes";
      })().catch(e=>{document.body.dataset.error=String(e.message)});
      </script></body></html>`);
    const result=spawnSync(chrome,["--headless","--disable-gpu","--disable-background-networking",
      "--no-first-run","--no-default-browser-check","--user-data-dir="+work+"/profile",
      "--window-size=375,812","--dump-dom",pathToFileURL(html).href],
      {encoding:"utf8",timeout:30000});
    assert.equal(result.status,0,result.error?.message||result.stderr.slice(-750));
    assert.match(result.stdout.match(/<body[^>]*>/)?.[0]||"missing body",/data-validated="yes"/);
  }finally{fs.rmSync(work,{recursive:true,force:true,maxRetries:3})}
});
