const {test}=require("node:test");
const assert=require("node:assert/strict");
const {readFileSync}=require("node:fs");
const {runInNewContext}=require("node:vm");
const src=readFileSync("static/app.js","utf8")+"\nRabbit;";
function harness({search="",referrer="",saved=new Map(),optout={}}={}){
 const sent=[];
 const Rabbit=runInNewContext(src,{
  URL,URLSearchParams,location:{origin:"https://app.rabbitdesign.com.br",search},
  document:{referrer,addEventListener(){}},navigator:{sendBeacon:(url,body)=>{sent.push([url,body]);return true;},...optout},
  sessionStorage:{getItem:k=>saved.get(k)||null,setItem:(k,v)=>saved.set(k,v),removeItem:k=>saved.delete(k)}
 });
 return {Rabbit,sent,saved};
}
test("only coarse campaign and event persist across internal navigation; fresh direct entry resets",()=>{
 const a=harness({search:"?utm_source=tiktok&private=email@example.invalid"});
 a.Rabbit.trackFunnel("guide_view",{entry:true});
 a.Rabbit.trackFunnel("guide_cta");a.Rabbit.trackFunnel("guide_cta");
 assert.deepEqual(a.sent.map(x=>x[1]),["guide_view:tiktok","guide_cta:tiktok"]);
 assert.equal(a.saved.size,1);assert.doesNotMatch([...a.saved.values()].join(""),/private|email/);
 const b=harness({saved:a.saved,referrer:"https://app.rabbitdesign.com.br/primeiro-corte"});
 b.Rabbit.trackFunnel("auth_session");
 assert.deepEqual(b.sent.map(x=>x[1]),["auth_session:tiktok"]);
 const c=harness({saved:a.saved});
 c.Rabbit.trackFunnel("landing_view",{entry:true});
 assert.deepEqual(c.sent.map(x=>x[1]),["landing_view:none"]);
 assert.equal(c.saved.size,0);
});
test("GPC/DNT prevent sending and writing source state",()=>{
 for(const optout of [{globalPrivacyControl:true},{doNotTrack:"1"}]){
  const a=harness({search:"?utm_source=tiktok",optout});
  a.Rabbit.trackFunnel("landing_view",{entry:true});
  assert.deepEqual(a.sent,[]);assert.equal(a.saved.size,0);
 }
});

test("no-referrer makes an untagged public entry ambiguous; report unknown rather than reusing old campaign",()=>{
 const previous=harness({search:"?utm_source=tiktok"});
 previous.Rabbit.trackFunnel("landing_view",{entry:true});
 // Same-origin navigation under the application's no-referrer header is also indistinguishable from direct entry.
 const unknown=harness({saved:previous.saved,referrer:""});
 unknown.Rabbit.trackFunnel("guide_view",{entry:true});
 assert.deepEqual(unknown.sent.map(x=>x[1]),["guide_view:none"]);
 const later=harness({saved:previous.saved,referrer:""});
 later.Rabbit.trackFunnel("auth_session");
 assert.deepEqual(later.sent.map(x=>x[1]),["auth_session:none"]);
});
