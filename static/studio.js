const ClipStudio = (() => {
  const el = id => document.getElementById(id);
  const layouts = {solo:"Smart Face", split:"Tela dividida", gameplay:"Smart Gameplay", screen:"Tela inteira",broll:"Imagem de apoio"};
  const states = {draft:"Envio pendente",uploaded:"Pronto para editar",queued:"Na fila",claimed:"Preparando",
    processing:"Em edição",awaiting_review:"Aguardando sua aprovação",completed:"Concluído",partial:"Parcial",failed:"Falhou",cancelled:"Cancelado"};
  const ratings = {narrative:"Narrativa",framing:"Enquadramento",audio:"Áudio",captions:"Legendas",quality:"Qualidade técnica",creativity:"Criatividade"};
  const fallback = {layout:"solo",webcam:"auto",focus:"auto",profile:"Principal",caption:"adaptive",instruction:"",normalize_audio:true,
    research:false,review_first:false,keep_whole:false,opening_title:false,manual_title:"",fixed_camera:false,export_profile:"standard",requested_clips:1,clip_duration_target:80};
  const controls = {layout:"project-layout",webcam:"webcam",focus:"focus",profile:"editor-profile",caption:"caption",instruction:"instruction",
    research:"research",review_first:"review-first",keep_whole:"keep-whole",opening_title:"opening-title",manual_title:"manual-title",fixed_camera:"fixed-camera",export_profile:"export-profile",
    normalize_audio:"normalize",requested_clips:"clip-count",clip_duration_target:"duration"};
  const soundtrackFields = {
    start_seconds:["soundtrack-start",0,89,0],
    end_seconds:["soundtrack-end",1,90,null],
    volume_percent:["soundtrack-volume",0,50,12],
    fade_in_seconds:["soundtrack-fade-in",0,5,0],
    fade_out_seconds:["soundtrack-fade-out",0,5,0]
  };
  function readSoundtrack(){
    if(!el("music")?.files?.length)return null;
    const settings={};
    for(const [key,[id,min,max,value]] of Object.entries(soundtrackFields)){
      const raw=el(id).value.trim();
      if(!raw && value===null){settings[key]=null;continue;}
      const number=Number(raw);
      if(!raw || !Number.isInteger(number) || number<min || number>max)throw Error("Confira os segundos e o volume nos ajustes da trilha.");
      settings[key]=number;
    }
    if(settings.end_seconds!==null && settings.end_seconds<=settings.start_seconds)
      throw Error("O fim da trilha precisa ser depois do início.");
    return settings;
  }
  function readSettings(){
    const values={};
    for(const [key,id] of Object.entries(controls)){
      const input=el(id), type=typeof fallback[key];
      values[key]=type==="boolean"?input.checked:type==="number"?Number(input.value):input.value.trim();
    }
    if(values.layout!=="solo")values.fixed_camera=false;
    const soundtrack=readSoundtrack();
    if(soundtrack)values.soundtrack=soundtrack;
    if(typeof ClipSocial!=="undefined")values.publication_connection=ClipSocial.picked();
    return values;
  }
  function useSettings(saved){
    if(el("auto-post"))el("auto-post").checked=false;
    for(const [key,id] of Object.entries(controls)){
      const value=saved?.[key]??fallback[key];
      if(typeof value==="boolean")el(id).checked=value;
      else el(id).value=value;
    }
    for(const [key,[id,,,value]] of Object.entries(soundtrackFields)){
      el(id).value=saved?.soundtrack?.[key]??value??"";
    }
    el("project-layout").dispatchEvent(new Event("change"));
    el("keep-whole").dispatchEvent(new Event("change"));
    el("project-title").focus();
  }
  function button(text,action){
    const b=document.createElement("button");b.type="button";b.className="btn ghost sm";b.textContent=text;b.onclick=action;
    return b;
  }
  function node(tag,text){
    const n=document.createElement(tag);n.textContent=text;return n;
  }
  function downloadText(text,filename,type){
    const url=URL.createObjectURL(new Blob([text],{type}));
    const a=document.createElement("a");a.href=url;a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  function stamp(s){return Math.floor(s/60)+":"+String(Math.floor(s%60)).padStart(2,"0")}
  function setup(){
    const previews=[];
    function release(){for(const url of previews)URL.revokeObjectURL(url);previews.length=0}
    function preview(){
      release();
      const frame=el("studio-preview"),main=el("project-file").files[0];
      frame.replaceChildren();frame.hidden=!main;
      if(!main)return;
      const layout=el("project-layout").value;
      frame.dataset.layout=layout;
      const items=[[main,"video"]];
      if(layout==="split"){
        const lower=el("lower-file").files[0];
        if(lower)items.push([lower,lower.type.startsWith("image/")?"img":"video"]);
      }
      for(const [file,tag] of items){
        const media=document.createElement(tag),url=URL.createObjectURL(file);previews.push(url);
        if(tag==="video"){media.controls=true;media.preload="metadata";media.playsInline=true;media.muted=frame.childElementCount>0}
        else media.alt="Imagem inferior selecionada";
        media.src=url;frame.append(media);
      }
    }
    for(const id of ["project-file","lower-file","project-layout"])el(id).addEventListener("change",preview);
    const whole=el("keep-whole");
    const syncWhole=()=>{if(whole.checked)el("clip-count").value=1;
      el("clip-count").disabled=el("duration").disabled=whole.checked};
    whole.onchange=syncWhole;
    const music=el("music"), soundtrack=el("soundtrack-controls");
    const syncSoundtrack=()=>{soundtrack.disabled=soundtrack.hidden=!music.files.length};
    music.addEventListener("change",syncSoundtrack);syncSoundtrack();
    el("project-form").addEventListener("reset",()=>setTimeout(()=>{preview();syncWhole();syncSoundtrack()},0));
    window.addEventListener("pagehide",release);
  }
  let revision=0;
  async function openPlan(job,request,refresh){
    const turn=++revision,section=el("review-panel"),body=el("review-body");
    section.hidden=false;section.scrollIntoView({block:"start"});body.textContent="Carregando o plano…";
    try{
      const url="/api/jobs/"+job.id+"/plan",plan=await request(url);
      if(turn!==revision)return;
      body.replaceChildren(node("h3","Escolha os trechos para renderizar"));
      if(plan.candidates.some(clip=>clip.gpt_editorial_note?.direction_version===2)){
        body.append(node("p","Montagem contínua: a sugestão mantém a ordem da gravação. Esta revisão mostra o intervalo; o vídeo editado aparece após gerar o MP4."));
      }
      body.append(node("p","Opcional: ajuste o começo e o fim dentro de cada sugestão, deixando de 15 a 90 segundos. Os tempos são do vídeo original."));
      const choices=[];
      function bounds(value,min,max,labelText){
        const field=node("div","");field.className="field";
        const label=node("label",labelText+" ");
        const input=node("input","");
        input.type="number";input.inputMode="decimal";input.step="0.001";input.min=min;input.max=max;
        input.value=value;input.required=true;label.append(input);
        field.append(label);return [field,input];
      }
      for(const [index,clip] of plan.candidates.entries()){
        const label=node("label","");label.className="studio-check";const input=node("input","");
        input.type="checkbox";input.checked=true;
        label.append(input,stamp(clip.start)+"–"+stamp(clip.end)+" · "+clip.reason);
        body.append(label,node("p",clip.text));
        const direction=clip.gpt_editorial_note;
        if(direction?.direction_version===2&&typeof direction.promise==="string"&&direction.promise.trim()){
          body.append(node("p","O que este corte responde: "+direction.promise));
        }
        const min=Math.ceil(clip.start*1000-1e-6),max=Math.floor(clip.end*1000+1e-6);
        if(!Number.isSafeInteger(min)||!Number.isSafeInteger(max)||max-min<15000){
          choices.push({input,index});continue;
        }
        const options=node("details","");options.className="studio-options";
        options.append(node("summary","Ajustar início e fim do trecho "+(index+1)));
        const [startLabel,from]=bounds(min/1000,min/1000,(max-15000)/1000,"Início (segundos)");
        const [endLabel,to]=bounds(max/1000,(min+15000)/1000,max/1000,"Fim (segundos)");
        const reset=button("Voltar ao trecho sugerido",()=>{from.value=min/1000;to.value=max/1000;});
        const fields=node("div","");fields.className="studio-fields";fields.append(startLabel,endLabel);
        options.append(fields,reset);body.append(options);
        choices.push({input,index,from,to,min,max,options});
      }
      const status=node("p","");status.setAttribute("role","status");
      const apply=async (selected,trims)=>{ok.disabled=true;cancel.disabled=true;
        try{await request(url,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(trims?.length?{choices:selected,trims}:{choices:selected})});}
        catch(e){if(turn===revision){status.textContent=e.message;ok.disabled=false;cancel.disabled=false}return}
        if(turn===revision)body.replaceChildren(node("p",selected?"Trechos aprovados para renderização.":"Plano cancelado. Reserva liberada."));
        try{await refresh()}catch(_){/* Approval is already persisted; a refresh failure must not unlock it. */}
      };
      const ok=button("Aprovar e gerar MP4",()=>{
        const picked=choices.filter(c=>c.input.checked);
        if(!picked.length){status.textContent="Selecione pelo menos um trecho.";return}
        const trims=[];
        for(const row of picked){
          if(!row.from||(row.from.valueAsNumber===row.min/1000&&row.to.valueAsNumber===row.max/1000))continue;
          const start_ms=Math.round(row.from.valueAsNumber*1000),end_ms=Math.round(row.to.valueAsNumber*1000);
          if(!row.from.checkValidity()||!row.to.checkValidity()||!Number.isSafeInteger(start_ms)||!Number.isSafeInteger(end_ms)
              ||start_ms<row.min||end_ms>row.max||end_ms-start_ms<15000||end_ms-start_ms>90000){
            row.options.open=true;row.from.focus();
            status.textContent="Trecho "+(row.index+1)+": mantenha de 15 a 90 segundos dentro da sugestão.";return;
          }
          if(start_ms!==row.min||end_ms!==row.max)trims.push({index:row.index,start_ms,end_ms});
        }
        status.textContent="";apply(picked.map(c=>c.index),trims);
      });
      const cancel=button("Descartar plano e liberar minutos",()=>apply(null));body.append(ok,cancel,status);
    }catch(e){if(turn===revision)body.textContent=e.message}
  }
  // SRT edits stay in this rendition's browser view. The server report, source,
  // MP4, and any publication remain untouched; only the local sidecar is exported.
  function captionCues(srt) {
    if(typeof srt!=="string"||srt.length>=55000)return null; // reports at cap may be truncated
    const chunks=srt.replace(/^\uFEFF/,"").replace(/\r\n?/g,"\n").trim().split(/\n[ \t]*\n+/);
    const timing=/^(\d{2,}:\d{2}:\d{2},\d{3})[ \t]+-->[ \t]+(\d{2,}:\d{2}:\d{2},\d{3})$/;
    function millis(stamp){
      const [h,m,sec,ms]=stamp.split(/[:,]/).map(Number);
      const t=((h*60+m)*60+sec)*1000+ms;
      return m<60&&sec<60&&Number.isSafeInteger(t)?t:NaN;
    }
    const cues=[];
    for(const chunk of chunks){
      const [index,time,...lines]=chunk.split("\n");
      const match=timing.exec(time||"");
      const text=lines.join("\n").trim();
      if(index.trim()!==String(cues.length+1)||!match||!text||!(millis(match[2])>millis(match[1])))return null;
      cues.push({timing:time,original:text,text});
    }
    return cues;
  }
  function captionEditor(cues,clipName){
    const panel=node("details","");panel.className="studio-options caption-sidecar";
    const explanation=node("p","Corrija o texto e baixe um novo SRT com os mesmos tempos. As alterações ficam neste navegador enquanto o corte estiver aberto; não mudam o MP4, as legendas gravadas nele nem o conteúdo publicado.");
    const form=node("form",""),choice=node("select","");
    const choiceLabel=node("label","Trecho da legenda");choiceLabel.append(choice);
    for(let i=0;i<cues.length;i++)choice.add(new Option((i+1)+" · "+cues[i].timing,i));
    const edit=node("textarea","");edit.rows=4;edit.maxLength=2000;edit.value=cues[0].text;
    const editLabel=node("label","Texto do trecho");editLabel.append(edit);
    const feedback=node("p","");feedback.setAttribute("role","status");
    const actions=node("div","");actions.className="studio-actions";
    const prev=button("Anterior",()=>show(active-1)),next=button("Próximo",()=>show(active+1));
    const restore=button("Restaurar trecho",()=>{edit.value=cues[active].original;record();edit.focus()});
    const save=node("button","Baixar SRT corrigido");save.type="submit";save.className="btn primary sm";
    let active=0;
    function record(){
      cues[active].text=edit.value.replace(/\r/g,"").split("\n").map(line=>line.trim()).filter(Boolean).join("\n");
      feedback.textContent="";
    }
    function controls(){prev.disabled=active===0;next.disabled=active===cues.length-1}
    function show(index){
      if(index<0||index>=cues.length)return;
      record();active=index;choice.value=String(index);edit.value=cues[index].text;controls();
    }
    choice.onchange=()=>show(Number(choice.value));
    edit.oninput=record;controls();
    form.onsubmit=ev=>{
      ev.preventDefault();record();
      const empty=cues.findIndex(c=>!c.text);
      if(empty!==-1){show(empty);feedback.textContent="Preencha o texto deste trecho antes de baixar.";edit.focus();return;}
      const srt=cues.map((c,i)=>(i+1)+"\n"+c.timing+"\n"+c.text).join("\n\n")+"\n";
      downloadText(srt,clipName+"-legendas-corrigidas.srt","application/x-subrip");
      feedback.textContent="SRT corrigido preparado para download. O MP4 permanece igual.";
    };
    actions.append(prev,next,restore,save);
    form.append(choiceLabel,editLabel,actions,feedback);
    panel.append(node("summary","Corrigir texto das legendas (SRT)"),explanation,form);
    return panel;
  }
  async function openOutput(item,request){
    const turn=++revision, section=el("review-panel"),body=el("review-body");
    section.hidden=false;section.scrollIntoView({block:"start"});body.textContent="Abrindo o corte…";
    try{
      const base="/api/outputs/"+item.id;
      const [data,media]=await Promise.all([request(base+"/review"),request(base+"/download")]);
      if(turn!==revision)return;
      const report=data.editorial_report||{},title=report.title||"Corte";
      body.replaceChildren(node("h3",title));
      const video=document.createElement("video");video.controls=true;video.playsInline=true;
      video.preload="metadata";video.className="clip-player";
      const playbackNote=node("p","Carregando a prévia…");
      playbackNote.setAttribute("role","status");
      const retry=button("Recarregar prévia",()=>reconnect());
      retry.hidden=true;
      const tools=node("div","");tools.className="studio-actions";
      const link=node("a","Baixar MP4");link.className="btn primary sm";
      link.target="_blank";link.rel="noopener noreferrer";tools.append(link,retry);
      let freshAt=0,loading=false,autoRetry=false;
      function rememberDownload(asset){
        const target=new URL(asset.url);
        target.searchParams.set("download","corte-"+item.id+".mp4");
        link.href=target.href;
        // Refresh before the server signature expires; do not assume every response has a TTL.
        const ttl=Number(asset.expires_in)||180;
        freshAt=Date.now()+Math.max(1,ttl-Math.min(30,ttl/2))*1000;
      }
      async function freshMedia(){
        const asset=await request(base+"/download");
        if(turn!==revision)return null;
        rememberDownload(asset);
        return asset;
      }
      function showPlaybackError(){
        if(turn!==revision)return;
        playbackNote.textContent="Não foi possível carregar a prévia. Recarregue o player ou baixe o MP4.";
        retry.hidden=false;
      }
      async function reconnect(){
        if(turn!==revision||loading)return;
        loading=true;retry.hidden=true;playbackNote.textContent="Recarregando a prévia…";
        try{
          const asset=await freshMedia();
          if(asset)video.src=asset.url;
        }catch{showPlaybackError()}
        finally{loading=false}
      }
      video.addEventListener("loadedmetadata",()=>{
        if(turn!==revision)return;
        playbackNote.textContent="";
        retry.hidden=true;
        autoRetry=false;
      });
      video.addEventListener("error",()=>{
        if(turn!==revision||loading)return;
        if(autoRetry){showPlaybackError();return;}
        autoRetry=true;
        void reconnect();
      });
      link.onclick=async event=>{
        if(Date.now()<freshAt){if(typeof Rabbit!=="undefined")Rabbit.trackFunnel?.("download_click");return;}
        event.preventDefault();
        try{if(await freshMedia())link.click()}
        catch(e){if(turn===revision)el("review-message").textContent=e.message}
      };
      rememberDownload(media);
      video.src=media.url;
      body.append(video,playbackNote);
      const clipName="corte-"+item.id;
      if(typeof RabbitPrimeiroCorte!=="undefined"&&RabbitPrimeiroCorte.theme()){
        const box=node("p",RabbitPrimeiroCorte.theme().next+" ");
        tools.append(box);
        void request("/api/me",{cache:"no-store"}).then(account=>{
          if(turn!==revision||!(account.unlimited_minutes||account.available_minutes>0))return;
          const again=node("a","Fazer o próximo corte");
          again.href="/studio#project-form";box.append(again);
        }).catch(()=>{});
      }
      if(report.subtitles)tools.append(button("Baixar legendas SRT",()=>downloadText(report.subtitles,clipName+".srt","application/x-subrip")));
      if(report.transcript)tools.append(button("Baixar texto",()=>downloadText(title+"\n\n"+report.transcript,clipName+".txt","text/plain")));
      if(data.editorial_report)tools.append(button("Relatório de edição",()=>downloadText(JSON.stringify(report,null,2),clipName+"-edicao.json","application/json")));
      body.append(tools);
      const cues=captionCues(report.subtitles);
      if(cues)body.append(captionEditor(cues,clipName));
      if(typeof ClipSocial!=="undefined")ClipSocial.schedule(item,body);
      if(report.reason)body.append(node("p",stamp(report.start)+"–"+stamp(report.end)+" no original · "+report.reason+"."));
      if(report.director)body.append(node("p",(report.director==="applied"?"Direção com GPT":"Direção local")+" · "+layouts[report.layout]+"."));
      const notes=report.notes||{};
      if(notes.direction_version===2&&typeof notes.promise==="string"&&notes.promise.trim()){
        body.append(node("p","O que este corte responde: "+notes.promise));
      }
      for(const key of Object.keys(notes).filter(key=>key!=="promise"||notes.direction_version!==2)){
        if(typeof notes[key]==="string"&&notes[key].trim()&&notes[key]!==report.reason)body.append(node("p",notes[key]));
      }
      for(const warning of report.warnings||[])body.append(node("p",warning));
      if(report.research?.queries){
        body.append(node("h4","Referências da pesquisa"));
        if(!report.research.links.length)body.append(node("p","Nenhuma referência disponível para esta pesquisa."));
        for(const entry of report.research.links){
          let u;try{u=new URL(entry.url)}catch{continue}
          if(u.protocol!=="https:"||!/(^|\.)(wikipedia|wikimedia)\.org$/.test(u.hostname))continue;
          const a=node("a",entry.title+" · "+entry.source);a.href=u.href;a.target="_blank";a.rel="noopener noreferrer";body.append(a);
        }
      }
      if(report.transcript){const d=node("details","");d.append(node("summary","Ler transcrição"),node("p",report.transcript));body.append(d)}
      const form=node("form","");form.className="clip-feedback";form.append(node("h4","Avaliar este corte"));
      const values=data.editorial_feedback||{};
      for(const [key,title] of Object.entries(ratings)){
        const label=node("label",title),select=node("select","");
        select.name=key;select.required=true;
        for(const n of ["",1,2,3,4,5])select.add(new Option(n||"Escolha",n));
        select.value=values[key]||"";label.append(select);form.append(label);
      }
      const correction=node("textarea","");correction.maxLength=500;correction.value=values.correction||"";
      const label=node("label","O que você mudaria?");label.append(correction);form.append(label);
      const next=node("select","");for(const [v,t] of [["","Sem preferência"],["dynamic","Dinâmicas"],["classic","Clássicas"],["clean","Sem legendas gravadas"]])next.add(new Option(t,v));
      next.value=values.next_caption||"";const preference=node("label","Legendas para o próximo corte");preference.append(next);form.append(preference);
      const save=node("button","Salvar avaliação");save.type="submit";save.className="btn ghost sm";form.append(save);
      form.onsubmit=async event=>{event.preventDefault();save.disabled=true;
        try{const fields={correction:correction.value,next_caption:next.value};for(const key of Object.keys(ratings))fields[key]=Number(form.elements[key].value);
          await request(base+"/feedback",{method:"PUT",headers:{"Content-Type":"application/json"},body:JSON.stringify(fields)});
          el("review-message").textContent="Avaliação salva no seu histórico editorial."}
        catch(e){el("review-message").textContent=e.message}finally{save.disabled=false}};
      body.append(form);el("review-message").textContent="";
    }catch(e){if(turn===revision)body.textContent=e.message}
  }
  return {readSettings,useSettings,setup,button,openOutput,openPlan,states,layouts};
})();
