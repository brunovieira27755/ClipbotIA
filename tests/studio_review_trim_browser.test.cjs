const test=require("node:test");
const assert=require("node:assert/strict");
const {readFileSync}=require("node:fs");
const {runInNewContext}=require("node:vm");

class Element {
  constructor(tag){this.dataset={};this.tag=tag;this.children=[];this.hidden=true;this.value="";this.checked=false;}
  append(...children){this.children.push(...children);}
  replaceChildren(...children){this.children=children;}
  setAttribute(k,v){this[k]=v;}
  scrollIntoView(){}
  focus(){this.focused=true;}
  get valueAsNumber(){return this.value===""?NaN:Number(this.value);}
  checkValidity(){return Number.isFinite(this.valueAsNumber)&&this.valueAsNumber>=this.min&&this.valueAsNumber<=this.max;}
}
function descendants(node){return [node,...(node.children||[]).flatMap(descendants)]}
async function open({failRefresh=false,direction=null,lines=[]}={}){
  const body=new Element("review-body"), panel=new Element("review-panel"), calls=[];
  const document={
    getElementById:id=>id==="review-body"?body:panel,
    createElement:tag=>new Element(tag),
    createTextNode:text=>({textContent:text})
  };
  const studio=runInNewContext(readFileSync("static/review-tools.js","utf8")+"\n"+readFileSync("static/studio.js","utf8")+"\nClipStudio;",{document});
  const request=async (url,options)=>{
    assert.equal(url,"/api/jobs/demo/plan");
    if(options){calls.push(JSON.parse(options.body));return {saved:true}}
    return {candidates:[{start:0,end:80,reason:"Teste",text:"Texto.",lines,gpt_editorial_note:direction},{start:80,end:160,reason:"Teste 2",text:"Outro texto."}]};
  };
  await studio.openPlan({id:"demo"},request,async()=>{if(failRefresh)throw Error("refresh unavailable")});
  const elements=descendants(body);
  return {body,calls,elements,byText:text=>elements.find(el=>el.textContent===text)};
}
const tick=()=>new Promise(resolve=>setImmediate(resolve));
test("submits exact source milliseconds, even if follow-up refresh fails",async()=>{
  const {body,calls,elements,byText}=await open({failRefresh:true});
  const inputs=elements.filter(n=>n.type==="number");
  inputs[0].value="10.25"; inputs[1].value="70.475";
  byText("Aprovar e gerar MP4").onclick();
  await tick();
  assert.deepEqual(calls,[{choices:[0,1],trims:[{index:0,start_ms:10250,end_ms:70475}]}]);
  assert.equal(body.children[0].textContent,"Trechos aprovados para renderização.");
});
test("invalid ranges are not submitted; restoring the suggestion keeps legacy approval",async()=>{
  const {calls,elements,byText}=await open();
  const inputs=elements.filter(n=>n.type==="number");
  inputs[1].value="3";
  byText("Aprovar e gerar MP4").onclick();
  assert.deepEqual(calls,[]);
  assert.match(elements.find(n=>n.role==="status").textContent,/Trecho 1/);
  assert.equal(inputs[0].focused,true);
  byText("Voltar ao trecho sugerido").onclick();
  byText("Aprovar e gerar MP4").onclick();
  await tick();
  assert.deepEqual(calls,[{choices:[0,1]}]);
});
test("edits on unchecked suggestions are ignored, and cancel remains explicit",async()=>{
  const {calls,elements,byText}=await open();
  elements.find(n=>n.type==="checkbox").checked=false;
  elements.find(n=>n.type==="number").value="invalid";
  byText("Aprovar e gerar MP4").onclick();await tick();
  assert.deepEqual(calls,[{choices:[1]}]);
  const next=await open();
  next.byText("Descartar plano e liberar minutos").onclick();await tick();
  assert.deepEqual(next.calls,[{choices:null}]);
});

test("identifies continuous direction in review without changing approval",async()=>{
  const {calls,elements,byText}=await open({direction:{direction_version:2,variant:1,promise:"O que mudou?"}});
  assert.ok(elements.some(n=>String(n.textContent).includes("Montagem contínua")));
  assert.ok(byText("O que este corte responde: O que mudou?"));
  byText("Aprovar e gerar MP4").onclick();await tick();
  assert.deepEqual(calls,[{choices:[0,1]}]);
});

