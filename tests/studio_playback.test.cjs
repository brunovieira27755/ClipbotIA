const {test}=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');

function harness(download,onDownload){
  class Element {
    constructor(tag){this.tag=tag;this.children=[];this.listeners={};this.value="";}
    append(...children){this.children.push(...children)}
    replaceChildren(...children){this.children=children}
    scrollIntoView(){}
    add(){}
    addEventListener(name, fn){this.listeners[name]=fn}
    setAttribute(){}
    find(fn){if(fn(this))return this;return this.children.map(x=>x.find?.(fn)).find(Boolean)}
    dispatch(type){return this.listeners[type]?.()}
  }
  const nodes=new Map();
  const document={createElement:tag=>new Element(tag),getElementById(id){
    if(!nodes.has(id))nodes.set(id,new Element('div'));
    return nodes.get(id);
  }};
  const studio=vm.runInNewContext(fs.readFileSync('static/studio.js','utf8')+'\nClipStudio;',
    {document,URL,Option:function(){},Date,Math});
  let calls=0;
  const request=async path=>path.endsWith('/review')?{editorial_report:{title:'Trecho'}}:download(++calls,path);
  return {open:id=>studio.openOutput({id},request,onDownload),root:document.getElementById('review-body'),calls:()=>calls};
}
const asset=n=>({url:'https://example.invalid/private?token='+n,expires_in:180});
const tick=()=>new Promise(resolve=>setImmediate(resolve));

test('private preview renews once on a failed URL; later failure offers manual retry or MP4',async()=>{
  const f=harness(async n=>asset(n));
  await f.open('test-output');
  const video=f.root.find(e=>e.tag==='video');
  const message=f.root.find(e=>e.textContent==='Carregando a prévia…');
  const retry=f.root.find(e=>e.textContent==='Recarregar prévia');
  const download=f.root.find(e=>e.textContent==='Baixar MP4');
  assert.equal(new URL(video.src).searchParams.get('token'),'1');
  assert.equal(new URL(video.src).searchParams.has('download'),false);
  assert.equal(retry.hidden,true);
  video.dispatch('error');await tick();
  assert.equal(f.calls(),2);
  assert.equal(new URL(video.src).searchParams.get('token'),'2');
  assert.equal(new URL(download.href).searchParams.get('download'),'corte-test-output.mp4');
  video.dispatch('error');await tick();
  assert.equal(f.calls(),2);
  assert.equal(retry.hidden,false);
  assert.match(message.textContent,/Não foi possível/);
  await retry.onclick();
  assert.equal(f.calls(),3);
  video.dispatch('loadedmetadata');
  assert.equal(retry.hidden,true);
  assert.equal(message.textContent,'');
});

test('abandoned preview does not assign an asynchronously refreshed URL',async()=>{
  let resolveRefresh;
  const f=harness(async n=>n===2?new Promise(resolve=>{resolveRefresh=resolve}):asset(n));
  await f.open('first');
  const stale=f.root.find(e=>e.tag==='video');
  stale.dispatch('error');
  await f.open('second');
  const video=f.root.find(e=>e.tag==='video');
  resolveRefresh(asset(2));await tick();
  assert.notEqual(stale,video);
  assert.equal(new URL(stale.src).searchParams.get('token'),'1');
  assert.equal(new URL(video.src).searchParams.get('token'),'3');
});

test('only an explicit click on a current MP4 link triggers the optional download signal',async()=>{
  let observed=0;
  const f=harness(async n=>asset(n),()=>observed++);
  await f.open('test-output');
  assert.equal(observed,0);
  const download=f.root.find(e=>e.textContent==='Baixar MP4');
  await download.onclick({preventDefault(){throw Error("fresh link");}});
  assert.equal(observed,1);
});
