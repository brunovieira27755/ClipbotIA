const test=require("node:test");
const assert=require("node:assert/strict");
const {readFileSync}=require("node:fs");
const {runInNewContext}=require("node:vm");

class Element {
  constructor(tag){this.tag=tag;this.children=[];this.hidden=true;this.value="";this.checked=false;}
  append(...children){this.children.push(...children);}
  replaceChildren(...children){this.children=children;}
  setAttribute(k,v){this[k]=v;}
  scrollIntoView(){}
  focus(){this.focused=true;}
  get valueAsNumber(){return this.value===""?NaN:Number(this.value);}
  checkValidity(){return Number.isFinite(this.valueAsNumber)&&this.valueAsNumber>=this.min&&this.valueAsNumber<=this.max;}
}
function descendants(node){return [node,...(node.children||[]).flatMap(descendants)]}
async function open({failRefresh=false,direction=null}={}){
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
    return {candidates:[{start:0,end:80,reason:"Teste",text:"Texto.",gpt_editorial_note:direction},{start:80,end:160,reason:"Teste 2",text:"Outro texto."}]};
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