test("speech controls respect source times and flag tentative words and unfinished exchanges",async()=>{
  const lines=[{start_ms:0,end_ms:12500,text:"Bem-vindos."},
    {start_ms:12625,end_ms:37600,text:"Foi um bom jogo?",check:true},
    {start_ms:37600,end_ms:79800,text:"Sim, conseguimos vencer."}];
  const {elements,calls}=await open({lines});
  const button=name=>elements.find(n=>n["aria-label"]===name);
  assert.equal(button("Terminar na fala 1").disabled,true);
  button("Começar na fala 2").onclick();
  button("Terminar na fala 2").onclick();
  const summary=elements.find(n=>n["aria-live"]==="polite");
  assert.match(summary.textContent,/pergunta/);
  assert.match(summary.textContent,/conferir na transcrição/);
  assert.equal(button("Começar na fala 3").disabled,true);
  elements.find(n=>n.textContent==="Aprovar e gerar MP4").onclick();
  await tick();
  assert.deepEqual(calls,[{choices:[0,1],trims:[{index:0,start_ms:12625,end_ms:37600}]}]);
});

test("hook search normalizes accents, distinguishes repeated phrases and posts exact source onset",async()=>{
  const lines=[{start_ms:0,end_ms:4500,text:"Abertura."},
    {start_ms:4800,end_ms:15500,text:"Eu não acreditei!"},
    {start_ms:30125,end_ms:50900,text:"Eu não acreditei!"},
    {start_ms:65100,end_ms:79800,text:"Final."}];
  const {elements,byText,calls}=await open({lines});
  assert.ok(byText("Selecione o gancho"));
  const search=elements.find(n=>n.type==="search");
  const picks=elements.filter(n=>n.className==="hook-choice");
  assert.equal(picks[3].disabled,true);
  search.value="NAO acreditei";search.oninput();
  assert.deepEqual(picks.map(n=>n.hidden),[true,false,false,true]);
  assert.match(picks[2].textContent,/0:30,125/);
  picks[2].onclick();
  assert.equal(picks[2]["aria-pressed"],"true");
  assert.match(elements.find(n=>n.className==="hook-current").textContent,/Início manual/);
  byText("Aprovar e gerar MP4").onclick();await tick();
  assert.deepEqual(calls,[{choices:[0,1],trims:[{index:0,start_ms:30125,end_ms:80000}]}]);
});
test("resetting the hook preserves a manual ending and failed searches never move the start",async()=>{
  const lines=[{start_ms:0,end_ms:5000,text:"Entrada."},{start_ms:16000,end_ms:60500,text:"Pergunta?"}];
  const {elements,byText,calls}=await open({lines});
  elements.find(n=>n["aria-label"]==="Terminar na fala 2").onclick();
  elements.filter(n=>n.className==="hook-choice")[1].onclick();
  const search=elements.find(n=>n.type==="search");
  search.value="inexistente";search.oninput();
  assert.ok(elements.some(n=>String(n.textContent).includes("Nenhuma fala encontrada")));
  assert.equal(elements.find(n=>n.type==="number").valueAsNumber,16);
  byText("Voltar ao início sugerido").onclick();
  byText("Aprovar e gerar MP4").onclick();await tick();
  assert.deepEqual(calls,[{choices:[0,1],trims:[{index:0,start_ms:0,end_ms:60500}]}]);
});

