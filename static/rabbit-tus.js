"use strict";
const RabbitTus=(()=>{
  const CHUNK=6*1024*1024, VERSION="1.0.0", KEY="rabbit_tus_v1_";
  const hex=arr=>Array.from(new Uint8Array(arr),b=>b.toString(16).padStart(2,"0")).join("");
  async function fingerprint(file,progress=()=>{}){
    const digests=new Uint8Array(Math.ceil(file.size/CHUNK)*32);
    for(let i=0;i<digests.length/32;i++){
      const bytes=await file.slice(i*CHUNK,Math.min(file.size,(i+1)*CHUNK)).arrayBuffer();
      digests.set(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),i*32);
      progress(Math.min(file.size,(i+1)*CHUNK),file.size);
    }
    return hex(await crypto.subtle.digest("SHA-256",digests));
  }
  const range=(value,max)=>{
    if(typeof value!=="string"||!/^(0|[1-9]\d*)$/.test(value))throw Error("Resposta de retomada inválida.");
    const n=Number(value);
    if(!Number.isSafeInteger(n)||n<0||n>max)throw Error("Posição de retomada inválida.");
    return n;
  };
  function confirmedURL(value,endpoint){
    const out=new URL(value,endpoint);
    if(out.origin!==endpoint.origin||out.username||out.password||out.search||out.hash
      ||!out.pathname.startsWith(endpoint.pathname+"/")||out.pathname.length<=endpoint.pathname.length+1)
      throw Error("Destino do armazenamento não autorizado.");
    return out;
  }
  function discard(draft){try{localStorage.removeItem(KEY+draft.id);}catch(_){}}
  class Expired extends Error{}
  async function send({draft,file,provider,auth,progress=()=>{}}){
    const r=draft.resumable;
    const trusted=new URL(provider), endpoint=new URL(r.endpoint,location.origin);
    const directHost=trusted.hostname.replace(/\.supabase\.co$/,".storage.supabase.co");
    const loopback=location.origin===endpoint.origin&&["127.0.0.1","localhost"].includes(endpoint.hostname);
    if((!loopback&&(endpoint.protocol!=="https:"||endpoint.hostname!==directHost||!trusted.hostname.endsWith(".supabase.co")||endpoint.port))||
       endpoint.username||endpoint.password||endpoint.search||endpoint.hash||endpoint.pathname!=="/storage/v1/upload/resumable"||
       r.bucket!=="rabbit-large-video-v1"||!r.key.endsWith("/"+draft.id+"/source-tus-v1.mp4"))
      throw Error("Armazenamento privado não reconhecido.");
    const key=KEY+draft.id;
    let saved=null;
    try{saved=JSON.parse(localStorage.getItem(key)||"null");}catch(_){}
    const headers={"Tus-Resumable":VERSION,...auth()};
    let url,offset=0;
    if(saved?.hash===r.fingerprint&&saved.size===file.size&&saved.url){
      url=confirmedURL(saved.url,endpoint);
      const head=await fetch(url,{method:"HEAD",cache:"no-store",redirect:"error",headers});
      if(head.status===404||head.status===410){discard(draft);throw new Expired("A sessão de envio expirou. Confira se o projeto já foi recebido antes de tentar de novo.");}
      if(!head.ok)throw Error("Não foi possível retomar. Entre na mesma conta e tente novamente.");
      if(range(head.headers.get("Upload-Length"),file.size)!==file.size)throw Error("O armazenamento não tem o mesmo tamanho do arquivo.");
      offset=range(head.headers.get("Upload-Offset"),file.size);
    }else{
      const meta={bucketName:r.bucket,objectName:r.key,contentType:"video/mp4",cacheControl:"0"};
      const response=await fetch(endpoint,{method:"POST",redirect:"error",headers:{...headers,
        "Upload-Length":String(file.size),"Upload-Metadata":Object.entries(meta).map(([k,v])=>k+" "+btoa(v)).join(",")}});
      if(!response.ok)throw Error(response.status===413?"O armazenamento ainda não aceita esse tamanho no piloto.":"Não foi possível abrir o envio privado.");
      const next=response.headers.get("Location");if(!next)throw Error("O armazenamento não devolveu a sessão de envio.");
      url=confirmedURL(next,endpoint);
      try{localStorage.setItem(key,JSON.stringify({hash:r.fingerprint,size:file.size,url:url.href}));}catch(_){}
    }
    progress(offset,file.size);
    while(offset<file.size){
      const end=Math.min(offset+CHUNK,file.size);
      const response=await fetch(url,{method:"PATCH",redirect:"error",headers:{...headers,
         "Content-Type":"application/offset+octet-stream","Upload-Offset":String(offset)},body:file.slice(offset,end)});
      if(response.status===404||response.status===410){discard(draft);throw new Expired("O envio precisará ser retomado. Seu projeto não será cobrado por isso.");}
      if(!response.ok)throw Error("Envio interrompido. Tente de novo com o mesmo arquivo; as partes já recebidas serão preservadas.");
      const next=range(response.headers.get("Upload-Offset"),file.size);
      if(next!==end)throw Error("Progresso não confirmado. Tente retomar antes de continuar.");
      offset=next;progress(offset,file.size);
    }
  }
  return {CHUNK,fingerprint,send,discard,Expired};
})();
if(typeof module!=="undefined")module.exports=RabbitTus;
