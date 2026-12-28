const ClipStudio = (() => {
  const el = id => document.getElementById(id);
  const layouts = {solo:"Smart Face",duo:"Dupla", split:"Tela dividida", gameplay:"Smart Gameplay", screen:"Tela inteira",broll:"Imagem de apoio"};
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
  function readTerms(){
    const field=el("caption-terms");
    const terms=Object.create(null), seen=new Set();
    for(const line of (field?.value||"").split(/\r?\n/)){
      if(!line.trim())continue;
      const pair=line.normalize("NFC").match(/^\s*([\p{L}\p{N}]{1,28})\s*=\s*([\p{L}\p{N}]{1,28})\s*$/u);
      if(!pair||seen.size>=20||seen.has(pair[1].toLowerCase())){
        const panel=field.closest("details");if(panel)panel.open=true;
        field.focus();
        throw Error("Confira as grafias. Use até 20 linhas como Neimar = Neymar, sem repetir a palavra original.");
      }
      seen.add(pair[1].toLowerCase());terms[pair[1]]=pair[2];
    }
    return terms;
  }
  function applyBrief(){
    const text=el("instruction").value.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g,"");
    const result=el("brief-result");
    if(/\b(nao|exceto|menos de|em vez de|ou)\b/.test(text)){
      result.textContent="Pedido com alternativas ou restrições. Confira os campos manualmente.";return;
    }
    const numbers=["","um","dois","tres","quatro","cinco","seis","sete","oito","nove","dez"];
    const count=text.match(/\b(\d+|um|dois|tres|quatro|cinco|seis|sete|oito|nove|dez)\s+(?:cortes?|clipes?)\b/);
    const length=text.match(/\b(?:(\d+)\s*(?:minutos?|min|m)\s*(?:e\s*)?)?(\d+)\s*(?:segundos?|seg|s)\b/);
    const styles={discreta:"classic",classica:"classic",dinamica:"dynamic",adaptativa:"adaptive"};
    const style=text.match(/\blegendas?\s+(discreta|classica|dinamica|adaptativa)s?\b/);
    const changes=[];
    if(el("keep-whole").checked&&(count||length))changes.push("Duração original mantida");
    else{
      if(count){
        const n=Number(count[1])||numbers.indexOf(count[1]);
        if(n>=1&&n<=10){el("clip-count").value=n;changes.push("Até "+n+(n===1?" corte":" cortes"))}
        else changes.push("Escolha de 1 a 10 cortes");
      }
      if(length){
        const seconds=60*Number(length[1]||0)+Number(length[2]);
        if([70,80,90].includes(seconds)){
          el("duration").value=seconds;changes.push("Alvo de "+seconds+" s");
        }else changes.push("Duração mantida. Escolha 70, 80 ou 90 s");
      }
    }
    if(/\b(sem legendas?|srt a parte)\b/.test(text)){
      el("caption").value="clean";changes.push("SRT à parte");
    }else if(style){
      el("caption").value=styles[style[1]];changes.push(el("caption").selectedOptions[0].textContent);
    }
    result.textContent=changes.length?changes.join(" · "):"O texto orienta a seleção. Nenhum ajuste de quantidade, duração ou legenda reconhecido.";
  }
  function readSettings(){
    const values={};
    for(const [key,id] of Object.entries(controls)){
      const input=el(id), type=typeof fallback[key];
      values[key]=type==="boolean"?input.checked:type==="number"?Number(input.value):input.value.trim();
    }
    if(values.layout!=="solo")values.fixed_camera=false;
    const terms=readTerms();
    if(Object.keys(terms).length)values.caption_terms=terms;
    const soundtrack=readSoundtrack();
    if(soundtrack)values.soundtrack=soundtrack;
    if(typeof ClipSocial!=="undefined")values.publication_connection=ClipSocial.picked();
    return values;
  }
  function useSettings(saved){
    if(el("caption-terms"))el("caption-terms").value=Object.entries(saved?.caption_terms||{}).map(([a,b])=>a+" = "+b).join("\n");
    if(el("brief-result"))el("brief-result").textContent="";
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
    el("apply-brief")?.addEventListener("click",applyBrief);
    const clearBrief=()=>{if(el("brief-result"))el("brief-result").textContent=""};
    for(const id of ["instruction","clip-count","duration","caption","keep-whole"])el(id)?.addEventListener("input",clearBrief);
    el("project-form").addEventListener("reset",clearBrief);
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
  const reviewTools=typeof RabbitReviewTools==="undefined"?null:RabbitReviewTools;
  let revision=0;
  function hookPicker(lines,from,to,original,sync,index){
    const panel=node("details","");panel.className="studio-options hook-picker";
    const title=node("summary","Selecione o gancho");
    const current=node("p","");current.className="hook-current";
    const label=node("label","Buscar uma frase na gravação");
    const search=node("input","");search.type="search";search.placeholder="Ex.: perdi tudo";
    search.maxLength=180;search.setAttribute("aria-label","Buscar frase do corte "+(index+1));label.append(search);
    const list=node("div","");list.className="hook-choices";
    const notice=node("p","");notice.setAttribute("role","status");
    const auto=button("Voltar ao início sugerido",()=>{from.value=original/1000;search.value="";sync()});
    const fold=s=>s.normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase()
      .replace(/[^\p{L}\p{N}]+/gu," ").trim();
    const time=ms=>stamp(ms/1000)+","+String(ms%1000).padStart(3,"0");
    const suggestions=node("div","");suggestions.className="hook-suggestions";
    let previousEnd=null,buttons=[];
    const descriptions={
      "Pergunta":"A fala seguinte continua a conversa.",
      "Dado concreto":"Apresenta uma quantidade ou um valor.",
      "Virada":"Indica uma mudança na história.",
      "Relato":"Traz uma experiência pessoal.",
      "Conselho":"Destaca um aprendizado ou um erro."
    };
    function highlight(start,end,query){
      if(!reviewTools)return;
      if(end!==previousEnd){
        previousEnd=end;
        const picks=reviewTools.suggest(lines,end);
        suggestions.replaceChildren(node("strong","Aberturas sugeridas"));
        buttons=picks.map(({line,label})=>{
          const b=button("",()=>{from.value=line.start_ms/1000;sync()});
          b.className="suggested-hook";
          b.append(node("strong",label+" · "+time(line.start_ms)),node("span",line.text),node("small",descriptions[label]));
          suggestions.append(b);
          return {b,line};
        });
        if(picks.length)suggestions.append(node("small","Sugestões pela transcrição. Você também pode buscar outra fala."));
      }
      suggestions.hidden=Boolean(query)||!buttons.length;
      for(const {b,line} of buttons)b.setAttribute("aria-pressed",String(line.start_ms===start));
    }
    const items=lines.map(line=>{
      const pick=button(time(line.start_ms)+" · "+line.text,()=>{
        from.value=line.start_ms/1000;sync();
      });
      pick.className="hook-choice";list.append(pick);
      return {line,pick,key:fold(line.text)};
    });
    function update(){
      const start=Math.round(from.valueAsNumber*1000),end=Math.round(to.valueAsNumber*1000);
      const query=fold(search.value);
      highlight(start,end,query);
      let visible=0, available=0, selected=null;
      for(const {line,pick,key} of items){
        const active=start===line.start_ms;
        if(active)selected=line;
        pick.hidden=!key.includes(query);
        const duration=end-line.start_ms;
        pick.disabled=!(duration>=15000&&duration<=90000);
        pick.setAttribute("aria-pressed",String(active));
        if(!pick.hidden){visible++;if(!pick.disabled)available++}
      }
      auto.disabled=start===original;
      current.textContent=(auto.disabled?"Início sugerido":"Início manual")+
        (Number.isSafeInteger(start)?" · "+time(start):"")+(selected?" · "+selected.text:"");
      notice.textContent=!visible?"Nenhuma fala encontrada. Tente menos palavras.":
        available<visible?"As frases desativadas deixam o corte fora do limite de 15 a 90 segundos. Ajuste o fim para liberar outras opções.":"";
    }
    search.oninput=update;
    panel.append(title,node("p","Toque na frase que deve abrir o vídeo. O que vem antes sai do corte. O final permanece igual."),
      suggestions,label,notice,list,auto);
    return {panel,current,update};
  }
  function speechReview(lines,from,to,reset,original,index,preview){
    const edges=node("p","");edges.className="speech-edges";
    const panel=node("details","");panel.className="studio-options speech-review";
    const title=node("summary","Ajustar pela transcrição");
    const summary=node("p","");summary.setAttribute("aria-live","polite");
    const entries=node("div","");entries.className="speech-lines";
    panel.append(title,node("p","Escolha a primeira e a última fala. Tudo entre elas entra no corte. Os tempos são da gravação."),entries);
    const rows=lines.map((line,i)=>{
      const row=node("div","");row.className="speech-line";
      const mark=node("small",stamp(line.start_ms/1000)+" – "+stamp(line.end_ms/1000)+(line.check?" · Confira a transcrição":""));
      const begin=button("Começar aqui",()=>{from.value=line.start_ms/1000;sync()});
      const finish=button("Terminar aqui",()=>{to.value=line.end_ms/1000;sync()});
      begin.setAttribute("aria-label","Começar na fala "+(i+1));
      finish.setAttribute("aria-label","Terminar na fala "+(i+1));
      row.append(mark,node("p",line.text),begin,finish);entries.append(row);
      return {line,row,begin,finish};
    });
    const hook=hookPicker(lines,from,to,original,sync,index);
    function sync(){
      preview?.reset();
      hook.update();
      const a=Math.round(from.valueAsNumber*1000),b=Math.round(to.valueAsNumber*1000);
      const chosen=[];
      for(const {line,row,begin,finish} of rows){
        const inside=line.start_ms<b&&line.end_ms>a;
        if(inside)chosen.push(line);
        row.dataset.included=String(inside);
        begin.disabled=!(b-line.start_ms>=15000&&b-line.start_ms<=90000);
        finish.disabled=!(line.end_ms-a>=15000&&line.end_ms-a<=90000);
        begin.setAttribute("aria-pressed",String(a===line.start_ms));
        finish.setAttribute("aria-pressed",String(b===line.end_ms));
      }
      edges.textContent="";
      if(!chosen.length||!(b-a>=15000&&b-a<=90000)){
        summary.textContent="Confira o intervalo e mantenha de 15 a 90 segundos com fala.";return;
      }
      const first=chosen[0],last=chosen[chosen.length-1],notes=[];
      edges.textContent=(first.start_ms===a?"":"Primeira fala · "+first.text+"\n")+(chosen.length>1?"Final · "+last.text:"");
      if(first.start_ms<a||last.end_ms>b)notes.push("O limite passa pelo meio de uma fala.");
      if(/^(sim|não|porque|por isso|então|mas|ele|ela|isso)\b/iu.test(first.text.trim()))notes.push("Confira se o início precisa de contexto.");
      if(/\?\s*$/.test(last.text))notes.push("O corte termina com uma pergunta. Confira a resposta.");
      else if(!/[.!?]["”)]?\s*$/.test(last.text))notes.push("Confira se a última ideia está completa.");
      if(chosen.some(line=>line.check))notes.push("Há falas para conferir na transcrição.");
      summary.textContent=((b-a)/1000).toLocaleString("pt-BR",{maximumFractionDigits:3})+" s · "+chosen.length+
        (chosen.length===1?" fala":" falas")+(notes.length?" — "+notes.join(" "):"");
    }
    from.oninput=to.oninput=sync;
    const restore=reset.onclick;
    reset.onclick=()=>{restore();sync()};
    sync();
    return [hook.panel,hook.current,...(preview?[preview.panel]:[]),edges,summary,panel];
  }
  async function openPlan(job,request,refresh,project){
    reviewTools?.stop();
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
        body.append(label);
        const lines=Array.isArray(clip.lines)?clip.lines:[];
        if(!lines.length)body.append(node("p",clip.text),node("small","Sem falas com horário nesta sugestão. Ajuste o início em segundos."));
        const direction=clip.gpt_editorial_note;
        if(direction?.direction_version===2&&typeof direction.promise==="string"&&direction.promise.trim()){
          body.append(node("p","O que este corte responde: "+direction.promise));
        }
        const min=Math.max(0,Math.ceil(clip.start*1000-1e-6)),max=Math.floor(clip.end*1000+1e-6);
        if(!Number.isSafeInteger(min)||!Number.isSafeInteger(max)||max-min<15000){
          choices.push({input,index});continue;
        }
        const options=node("details","");options.className="studio-options";
        options.append(node("summary","Ajustar início e fim do trecho "+(index+1)));
        const [startLabel,from]=bounds(min/1000,min/1000,(max-15000)/1000,"Início (segundos)");
        const [endLabel,to]=bounds(max/1000,(min+15000)/1000,max/1000,"Fim (segundos)");
        const reset=button("Voltar ao trecho sugerido",()=>{from.value=min/1000;to.value=max/1000;});
        const fields=node("div","");fields.className="studio-fields";fields.append(startLabel,endLabel);
        const preview=project?.id&&project.id===job.project_id?reviewTools?.preview(project,from,to,index):null;
        if(lines.length)body.append(...speechReview(lines,from,to,reset,min,index,preview));
        else if(preview){
          body.append(preview.panel);
          from.oninput=to.oninput=preview.reset;
          const restore=reset.onclick;
          reset.onclick=()=>{restore();preview.reset()};
        }
        options.append(fields,reset);body.append(options);
        choices.push({input,index,from,to,min,max,options});
      }
      const status=node("p","");status.setAttribute("role","status");
      const apply=async (selected,trims)=>{ok.disabled=true;cancel.disabled=true;
        reviewTools?.stop();
        try{await request(url,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(trims?.length?{choices:selected,trims}:{choices:selected})});}
        catch(e){if(turn===revision){status.textContent=e.message;ok.disabled=false;cancel.disabled=false}return}
        if(project?.id)reviewTools?.clear(project.id);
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
      cues.push({timing:time,start:millis(match[1]),end:millis(match[2]),original:text,text});
    }
    return cues;
  }
  function captionEditor(cues,clipName){
    const panel=node("details","");panel.className="studio-options caption-sidecar";
    const explanation=node("p","Revise o texto e baixe SRT ou VTT com os tempos originais. As alterações ficam nesta aba enquanto o corte estiver aberto e não mudam o MP4, as legendas gravadas nele ou as publicações.");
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
    let active=0,history=null;
    const quality=node("div","");quality.className="subtitle-check";
    const pace=node("p","");
    const warning=c=>Array.from(c.text.normalize("NFC").replace(/\s+/gu," ")).length*1000/(c.end-c.start);
    const needsReview=(c,i)=>!c.text||warning(c)>17||c.text.split("\n").length>2||(i>0&&c.start<cues[i-1].end);
    const jump=button("Próximo alerta",()=>{
      for(let n=1;n<=cues.length;n++){
        const i=(active+n)%cues.length;
        if(needsReview(cues[i],i)){show(i);edit.focus();return}
      }
    });
    const check=()=>{
      const c=cues[active],issues=cues.filter(needsReview).length,notes=[];
      if(!c.text)notes.push("Sem texto");
      if(warning(c)>17)notes.push("Leitura rápida");
      if(c.text.split("\n").length>2)notes.push("Mais de duas linhas");
      if(active&&c.start<cues[active-1].end)notes.push("Sobreposição de horários");
      pace.textContent=warning(c).toLocaleString("pt-BR",{maximumFractionDigits:1})+" caracteres/s"+
        (notes.length?" · "+notes.join(" · "):"")+" · "+issues+(issues===1?" trecho para revisar":" trechos para revisar");
      jump.disabled=!issues;
    };
    quality.append(pace,jump,node("small","O aviso acima de 17 caracteres por segundo é uma referência para revisão. Os tempos ficam intactos."));
    const batch=node("details","");batch.className="caption-batch";
    const find=node("input",""),replace=node("input","");
    find.type=replace.type="text";find.maxLength=replace.maxLength=100;
    const findLabel=node("label","Buscar palavra ou expressão"),replaceLabel=node("label","Substituir por");
    findLabel.append(find);replaceLabel.append(replace);
    const outcome=node("p","");outcome.setAttribute("role","status");
    const undo=button("Desfazer troca",()=>{
      if(!history)return;
      cues.forEach((c,i)=>{c.text=history[i]});
      edit.value=cues[active].text;history=null;undo.disabled=true;check();feedback.textContent="";
      describe();outcome.textContent="Troca desfeita. "+outcome.textContent;
    });
    undo.disabled=true;
    const apply=button("Substituir em todas",()=>{
      record();
      const result=describe();
      if(!result)return;
      history=cues.map(c=>c.text);
      cues.forEach((c,i)=>{c.text=result[i]});
      edit.value=cues[active].text;undo.disabled=false;check();
      describe();outcome.textContent="Troca aplicada. Confira os trechos antes de baixar.";
    });
    function describe(){
      const a=find.value.trim().normalize("NFC"),b=replace.value.trim().normalize("NFC");
      apply.disabled=true;outcome.textContent="";
      if(!a)return;
      const escaped=a.replace(/[.*+?^$()|[\]\\]/g,"\\$&");
      const regex=new RegExp("(^|[^\\p{L}\\p{M}\\p{N}_])("+escaped+")(?=$|[^\\p{L}\\p{M}\\p{N}_])","giu");
      let matches=0,changed=0;
      const nextTexts=cues.map(c=>{
        const value=c.text.normalize("NFC");
        const adjusted=value.replace(regex,(_,prefix,word)=>{
          matches++;
          return prefix+(b||word);
        });
        if(adjusted!==value)changed++;
        return adjusted===value?c.text:adjusted;
      });
      outcome.textContent=matches+(matches===1?" ocorrência":" ocorrências")+(changed?" · "+changed+(changed===1?" trecho afetado":" trechos afetados"):"");
      if(nextTexts.some((s,i)=>s.length>2000&&s!==cues[i].text)){
        outcome.textContent="A troca deixaria uma legenda grande demais. Reduza a expressão.";return;
      }
      if(!changed||!b)return;
      apply.disabled=false;return nextTexts;
    }
    find.oninput=replace.oninput=describe;
    const batchActions=node("div","");batchActions.className="studio-actions";
    batchActions.append(apply,undo);
    batch.append(node("summary","Buscar e substituir nas legendas"),node("small","Palavras inteiras, sem distinguir maiúsculas. Confira os acentos. A troca pode ser desfeita até a próxima edição."),
      findLabel,replaceLabel,outcome,batchActions);
    function record(){
      const text=edit.value.replace(/\r/g,"").split("\n").map(line=>line.trim()).filter(Boolean).join("\n");
      if(cues[active].text!==text){
        cues[active].text=text;history=null;undo.disabled=true;describe();
      }
      check();
      feedback.textContent="";
    }
    function controls(){prev.disabled=active===0;next.disabled=active===cues.length-1}
    function show(index){
      if(index<0||index>=cues.length)return;
      record();active=index;choice.value=String(index);edit.value=cues[index].text;controls();check();
    }
    choice.onchange=()=>show(Number(choice.value));
    edit.oninput=record;controls();check();describe();
    function exportCaption(vtt){
      record();
      const empty=cues.findIndex(c=>!c.text);
      if(empty!==-1){show(empty);feedback.textContent="Preencha o texto deste trecho antes de baixar.";edit.focus();return;}
      if(vtt){
        const escape=s=>s.replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;");
        const blocks=cues.slice().sort((a,b)=>a.start-b.start).map(c=>c.timing.replace(/,/g,".")+"\n"+escape(c.text));
        downloadText("WEBVTT\n\n"+blocks.join("\n\n")+"\n",clipName+"-legendas-corrigidas.vtt","text/vtt;charset=utf-8");
        feedback.textContent="VTT preparado para download. O MP4 permanece igual.";return;
      }
      const srt=cues.map((c,i)=>(i+1)+"\n"+c.timing+"\n"+c.text).join("\n\n")+"\n";
      downloadText(srt,clipName+"-legendas-corrigidas.srt","application/x-subrip");
      feedback.textContent="SRT corrigido preparado para download. O MP4 permanece igual.";
    };
    form.onsubmit=ev=>{ev.preventDefault();exportCaption(false)};
    actions.append(prev,next,restore,save,button("Baixar VTT",()=>exportCaption(true)));
    form.append(choiceLabel,editLabel,actions,feedback,quality,batch);
    for(const field of [find,replace])field.onkeydown=ev=>{if(ev.key==="Enter")ev.preventDefault()};
    panel.append(node("summary","Corrigir texto das legendas (SRT e VTT)"),explanation,form);
    return panel;
  }
  async function openOutput(item,request,onDownload){
    reviewTools?.stop();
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
        if(Date.now()<freshAt){if(typeof onDownload==="function")onDownload();return;}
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
