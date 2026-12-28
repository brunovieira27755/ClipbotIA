const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const original = "1\r\n00:00:00,120 --> 00:00:01,850\r\nUma fala.\r\n\r\n2\r\n00:00:02,000 --> 00:00:05,002\r\nOutra fala.\r\n";
function openReview(subtitles){
  const downloads=[], calls=[], blobs=new Map();
  const doc={nodes:new Map(),getElementById(id){
    if(!this.nodes.has(id))this.nodes.set(id,new El("div"));return this.nodes.get(id);
  },createElement(tag){return new El(tag)}};
  class El {
    constructor(tag){this.tag=tag;this.children=[];this.dataset={};this.value="";this.textContent="";}
    append(...items){this.children.push(...items)}
    replaceChildren(...items){this.children=items}
    scrollIntoView(){}
    add(item){this.children.push(item)}
    addEventListener(){}
    setAttribute(){}
    click(){if(this.tag==="a"&&this.download)downloads.push({name:this.download,blob:blobs.get(this.href)});
      else this.onclick?.({preventDefault(){}});}
    focus(){}
    find(fn){if(fn(this))return this;for(const child of this.children){const match=child.find?.(fn);if(match)return match}}
    submit(){this.onsubmit({preventDefault(){}});}
  }
  class LocalURL extends URL {
    static createObjectURL(blob){const id="blob:"+blobs.size;blobs.set(id,blob);return id}
    static revokeObjectURL(id){blobs.delete(id)}
  }
  const request=async(path,opt)=>{
    calls.push([path,opt]);
    return path.endsWith("/review")?{editorial_report:{title:"Teste",subtitles}}:{url:"https://example.invalid/signed"};
  }
  const ctx=vm.createContext({document:doc,URL:LocalURL,Blob,Date,Math,Option:function(label,value){this.label=label;this.value=value},
                              request,setTimeout(){}});
  vm.runInContext(fs.readFileSync("static/studio.js","utf8"),ctx);
  return vm.runInContext('ClipStudio.openOutput({id:"fixture"},request)',ctx).then(()=>{
    const root=doc.getElementById("review-body");
    return {root,downloads,calls};
  });
}

test('caption sidecar correction preserves original times, raw download and read-only API',async ()=>{
  const {root,downloads,calls}=await openReview(original);
  const editor=root.find(e=>e.tag==="details"&&e.children[0]?.textContent.startsWith("Corrigir texto"));
  assert.ok(editor);
  assert.match(editor.children[1].textContent,/não mudam o MP4/);
  const form=editor.find(e=>e.tag==="form"),edit=form.find(e=>e.tag==="textarea"),next=form.find(e=>e.textContent==="Próximo");
  edit.value="Correção ágil.\n\nMantém sentido.";edit.oninput();next.click();
  assert.equal(edit.value,"Outra fala.");
  edit.value="";edit.oninput();form.submit();
  assert.match(form.children[3].textContent,/Preencha/);assert.equal(downloads.length,0);
  edit.value="Vídeo sem mudanças.";edit.oninput();form.submit();
  const untouched=root.find(e=>e.textContent==="Baixar legendas SRT");untouched.click();
  assert.deepEqual(downloads.map(d=>d.name),["corte-fixture-legendas-corrigidas.srt","corte-fixture.srt"]);
  assert.equal(await downloads[0].blob.text(),"1\n00:00:00,120 --> 00:00:01,850\nCorreção ágil.\nMantém sentido.\n\n2\n00:00:02,000 --> 00:00:05,002\nVídeo sem mudanças.\n");
  assert.equal(await downloads[1].blob.text(),original);
  assert.deepEqual(calls,[["/api/outputs/fixture/review",undefined],["/api/outputs/fixture/download",undefined]]);
});

test('truncated, invalid or absent sidecars do not offer a misleading edit',async()=>{
  for(const value of [original.padEnd(55000,"a"),"1\n00:00:02,000 --> 00:00:01,000\nFalha",undefined]){
    const {root}=await openReview(value);
    assert.equal(root.find(e=>e.tag==="summary"&&e.textContent.startsWith("Corrigir texto")),undefined);
    assert.equal(Boolean(root.find(e=>e.textContent==="Baixar legendas SRT")),Boolean(value));
  }
});

test("bulk edits match whole terms, can be undone, preserve literal tokens and escape WebVTT",async()=>{
  const {root,downloads,calls}=await openReview(original.replace("Uma fala.","AÇÃO ação! Reação.").replace("Outra fala.","Ação & <show>."));
  const panel=root.find(e=>e.className==="caption-batch");
  const find=panel.children[2].children[0],replacement=panel.children[3].children[0];
  const action=text=>root.find(e=>e.textContent===text);
  const edit=root.find(e=>e.tag==="textarea");
  find.value="ação";replacement.value="$& <X>";replacement.oninput();
  assert.match(panel.children[4].textContent,/3 ocorrências · 2 trechos/);
  action("Substituir em todas").click();
  assert.equal(edit.value,"$& <X> $& <X>! Reação.");
  action("Baixar VTT").click();
  assert.equal(downloads[0].name,"corte-fixture-legendas-corrigidas.vtt");
  assert.equal(await downloads[0].blob.text(),"WEBVTT\n\n00:00:00.120 --> 00:00:01.850\n$&amp; &lt;X&gt; $&amp; &lt;X&gt;! Reação.\n\n00:00:02.000 --> 00:00:05.002\n$&amp; &lt;X&gt; &amp; &lt;show&gt;.\n");
  action("Desfazer troca").click();
  assert.equal(edit.value,"AÇÃO ação! Reação.");
  action("Próximo").click();
  assert.equal(edit.value,"Ação & <show>.");
  assert.equal(calls.length,2);
});
test("jump to overlapping or fast captions; empty edits block both exports",async()=>{
  const {root,downloads}=await openReview(original.replace("02,000","01,755").replace("Outra fala.","palavra ".repeat(15)));
  const byText=text=>root.find(e=>e.textContent===text),edit=root.find(e=>e.tag==="textarea");
  byText("Próximo alerta").click();
  const status=root.find(e=>e.className==="subtitle-check").children[0].textContent;
  assert.match(status,/Leitura rápida/);assert.match(status,/Sobreposição/);
  edit.value="";edit.oninput();byText("Baixar VTT").click();
  assert.equal(downloads.length,0);
});
