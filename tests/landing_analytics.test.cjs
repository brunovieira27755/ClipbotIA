const {test}=require("node:test");
const assert=require("node:assert/strict");
const {readFileSync}=require("node:fs");
const vm=require("node:vm");
const text=readFileSync("static/landing-analytics.js","utf8");
const key="rabbit_clarity_consent_v1",project="zu4dmz4jg4";
function fixture({previous=null,session=false,hash="",gpc=false,open=false}={}){
 const nodes=Object.fromEntries(["cookie-analytics","cookie-preferences","cookie-allow","cookie-decline","login-card"].map(id=>[id,{hidden:true,focus(){}}]));
 nodes["login-card"].open=open;
 const documentElement={dataset:{}},scripts=[],listeners={},store=new Map();
 if(previous)store.set(key,JSON.stringify({value:previous,at:Date.now(),project}));
 const document={documentElement,currentScript:{dataset:{project}},getElementById:id=>nodes[id],
   createElement:()=>({}),head:{append(x){scripts.push(x);}},cookie:""};
 let reloads=0;
 const location={pathname:"/",hash,reload(){reloads++;}};
 const window={addEventListener(event,handler){listeners[event]=handler;}};
 vm.runInNewContext(text,{document,window,location,navigator:{globalPrivacyControl:gpc},sessionStorage:{getItem(k){return session&&k==="rabbit_session"?"fixture":null;}},
 localStorage:{getItem:k=>store.get(k)||null,setItem:(k,v)=>store.set(k,v)}});
 return {scripts,nodes,window,store,root:documentElement,location,listeners,reloads:()=>reloads};
}
test("nothing goes to Microsoft until explicit consent; advertising storage stays denied",()=>{
 const f=fixture();
 assert.equal(f.nodes["cookie-analytics"].hidden,false);
 assert.equal(f.scripts.length,0);
 assert.equal(f.window.clarity,undefined);
 f.nodes["cookie-allow"].onclick();
 assert.equal(f.scripts.length,1);
 assert.equal(f.scripts[0].src,"https://www.clarity.ms/tag/"+project);
 assert.equal(f.window.clarity.q[0][0],"consentv2");
 assert.equal(f.window.clarity.q[0][1].analytics_Storage,"granted");
 assert.equal(f.window.clarity.q[0][1].ad_Storage,"denied");
 assert.equal(f.root.dataset.rabbitClarity,"active");
});
test("reject and revoke: initially no request, later deny analytics and unload current document",()=>{
 const f=fixture();f.nodes["cookie-decline"].onclick();
 assert.equal(f.scripts.length,0);
 assert.equal(JSON.parse(f.store.get(key)).value,"denied");
 assert.equal(fixture({previous:"denied"}).scripts.length,0);
 const later=fixture({previous:"granted"});
 later.nodes["cookie-preferences"].onclick();later.nodes["cookie-decline"].onclick();
 assert.equal(later.window.clarity.q.at(-1)[1].analytics_Storage,"denied");
 assert.equal(later.reloads(),1);
});
test("stored grant does not start on active account, open login, unknown URL fragment, or GPC",()=>{
 for(const opts of [{session:true},{open:true},{hash:"#access_token=fixture"},{gpc:true}]){
   const f=fixture({previous:"granted",...opts});
   assert.equal(f.scripts.length,0);
 }
});
test("revoking in another tab unloads previously allowed page",()=>{
 const f=fixture({previous:"granted"});
 f.store.set(key,JSON.stringify({project,value:"denied",at:Date.now()}));
 f.listeners.storage({key});
 assert.equal(f.reloads(),1);
});
