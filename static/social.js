const ClipSocial=(()=>{
  const el=id=>document.getElementById(id), names={youtube:"YouTube",instagram:"Instagram",tiktok:"TikTok"};
  const states={queued:"Agendado",sending:"Confirmando envio",submitted:"Aguardando a rede",completed:"Publicado",
    failed:"Falha no envio",cancelled:"Cancelado",needs_creator:"Finalize no TikTok",verify_account:"Confira na conta de destino",unconfirmed:"Envio sem confirmação. Confira a conta antes de publicar de novo."};
  let saved=null,profiles=[],timer,privatePilot=false;
  const data=(method,body)=>({method,headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
  const message=text=>{el("social-message").textContent=text};
  const send=(url,opts)=>Rabbit.request("/api/social/"+url,opts);
  function namesFor(c){return c.networks.map(n=>names[n]+" · "+c.accounts[n].label).join(", ")}
  function picked(){return !privatePilot&&el("auto-post").checked && saved?saved.id:null}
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
    const result=await send("connection");saved=result.connection;privatePilot=result.private_pilot===true;
    el("social-connection").textContent=saved?namesFor(saved):"Nenhuma rede conectada.";
    el("auto-post-field").hidden=!saved||privatePilot;el("auto-post").checked=false;
    el("social-destination").textContent=saved?namesFor(saved):"";
    el("disconnect-social").hidden=!saved;
    const fixture=el("social-private-fixture");
    if(fixture)fixture.hidden=!privatePilot;
    const managed=result.managed_youtube_pilot===true, managedButton=el("social-qa-connect");
    if(managedButton)managedButton.hidden=!managed||Boolean(saved);
    const custom=el("social-connection-custom");
    if(custom)custom.hidden=managed;
  }
  async function queue(){
    clearTimeout(timer);
    const result=await send("posts"),root=el("social-posts");root.replaceChildren();
    for(const item of result.posts){
      const row=document.createElement("div");row.className="list-item";
      let text=names[item.network]+" · "+states[item.status]+" · "+item.output_id.slice(0,8);
      if(item.status==="queued")text+=" · "+new Date(item.next_check).toLocaleString("pt-BR",{timeZoneName:"short"});
      if(["submitted","sending"].includes(item.status))text+=" · Consultando o envio original, sem reenviar o vídeo.";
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
    const fixture=el("social-private-fixture");
    if(fixture)fixture.onclick=async()=>{
      fixture.disabled=true;
      try{
        await send("private-pilot/fixture",{method:"POST"});
        await Rabbit.refreshStudio();
        message("Corte de teste em Cortes disponíveis. Nenhuma rede recebeu o vídeo.");
      }catch(e){message(e.message)}finally{fixture.disabled=false;}
    };
    const managedButton=el("social-qa-connect");
    if(managedButton)managedButton.onclick=async()=>{
      managedButton.disabled=true;
      try{await send("private-pilot/youtube-connection",{method:"POST"});await refresh();message("Canal vinculado para o teste privado.")}
      catch(e){message(e.message)}finally{managedButton.disabled=false}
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
  function testPrivate(output,body){
    if(!saved||Number(output.duration_seconds)>60)return;
    const routes=[["tiktok_inbox","tiktok","Enviar para finalizar no TikTok"],
      ["youtube_private","youtube","Enviar ao YouTube como privado"]].filter(([,network])=>saved.networks.includes(network));
    if(!routes.length)return;
    const form=document.createElement("form"),label=document.createElement("label"),select=document.createElement("select");
    const check=document.createElement("input"),confirm=document.createElement("label");
    const status=document.createElement("p"),submit=document.createElement("button"),snapshot=saved;
    select.add(new Option("Escolha a conta e o modo", ""));
    select.required=true;
    for(const [mode,network,title] of routes)select.add(new Option(title+" · "+snapshot.accounts[network].label, mode));
    label.append("Destino do teste privado ",select);
    check.type="checkbox";check.required=true;
    confirm.className="studio-check";confirm.append(check," Autorizo enviar este corte para esta conta.");
    select.onchange=()=>{check.checked=false;};
    submit.type="submit";submit.className="btn ghost sm";submit.textContent="Enviar teste privado";
    status.setAttribute("role","status");form.append(label,confirm,submit,status);
    form.onsubmit=async e=>{
      e.preventDefault();
      const mode=select.value, route=routes.find(r=>r[0]===mode);
      if(!route||!check.checked||saved?.id!==snapshot.id)return;
      submit.disabled=true;select.disabled=true;check.disabled=true;
      try{
        await send("private-pilot",data("POST",{output_id:output.id,connection_id:snapshot.id,
          mode,account:snapshot.accounts[route[1]].id,consent:true}));
        status.textContent="Teste na fila. Acompanhe em Minhas redes.";await queue();
      }catch(err){status.textContent=err.message;submit.disabled=false;select.disabled=false;check.disabled=false;}
    };
    body.append(form);
  }
  function schedule(output,body){
    if(!saved)return;
    if(privatePilot){testPrivate(output,body);return;}
    const form=document.createElement("form"),label=document.createElement("label"),input=document.createElement("input");
    const submit=document.createElement("button"),status=document.createElement("p"),visibility=document.createElement("p"),when=document.createElement("p");
    const authorize=document.createElement("label"),consent=document.createElement("input"),snapshot=saved;
    const tz=Intl.DateTimeFormat().resolvedOptions().timeZone;
    input.type="datetime-local";label.textContent="Agendar para (deixe vazio para publicar agora)";label.append(input);
    submit.type="submit";submit.className="btn ghost sm";submit.textContent="Autorizar publicação";
    visibility.textContent="Visibilidade: regras da conta conectada. YouTube e Instagram podem publicar em público.";
    consent.type="checkbox";consent.required=true;authorize.className="studio-check";
    authorize.append(consent," Autorizo publicar este corte nas contas acima.");
    const sync=()=>{consent.checked=false;
      const date=input.value?new Date(input.value):null;
      when.textContent=(date&&Number.isFinite(date.getTime())?date.toLocaleString("pt-BR",{timeZoneName:"short"}):"Publicar após entrar na fila")+" · Fuso: "+tz;
    };
    input.addEventListener("input",sync);sync();
    status.setAttribute("role","status");
    form.append(label,document.createTextNode("Destino: "+namesFor(snapshot)),visibility,when,authorize,submit,status);
    form.onsubmit=async e=>{e.preventDefault();if(!consent.checked||saved?.id!==snapshot.id)return;submit.disabled=true;
      try{await send("posts",data("POST",{output_id:output.id,connection_id:snapshot.id,at:input.value?new Date(input.value).toISOString():null}));
        status.textContent="Envio na fila. Acompanhe em Publicação.";await queue()}
      catch(err){status.textContent=err.message;submit.disabled=false}
    };body.append(form);
  }
  return {setup,picked,schedule,allowRevoke};
})();
