const test=require('node:test');const assert=require('node:assert/strict');const fs=require('fs'),vm=require('vm');
test('Studio sends 2 GB direct in 63 parts; retry is resumable and omits account credentials',async()=>{
  const nodes={};const names=['plan-grid','upload-note','project-form','project-file','project-title','studio-status','studio-projects','studio-jobs','studio-outputs','upload-btn','upload-message','discard-large-draft'];
  const el=tag=>({tag,dataset:{},children:[],append(...items){this.children.push(...items)},replaceChildren(){this.children=[]},reset(){}});
  for(const id of names)nodes[id]=el(id);nodes['project-title'].value='Vídeo de teste';
  const endpoint='https://bucket.storageapi.dev';const key='media-v2/videos-originais/fixture/project/source-railway-multipart-v3.mp4';const max=2_000_000_000;const part=32_000_000;
  const file={name:'sintetico.mp4',type:'video/mp4',size:max,slice(from,to){return {size:to-from,arrayBuffer:async()=>new ArrayBuffer(1)}}};
  const limits={min_bytes:1024,max_bytes:max,resumable_large:true,large_after:200_000_000};
  const hits=[],stored=new Set();let failAt=3,projectPosts=0,finalized=0;
  const response=(data,ok=true,status=200)=>({ok,status,json:async()=>data});
  const context=vm.createContext({URL,URLSearchParams,Uint8Array,ArrayBuffer,Set,Math,crypto:{subtle:{digest:async()=>new ArrayBuffer(32)}},location:{search:''},document:{addEventListener(){},getElementById:id=>nodes[id],createElement:el,querySelector:()=>el('label')},sessionStorage:{getItem:key=>key==='rabbit_session'?'{"access_token":"fixture-account-only"}':null},fetch:async(url,opt={})=>{
    const u=String(url);
    if(u==='/api/config')return response({supabase_url:'https://example.invalid',supabase_publishable_key:'fixture-public'});
    if(u==='/api/plans')return response({});if(u==='/api/projects/upload-limits')return response(limits);if(u==='/api/me')return response({subscription_active:true});
    if(u==='/api/jobs')return response({jobs:[]});if(u==='/api/outputs')return response({outputs:[]});
    if(u==='/api/projects'&&!opt.method)return response({projects:[],upload_limits:limits,worker_online:true});
    if(u==='/api/projects'&&opt.method==='POST'){projectPosts++;const d=JSON.parse(opt.body);assert.equal(d.source_size_bytes,max);assert.equal(d.source_fingerprint.length,64);return response({...limits,id:'fixture',status:'draft',resumable:{mode:'railway-direct-v3',endpoint,key,fingerprint:d.source_fingerprint}})}
    if(u==='/api/projects/fixture/multipart')return response({received:[...stored],part_bytes:part});
    if(u==='/api/projects/fixture/multipart/sign'){const n=JSON.parse(opt.body).part;return response({url:`${endpoint}/${key}?n=${n}`,part:n,bytes:Math.min(part,max-(n-1)*part)})}
    if(u.startsWith(endpoint)){const n=Number(new URL(u).searchParams.get('n'));assert.equal(opt.method,'PUT');assert.equal(opt.credentials,'omit');assert.equal(opt.redirect,'error');assert.equal(opt.referrerPolicy,'no-referrer');assert.equal(opt.headers,undefined);assert.equal(opt.body.size,Math.min(part,max-(n-1)*part));hits.push(n);if(n===failAt){failAt=0;return response({},false,503)}stored.add(n);return response({})}
    if(u==='/api/projects/fixture/multipart/finish'){assert.equal(stored.size,63);return response({assembled:true})}
    if(u==='/api/projects/fixture/upload-complete'){finalized++;return response({})}
    throw Error('Unexpected URL '+u);
  }});
  await vm.runInContext(fs.readFileSync('static/app.js','utf8')+'\nRabbit.initStudio();',context);
  nodes['project-file'].files=[{...file,size:max+1}];await nodes['project-form'].onsubmit({preventDefault(){}});assert.equal(projectPosts,0);
  nodes['project-file'].files=[file];await nodes['project-form'].onsubmit({preventDefault(){}});assert.deepEqual(hits,[1,2,3]);assert.equal(finalized,0);
  await nodes['project-form'].onsubmit({preventDefault(){}});assert.equal(projectPosts,1);assert.equal(finalized,1);assert.deepEqual(hits,[1,2,3,...Array.from({length:61},(_,i)=>i+3)]);assert.equal(stored.size,63);
});
