const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const path = require('node:path');
const read = p => fs.readFileSync(path.join(__dirname,'..',p),'utf8');
const html = read('static/index.html');
const demo = html.match(/<dialog id="demo"[\s\S]*?<\/dialog>/)[0];
const link = demo.match(/href="([^"]+)" data-close-demo>Testar com meu vídeo<\/a>/)[1].replaceAll('&amp;','&');

function node() {
  return {hidden: false, dataset: {}, classList: {toggle() {}}, firstChild: {}, value: '',
    setAttribute() {}, removeAttribute() {}, addEventListener() {}, focus() {},
    showModal() {this.open = true;}, open: false};
}

async function landing({session, welcome=10, configError=false, authError=false, entry=link}={}) {
  const ids = ['auth-form','login-card','auth-email','auth-password','auth-submit','google-login',
    'tab-login','tab-signup','forgot-password','back-to-login','auth-close','auth-title',
    'auth-description','auth-trial-note','auth-methods','auth-password-field','auth-message',
    'header-login','hero-trial','hero-packages','welcome-offer'];
  const nodes = Object.fromEntries(ids.map(id=>[id,node()]));
  const storage=new Map([['rabbit_partner_coupon',JSON.stringify({code:'RIVN30',at:Date.now()})]]);
  if(session) storage.set('rabbit_session',JSON.stringify({access_token:'fixture'}));
  const destinations=[], fetched=[];
  const document={getElementById:id=>nodes[id]??null,addEventListener(){},documentElement:{dataset:{}},querySelectorAll:()=>[]};
  const sessionStorage={getItem:k=>storage.get(k)??null,setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)};
  const location={search:new URL(entry,'https://example.test').search,origin:'https://example.test',
    assign:x=>destinations.push(x),replace:x=>destinations.push(x)};
  const fetch=async url=>{
    fetched.push(url);
    if(url==='/api/config')return {ok:!configError,json:async()=>({supabase_url:'https://auth.example.test',supabase_publishable_key:'fixture',welcome_minutes:welcome})};
    if(url==='/api/plans')return {ok:true,json:async()=>({plans:[]})};
    if(url==='https://auth.example.test/auth/v1/signup'||url==='https://auth.example.test/auth/v1/token?grant_type=password')
      return {ok:!authError,json:async()=>authError?{msg:'Autenticação indisponível'}:{access_token:'fixture'}};
    assert.fail('Unexpected fetch: '+url);
  };
  const ctx=vm.createContext({document,location,sessionStorage,URL,URLSearchParams,fetch,Date});
  vm.runInContext(read('static/app.js'),ctx);
  await vm.runInContext('Rabbit.initLanding()',ctx);
  return {nodes,storage,destinations,fetched};
}

test('demo keeps its explicit plans link and closes before directing users to first cut',()=>{
  assert.equal(link,'/?auth=signup&entry=primeiro-corte');
  assert.match(demo,/href="#planos" data-close-demo>Ver pacotes/);
  assert.match(read('static/fusao.js'),/\[data-close-demo\].*\.onclick=\(\)=>demo\.close\(\)/);
});

test('signed out demo leads to signup, shows the live trial only when enabled, and signup leads to upload',async()=>{
  const x=await landing();
  assert.equal(x.nodes['login-card'].open,true);
  assert.equal(x.nodes['auth-title'].textContent,'Crie sua conta');
  assert.equal(x.nodes['auth-trial-note'].hidden,false);
  assert.deepEqual(x.destinations,[]);
  x.nodes['auth-email'].value='fixture@example.test';
  x.nodes['auth-password'].value='fixture';
  await x.nodes['auth-form'].onsubmit({preventDefault(){}});
  assert.deepEqual(x.destinations,['/studio#project-form']);
  assert.equal(JSON.parse(x.storage.get('rabbit_partner_coupon')).code,'RIVN30');
  assert.ok(x.fetched.every(url=>!url.includes('checkout')));
});

test('already-authenticated demo goes to upload, not another signup or a checkout',async()=>{
  const x=await landing({session:true});
  assert.equal(x.nodes['login-card'].open,false);
  assert.deepEqual(x.destinations,['/studio#project-form']);
  assert.deepEqual(x.fetched,[]);
  assert.equal(JSON.parse(x.storage.get('rabbit_partner_coupon')).code,'RIVN30');
});

test('unavailable offer and failed config never show the welcome note or redirect',async()=>{
  for(const option of [{welcome:0},{configError:true}]){
    const x=await landing(option);
    assert.equal(x.nodes['login-card'].open,true);
    assert.equal(x.nodes['auth-trial-note'].hidden,true);
    assert.deepEqual(x.destinations,[]);
  }
});

test('auth failure remains on the dialog; existing login still reaches upload',async()=>{
  const bad=await landing({authError:true});
  await bad.nodes['auth-form'].onsubmit({preventDefault(){}});
  assert.equal(bad.nodes['login-card'].open,true);
  assert.match(bad.nodes['auth-message'].textContent,/indisponível/);
  assert.deepEqual(bad.destinations,[]);
  const x=await landing();
  x.nodes['tab-login'].onclick();
  await x.nodes['auth-form'].onsubmit({preventDefault(){}});
  assert.deepEqual(x.destinations,['/studio#project-form']);
});

test('checkout route still opens login instead of upload when signed out',async()=>{
  const x=await landing({entry:'/?auth=login&entry=oneoff'});
  assert.equal(x.nodes['auth-title'].textContent,'Entre na sua conta');
  await x.nodes['auth-form'].onsubmit({preventDefault(){}});
  assert.deepEqual(x.destinations,['/dashboard#oneoff-checkout']);
});
