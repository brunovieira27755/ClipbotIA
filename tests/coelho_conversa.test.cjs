const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const rootDir=require('node:path').join(__dirname,'..');
const read=p=>fs.readFileSync(require('node:path').join(rootDir,p),'utf8');
function boot({starter=true,trialOn=true,reduce=true,params="",otherOpen=false,storage=new Map(),canPersist=true}={}){
  const makeStore=m=>({getItem:k=>m.get(k),setItem(k,v){m.set(k,v)},removeItem:k=>m.delete(k)});
  const item=(o={})=>({children:[],hidden:false,disabled:false,textContent:'',addEventListener(k,f){this[k+'Fn']=f},replaceChildren(){this.children=[]},
    append(x){this.children.push(x)},get firstElementChild(){return this.children[0]},focus(){this.focused=true},scrollIntoView(){},
    click(){this.clickFn?.()},...o});
  let popupShown=0,cancelled=0,trialClicks=0,recognized=starter,animations=0;
  const slots=Object.fromEntries(['.rp-back','.rp-answers','.rp-go','.rp-price','.rp-test','.rp-lead','.rp-head','.rp-story','.rp-question','.rp-buy','.rp-close','.rp-speech'].map(x=>[x,item()]));
  slots['.rp-speech'].animate=()=>animations++;
  const root={dataset:{},querySelector:k=>slots[k]};
  const dialog={open:false,showModal(){this.open=true;popupShown++},close(){this.open=false;cancelled++}};
  const card={querySelector:s=>item({textContent:s==='.rd-price'?'R$ 30,00':'60 minutos de vídeo de origem'}),closest:()=>null};
  const catalog={querySelector:()=>recognized?{closest:()=>card}:null};
  const trial=item({hidden:!trialOn,click(){assert.equal(dialog.open,false);trialClicks++}});
  const document={getElementById:id=>({'rd-papo':root,'rp-dialog':dialog,'rd-catalog':catalog,'hero-trial':trial})[id],
    querySelector:()=>otherOpen?{}:null,createElement:item};
  let observe;
  class MutationObserver{constructor(cb){observe=cb}observe(){}}
  vm.runInNewContext(read('static/coelho-conversa.js'),{document,window:{matchMedia:()=>({matches:reduce}),...(canPersist?{localStorage:makeStore(storage),sessionStorage:makeStore(new Map())}:{})},location:{search:params},URLSearchParams,MutationObserver});
  return {slot:k=>slots[k],trial,dialog,showCount:()=>popupShown,closeCount:()=>cancelled,trialCount:()=>trialClicks,animations:()=>animations,
    choose:i=>slots['.rp-answers'].children[i].click(),starter:value=>{recognized=value;observe()}};
}
test('abre na primeira visita, permite fechar e não reaparece no mesmo navegador',()=>{
  const storage=new Map(), x=boot({storage});
  assert.equal(x.showCount(),1);
  assert.match(x.slot('.rp-lead').textContent,/eu sou o Carlitto/);
  x.choose(0);
  assert.match(x.slot('.rp-head').textContent,/assunto/);
  assert.equal(x.slot('.rp-answers').firstElementChild.focused,true);
  x.choose(0);assert.match(x.slot('.rp-story').textContent,/aprovação e os ganhos variam/);
  x.slot('.rp-back').click();x.slot('.rp-back').click();x.choose(1);
  assert.match(x.slot('.rp-story').textContent,/autorização/);
  assert.equal(x.animations(),0);
  x.slot('.rp-close').click();assert.equal(x.dialog.open,false);
  assert.equal(boot({storage}).showCount(),0);
});
test('catálogo e teste grátis são condicionais; ação de teste roda após fechar',()=>{
  const x=boot({starter:false,trialOn:false,reduce:false});x.choose(2);
  assert.equal(x.slot('.rp-price').hidden,true);assert.equal(x.slot('.rp-go').textContent,'Ver pacotes →');
  assert.equal(x.slot('.rp-test').hidden,true);x.slot('.rp-test').click();assert.equal(x.trialCount(),0);
  x.starter(true);assert.equal(x.slot('.rp-price').hidden,false);assert.match(x.slot('.rp-price').textContent,/60 minutos/);
  x.starter(false);assert.equal(x.slot('.rp-price').hidden,true);
  x.trial.hidden=false;x.starter(true);assert.equal(x.slot('.rp-test').hidden,false);
  x.slot('.rp-test').click();assert.equal(x.trialCount(),1);
});
test('HTML mantém link de planos, ordem de scripts e diálogo nomeado',()=>{
  const html=read('static/index.html');
  assert.match(html,/<strong id="rp-title">Carlitto<\/strong>/);
  assert.match(html,/<dialog id="rp-dialog" aria-labelledby="rp-title">/);
  assert.match(html,/<a class="rp-go" href="#planos">/);
  assert.ok(html.indexOf('/static/app.js')<html.indexOf('/static/coelho-conversa.js'));
  assert.ok(html.indexOf('id="rp-dialog"')<html.indexOf('id="como-funciona"'));
  assert.doesNotMatch(html,/id="rp-open"|Conversar com o coelho/);
  assert.doesNotMatch(read('static/coelho-conversa.js'),/fetch\(|autoplay/);
});

test('não interrompe login, checkout ou outro diálogo; não consome a primeira visita',()=>{
  const storage=new Map();
  for(const params of ["?auth=signup&entry=teste","?pacote=starter","?order_nsu=fixture"])
    assert.equal(boot({params,storage}).showCount(),0);
  assert.equal(boot({otherOpen:true,storage}).showCount(),0);
  assert.equal(boot({canPersist:false,storage}).showCount(),0);
  assert.equal(boot({params:"?cupom=RIVN30",storage}).showCount(),1);
});
