const ClipSocial=(()=>{
  const el=id=>document.getElementById(id), names={youtube:"YouTube",instagram:"Instagram",tiktok:"TikTok"};
  const states={queued:"Agendado",sending:"Enviando",submitted:"Aguardando a rede",completed:"Publicado",
    failed:"Falha no envio",cancelled:"Cancelado",unconfirmed:"Confira o resultado no Upload-Post"};
  let saved=null,profiles=[],timer;
  const data=(method,body)=>({method,headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
  const message=text=>{el("social-message").textContent=text};
  const send=(url,opts)=>Rabbit.request("/api/social/"+url,opts);
  function namesFor(c){return c.networks.map(n=>names[n]+" · "+c.accounts[n].label).join(", ")}
  function picked(){return el("auto-post").checked && saved?saved.id:null}
  function configureChoices(){
    const choice=profiles.find(p=>p.profile===el("social-profile").value);
    const list=el("social-networks");list.replaceChildren();
    for(const [network,account] of Object.entries(choice?.accounts||{})){
      const label=document.createElement("label"),input=document.createElement("input");
      input.type="checkbox";input.value=network;label.className="studio-check";
      label.append(input, names[network]+" · "+(choice.labels?.[network]||account));list.append(label);
    }
  }
  async function refresh(){
    const result=await send("connection");saved=result.connection;
    el("social-connection").textContent=saved?namesFor(saved):"Nenhuma rede conectada.";
    el("auto-post-field").hidden=!saved;el("auto-post").checked=false;
    el("social-destination").textContent=saved?namesFor(saved):"";
    el("disconnect-social").hidden=!saved;
  }
  async function queue(){
    clearTimeout(timer);
    const result=await send("posts"),root=el("social-posts");root.replaceChildren();
    for(const item of result.posts){
      const row=document.createElement("div");row.className="list-item";
      let text=names[item.network]+" · "+states[item.status]+" · "+item.output_id.slice(0,8);
      if(item.status==="queued")text+=" · "+new Date(item.next_check).toLocaleString("pt-BR");
      row.append(text);
      if(item.status==="queued")row.append(ClipStudio.button("Cancelar",async()=>{
        try{await send("posts/"+item.id,{method:"DELETE"});await queue()}catch(e){message(e.message)}}));
      root.append(row);
    }
    if(!result.posts.length)root.textContent="Nenhuma publicação solicitada.";
    if(result.posts.some(p=>["queued","submitted","sending"].includes(p.status)))timer=setTimeout(()=>queue().catch(e=>message(e.message)),30000);
  }
  async function setup(){
    el("social-settings").hidden=false;
    el("social-discover").onclick=async()=>{
      const key=el("social-key");const btn=el("social-discover");btn.disabled=true;
      el("social-choose").hidden=true;
      try{
        profiles=(await send("profiles",data("POST",{key:key.value.trim()}))).profiles;
        const select=el("social-profile");select.replaceChildren();
        for(const p of profiles)select.add(new Option(p.profile,p.profile));
        configureChoices();el("social-choose").hidden=!profiles.length;
        message(profiles.length?"Selecione as contas que poderão receber seus cortes.":"Conecte pelo menos uma rede no Upload-Post e busque os perfis novamente.");
      }catch(e){message(e.message)}finally{btn.disabled=false}
    };
    el("social-profile").onchange=configureChoices;
    el("social-key").oninput=()=>{el("social-choose").hidden=true};
    el("social-save").onclick=async()=>{
      const networks=Array.from(el("social-networks").querySelectorAll("input:checked"),x=>x.value);
      if(!networks.length){message("Escolha pelo menos uma rede.");return}
      const btn=el("social-save");btn.disabled=true;
      try{
        await send("connection",data("PUT",{key:el("social-key").value.trim(),profile:el("social-profile").value,networks}));
        el("social-key").value="";el("social-choose").hidden=true;await refresh();await queue();
        message("Conexão salva. Você escolhe em cada projeto se deseja publicar.");
      }catch(e){message(e.message)}finally{btn.disabled=false}
    };
    el("disconnect-social").onclick=async()=>{
      try{await send("connection",{method:"DELETE"});await refresh();await queue();message("Conexão removida. Os envios que ainda estavam na fila foram cancelados.")}
      catch(e){message(e.message)}
    };
    el("social-refresh").onclick=()=>queue().catch(e=>message(e.message));
    window.addEventListener("pagehide",()=>clearTimeout(timer),{once:true});
    try{await refresh();await queue()}catch(e){message(e.message)}
  }
  function allowRevoke(){
    const btn=el("revoke-expired");
    btn.hidden=false;
    btn.onclick=async()=>{btn.disabled=true;
      try{await send("connection",{method:"DELETE"});btn.textContent="Conexão removida"}
      catch(e){btn.textContent=e.message;btn.disabled=false}};
  }
  function schedule(output,body){
    if(!saved)return;
    const form=document.createElement("form"),label=document.createElement("label"),input=document.createElement("input");
    const submit=document.createElement("button"),status=document.createElement("p");
    input.type="datetime-local";label.textContent="Agendar para (deixe vazio para publicar agora)";label.append(input);
    submit.type="submit";submit.className="btn ghost sm";submit.textContent="Autorizar publicação";
    status.setAttribute("role","status");form.append(label,document.createTextNode("Destino: "+namesFor(saved)),submit,status);
    const snapshot=saved.id;
    form.onsubmit=async e=>{e.preventDefault();submit.disabled=true;
      try{await send("posts",data("POST",{output_id:output.id,connection_id:snapshot,at:input.value?new Date(input.value).toISOString():null}));
        status.textContent="Envio na fila. Acompanhe em Minhas redes.";await queue()}
      catch(err){status.textContent=err.message;submit.disabled=false}
    };body.append(form);
  }
  return {setup,picked,schedule,allowRevoke};
})();