const line=(start,text,check=false)=>({start_ms:start,end_ms:start+2200,text,check});
const phrases=[
  line(0,"Bom dia, pessoal, tudo bem?"),
  line(4000,"Por que a empresa quase fechou?"),
  line(7000,"Nossa fábrica ficou parada."),
  line(12525,"Eu perdi tudo em 24 horas."),
  line(17200,"Eu perdi tudo em 24 horas!"),
  line(21000,"Então ele me deu 800 reais."),
  line(30000,"Ninguém imaginava como a história mudou."),
  line(36500,"Meu maior erro foi assinar sem ler.",true),
  line(74000,"Eu consegui recomeçar do zero.")
];
test("three distinct grounded suggestions and exact approval after selecting a real phrase",async()=>{
  const {elements,byText,calls}=await open({lines:phrases});
  const cards=elements.filter(e=>e.className==="suggested-hook");
  assert.equal(cards.length,3);
  assert.deepEqual(cards.map(e=>e.children[1].textContent).sort(),[phrases[1].text,phrases[3].text,phrases[6].text].sort());
  const card=cards.find(e=>e.children[1].textContent===phrases[3].text);
  assert.equal(card["aria-pressed"],"false");
  assert.equal(elements.find(e=>e.type==="number").valueAsNumber,0);
  card.onclick();
  assert.equal(card["aria-pressed"],"true");
  byText("Aprovar e gerar MP4").onclick();await tick();
  assert.deepEqual(calls,[{choices:[0,1],trims:[{index:0,start_ms:12525,end_ms:80000}]}]);
});
test("a new end updates suggestions, search hides highlights, invalid questions fall back to manual",async()=>{
  const {elements}=await open({lines:phrases});
  const search=elements.find(e=>e.type==="search"),group=elements.find(e=>e.className==="hook-suggestions");
  search.value="perdi";search.oninput();assert.equal(group.hidden,true);
  search.value="";search.oninput();assert.equal(group.hidden,false);
  const end=elements.filter(e=>e.type==="number")[1];
  end.value=26;end.oninput();
  assert.equal(group.children.filter(e=>e.className==="suggested-hook").length,1);
  const invalid=await open({lines:[line(0,"Mas ele nunca me contou isso."),line(3250,"Quem ficou com o prêmio?")]});
  assert.equal(invalid.elements.filter(e=>e.className==="suggested-hook").length,0);
  assert.equal(invalid.elements.filter(e=>e.className==="hook-choice").length,2);
});
test("preview takes no network requests, follows both trims and releases media after stop and project change",async()=>{
  const revoked=[],made=[];
  class Local extends Element{
    constructor(tag){super(tag);made.push(this)}
    pause(){this.paused=true}
    load(){}
    removeAttribute(key){delete this[key]}
    play(){this.duration=120;this.readyState=2;this.onloadedmetadata();return Promise.resolve()}
    click(){this.clicked=true}
  }
  const document={createElement:t=>new Local(t)};
  const tools=runInNewContext(readFileSync("static/review-tools.js","utf8")+"\nRabbitReviewTools;",{
    document,URL:{createObjectURL:f=>"blob:"+f.name,revokeObjectURL:u=>revoked.push(u)},
    requestAnimationFrame:()=>1,cancelAnimationFrame:()=>{}
  });
  const input=value=>({valueAsNumber:value,checkValidity:()=>true});
  const project={id:"a",source_size_bytes:200};
  const sample=tools.preview(project,input(15.2),input(75.85),0);
  const click=t=>made.find(n=>n.textContent===t).onclick();
  tools.remember("b",{name:"other.mp4",size:200});
  click("Ver início · 5 s");
  const picker=made.find(n=>n.type==="file");
  assert.equal(picker.clicked,true);assert.equal(made.some(n=>n.tag==="video"),false);
  picker.files=[{name:"wrong.mp4",size:201}];picker.onchange();
  assert.ok(made.some(n=>/mesmo MP4/.test(n.textContent)));
  picker.files=[{name:"right.mp4",size:200}];picker.onchange();
  click("Ver início · 5 s");
  const first=made.filter(n=>n.tag==="video").at(-1);
  assert.equal(first.currentTime,15.2);
  first.currentTime=20.2;first.ontimeupdate();
  assert.equal(first.paused,true);
  click("Ver final · 5 s");
  const last=made.filter(n=>n.tag==="video").at(-1);
  assert.equal(last.currentTime,70.85);
  sample.reset();assert.equal(last.paused,true);
  assert.deepEqual(revoked,["blob:right.mp4","blob:right.mp4"]);
  tools.clear();picker.clicked=false;click("Ver final · 5 s");assert.equal(picker.clicked,true);
});
