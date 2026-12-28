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
  const studio=runInNewContext(readFileSync("static/studio.js","utf8")+"\nClipStudio;",{document});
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
