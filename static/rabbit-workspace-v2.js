"use strict";
const RabbitWorkspace = (() => {
  const el=id=>document.getElementById(id);
  const titleFor={edit:"Estúdio",projects:"Projetos",publication:"Publicação",assistant:"Assistente"};
  const targets={edit:"#project-form",projects:"#studio-projects",publication:"#publicacao",assistant:"#assistente"};
  const isStudio=()=>document.body.dataset.page==="studio";
  const queueFilters={active:["uploaded","queued","claimed","processing","awaiting_review"],ready:["completed","partial"],issues:["draft","failed","cancelled"]};
  const quantity=(n, digits=2)=>Number(n).toLocaleString("pt-BR",{maximumFractionDigits:digits});
  const stamp=seconds=>[Math.floor(seconds/60),String(Math.floor(seconds%60)).padStart(2,"0")].join(":");
  let openSection=()=>{};
  let wizard=null;
  const preference=typeof matchMedia==="function"?matchMedia("(prefers-reduced-motion: reduce)"):null;
  const compact=typeof matchMedia==="function"?matchMedia("(max-width: 767px)"):null;
  const lowData=()=>navigator.connection?.saveData===true||["slow-2g","2g"].includes(navigator.connection?.effectiveType);
  function setupWorkspace(){
    if(!document.body.classList.contains("rabbit-work-v2"))return;
    document.body.classList.add("rabbit-enhanced");
    const menu=document.querySelector(".rabbit-menu-toggle"),menuBody=el("rabbit-work-menu");
    menu.hidden=false;
    const close=()=>{menu.setAttribute("aria-expanded","false");menuBody.dataset.open="false";};
    close();
    menu.addEventListener("click",()=>{
      const next=menu.getAttribute("aria-expanded")!=="true";
      menu.setAttribute("aria-expanded",String(next));menuBody.dataset.open=String(next);
    });
    menuBody.querySelectorAll("a").forEach(a=>a.addEventListener("click",close));
    menuBody.addEventListener("keydown",e=>{if(e.key==="Escape"){close();menu.focus();}});
    if(isStudio()){
      const jump=()=>{if(location.hash.startsWith("#studio-projects")||["#review-panel","#projetos"].includes(location.hash))return "projects";
        if(location.hash==="#publicacao"||location.hash==="#redes")return "publication";
        if(location.hash==="#assistente")return "assistant";return "edit";};
      openSection=(section,{moveFocus=false}={})=>{
        if(!Object.hasOwn(titleFor,section))return;
        el("studio-view-title").textContent=titleFor[section];
        document.querySelectorAll("[data-studio-pane]").forEach(node=>{node.hidden=node.dataset.studioPane!==section;});
        for(const link of menuBody.querySelectorAll("a")){
          if(link.getAttribute("href")==="/studio"+targets[section])link.setAttribute("aria-current","page");
          else link.removeAttribute("aria-current");
        }
        if(moveFocus){const heading=el("studio-view-title");heading.tabIndex=-1;heading.focus({preventScroll:true});}
      };
      const showTop=()=>requestAnimationFrame(()=>window.scrollTo({top:0,behavior:"instant"}));
      const sync=()=>{openSection(jump(),{moveFocus:true});showTop();};
      openSection(jump());
      // The hashes select application views. Treat them as navigation, not
      // native in-page anchors that skip the heading under the sticky rail.
      if(["#project-form","#publicacao","#assistente","#redes","#projetos","#review-panel"].includes(location.hash)||location.hash.startsWith("#studio-projects")){
        window.addEventListener("load",showTop,{once:true});showTop();
      }
      window.addEventListener("hashchange",sync);
      if(compact?.matches){el("studio-preview-details").open=false;const player=el("studio-preview-details");player.addEventListener("toggle",()=>{if(!player.open)player.querySelectorAll("video").forEach(v=>v.pause());});}
    }
    for(const demo of document.querySelectorAll("video[data-demo-src]")){
      let seen=false,working=false,autoPause=false,manualStop=false,manualStart=false;
      const play=demo.parentElement.querySelector(".rabbit-demo-play");
      const start=()=>{
        if(!demo.hasAttribute("src"))demo.src=demo.dataset.demoSrc;
        demo.muted=true;working=true;
        return demo.play().catch(()=>{}).finally(()=>{working=false;});
      };
      if(play){
        play.hidden=false;
        play.addEventListener("click",()=>{
          manualStart=true;manualStop=false;
          if(!working)void start();
        });
      }
      const inter=typeof IntersectionObserver==="function"?new IntersectionObserver(entries=>{
        seen=entries.some(entry=>entry.isIntersecting&&entry.intersectionRatio>=0.4);sync();
      },{threshold:[0,0.4,1]}):null;
      const visible=()=>seen&&!document.hidden&&!demo.closest("[hidden]")
        && !demo.closest("details:not([open])");
      const sync=()=>{
        if(!visible()||((preference?.matches||lowData())&&!manualStart)){
          if(!demo.paused){autoPause=true;demo.pause();}
          return;
        }
        if(manualStop||!demo.paused||working)return;
        void start();
      };
      demo.addEventListener("pointerdown",()=>{manualStart=true;});
      demo.addEventListener("keydown",()=>{manualStart=true;});
      demo.addEventListener("pause",()=>{
        if(autoPause){autoPause=false;return;}
        if(visible())manualStop=true;
      });
      demo.addEventListener("play",()=>{if(play)play.hidden=true;if(visible())manualStop=false;});
      demo.addEventListener("error",()=>{if(play)play.hidden=false;});
      document.addEventListener("visibilitychange",sync);
      preference?.addEventListener?.("change",sync);
      demo.closest("details")?.addEventListener("toggle",sync);
      window.addEventListener("pagehide",()=>{if(!demo.paused){autoPause=true;demo.pause();}},{once:true});
      inter?.observe(demo);
    }
    for(const button of document.querySelectorAll("[data-chat-prompt]")){
      button.addEventListener("click",()=>{
        const input=el("chat-input");
        if(input.disabled)return;
        input.value=button.dataset.chatPrompt;
        input.dispatchEvent(new Event("input",{bubbles:true}));input.focus();
      });
    }
  }
  function setupWizard({checkSourceFile, account}){
    if(wizard)return wizard;
    const form=el("project-form"),file=el("project-file"), name=el("project-title");
    const title=el("studio-step-title"),back=el("studio-step-back"),next=el("studio-step-next"),upload=el("upload-btn");
    if(!form||!file||!back||!next)return null;
    const panels=Array.from(form.querySelectorAll("[data-wizard-step]"));
    const steps=Array.from(document.querySelectorAll(".rabbit-steps li"));
    const note=el("project-file-note"), preview=el("studio-preview"), demo=document.querySelector(".rabbit-studio-sample");
    const balanceWarnings=[el("project-balance-warning"),el("studio-review-balance-warning")].filter(Boolean);
    const originalNote=el("studio-preview-caption"),summary=el("studio-step-summary"),rights=el("studio-source-rights"),drop=el("project-drop");
    let step=0,busy=false,duration=null,currentFile=null,videoListener=null,mainVideo=null,hasTriedFile=false;
    const filePick=el("project-file-pick");
    if(filePick){filePick.hidden=false;file.tabIndex=-1;file.classList.add("rabbit-file-native");filePick.addEventListener("click",()=>file.click());}
    form.noValidate=true;
    const labels=["Gravação","Edição","Revisão"];
    const reflect=(focus=false)=>{
      title.textContent=labels[step];title.tabIndex=-1;
      panels.forEach((panel,i)=>{panel.hidden=i!==step;});
      steps.forEach((item,i)=>{if(i===step)item.setAttribute("aria-current","step");else item.removeAttribute("aria-current");});
      back.hidden=step===0;next.hidden=step===2;upload.hidden=step!==2;
      synchronize(); if(step===2)paintReview();
      if(focus)title.focus({preventScroll:true});
    };
    const initialError=()=>{
      if(!name.value.trim())return "Informe o nome do projeto.";
      try{checkSourceFile(file.files[0]);return "";}catch(error){return error.message;}
    };
    const synchronize=()=>{
      next.disabled=busy||(step===0&&Boolean(initialError()));
      back.disabled=busy;
      upload.disabled=busy||step!==2||!rights.checked;
      if(filePick)filePick.disabled=busy;
    };
    function paintReview(){
      const values=typeof ClipStudio==="undefined"?{}:ClipStudio.readSettings();
      const estimate=estimatedMinutes();
      const minutes=estimate===null?"A confirmar pelo servidor"
        : account.unlimited_minutes?"Não consome franquia de minutos neste acesso":quantity(estimate)+" min estimados";
      const balance=account.unlimited_minutes?"Ilimitado":Number.isFinite(account.available_minutes)?quantity(account.available_minutes)+" min":"A confirmar";
      const remaining=!account.unlimited_minutes && estimate!==null && Number.isFinite(account.available_minutes)
        ? Math.round((account.available_minutes-estimate)*100)/100 : null;
      const extra=[];
      if(remaining!==null)extra.push(remaining<0?["Faltam",quantity(-remaining)+" min"]:["Saldo estimado após editar",quantity(remaining)+" min"]);
      if(values.instruction)extra.push(["Pedido",values.instruction]);
      if(values.caption_terms)extra.push(["Grafias",Object.entries(values.caption_terms).map(([a,b])=>a+" → "+b).join(", ")]);
      const selectText=id=>el(id).selectedOptions[0]?.textContent||"—";
      summary.replaceChildren();
      for(const [label,value] of [["Projeto",name.value.trim()],["Arquivo",file.files[0]?.name||"—"],["Enquadramento",selectText("project-layout")],["Cortes",values.keep_whole?"1 corte com duração original":String(values.requested_clips)+" · "+selectText("duration")],["Conteúdo",selectText("focus")],["Legendas",selectText("caption")],["Consumo",minutes],["Saldo antes de editar",balance],...extra]){
        const pair=document.createElement("div"),dt=document.createElement("dt"),dd=document.createElement("dd");
        dt.textContent=label;dd.textContent=value;pair.append(dt,dd);summary.append(pair);
      }
    }
    // Mirror the worker's rounding for a hint only. Never block on stale balance or browser duration.
    const estimatedMinutes=()=>Number.isFinite(duration)&&duration>0?Math.ceil(duration/60*100)/100:null;
    const offerBox=el("first-cut-suggested-offer");
    let catalog=null, catalogLoading=false;
    function renderOffer(estimate,balance){
      if(!offerBox)return;
      offerBox.hidden=true;
      if(!Number.isFinite(estimate)||!Number.isFinite(balance)||estimate<=balance||account.unlimited_minutes
          ||!Array.isArray(account.oneoff_offers)||!account.oneoff_offers.length)return;
      if(!catalog&&!catalogLoading){
        catalogLoading=true;
        fetch("/api/checkout/infinitepay/avulso/catalogo",{cache:"no-store"})
          .then(r=>r.ok?r.json():null).then(data=>{
            if(data?.provider==="InfinitePay"&&data.billing==="one_off"&&data.credit_days===0&&Array.isArray(data.packages)){
              catalog=data.packages;fileDetail();
            }
          }).catch(()=>{});
      }
      const offer=(catalog||[]).filter(p=>["starter","essencial","creator"].includes(p.code)&&
        account.oneoff_offers.includes(p.code)&&Number.isInteger(p.minutes)&&p.minutes>=estimate-balance&&
        Number.isInteger(p.amount_cents)&&p.amount_cents>0).sort((a,b)=>a.minutes-b.minutes||a.amount_cents-b.amount_cents)[0];
      if(!offer)return;
      const amount=(offer.amount_cents/100).toLocaleString("pt-BR",{style:"currency",currency:"BRL"});
      const link=offerBox.querySelector("a");
      link.textContent=offer.code==="starter"&&offer.minutes===60&&offer.amount_cents===3000
        ?"Mais 60 minutos por "+amount+". Dá para editar seis vídeos de 10 minutos. Pagamento único, sem vencimento."
        :quantity(offer.minutes)+" minutos por "+amount+". Pagamento único, sem vencimento.";
      link.href="/dashboard?pacote="+offer.code+"#oneoff-checkout";
      offerBox.hidden=false;
    }
    function warnBalance(valid){
      const estimate=estimatedMinutes(), balance=account.available_minutes;
      const message=valid&&!account.unlimited_minutes&&estimate!==null&&Number.isFinite(balance)&&balance>=0&&estimate>balance
        ?"Este vídeo pede cerca de "+quantity(estimate)+" min. Seu saldo exibido cobre "+quantity(balance)+" min de vídeo original. Escolha um trecho mais curto ou confira o saldo em Meu painel. O servidor confirma o consumo."
        :"";
      renderOffer(valid?estimate:null,balance);
      for(const warning of balanceWarnings){
        if(warning.textContent!==message)warning.textContent=message;
        warning.hidden=!message;
      }
    }
    function fileDetail(){
      if(!currentFile){warnBalance(false);note.textContent=hasTriedFile?"Escolha um MP4 para continuar.":"";return;}
      try{checkSourceFile(currentFile);}catch(error){warnBalance(false);note.textContent=error.message;return;}
      warnBalance(true);
      note.textContent=currentFile.name+" · "+quantity(currentFile.size/1e6)+" MB"+(duration!==null?" · "+stamp(duration):" · duração a confirmar");
    }
    function followPlayer(){
      if(mainVideo&&videoListener)mainVideo.removeEventListener("loadedmetadata",videoListener);
      const media=preview.querySelector("video");
      if(!media||!file.files[0])return;
      mainVideo=media;const source=file.files[0];
      videoListener=()=>{
        if(source!==file.files[0]||!Number.isFinite(media.duration)||media.duration<=0)return;
        duration=media.duration;fileDetail();if(step===2)paintReview();
      };
      if(media.readyState>=1)videoListener();else media.addEventListener("loadedmetadata",videoListener,{once:true});
    }
    function updateFile(){
      const selected=file.files[0]||null;
      if(selected!==currentFile){duration=null;currentFile=selected;rights.checked=false;}
      if(demo){demo.hidden=Boolean(selected);if(selected)demo.querySelector("video")?.pause();}
      originalNote.hidden=!selected;
      fileDetail();followPlayer();synchronize();
    }
    function errorFor(panel){
      for(const input of panel.querySelectorAll("input,select,textarea")){
        if(input.disabled||input.closest("[hidden]")||input.checkValidity())continue;
        const collapsed=input.closest("details:not([open])");if(collapsed)collapsed.open=true;
        input.reportValidity();return true;
      }
      return false;
    }
    next.addEventListener("click",()=>{
      if(step===0&&initialError()){hasTriedFile=true;fileDetail();synchronize();return;}
      if(errorFor(panels[step]))return;
      if(step===1){
        if(el("keep-whole").checked&&duration!==null&&(duration<70||duration>90)){
          el("studio-edit-note").textContent="Para manter inteiro, o arquivo precisa ter entre 70 e 90 segundos.";el("keep-whole").focus();return;
        }
        try{if(typeof ClipStudio!=="undefined")ClipStudio.readSettings();}
        catch(error){el("studio-edit-note").textContent=error.message;return;}
        el("studio-edit-note").textContent="";
      }
      step=Math.min(2,step+1);reflect(true);
    });
    back.addEventListener("click",()=>{step=Math.max(0,step-1);reflect(true);});
    form.addEventListener("submit",event=>{
      if(step!==2||busy||Boolean(initialError())||errorFor(panels[2])){
        event.preventDefault();event.stopImmediatePropagation();
        if(step<2&&!busy)next.click();
      }
    },true);
    form.addEventListener("input",synchronize);
    form.addEventListener("change",synchronize);
    file.addEventListener("change",()=>{hasTriedFile=true;updateFile();});
    el("project-layout").addEventListener("change",followPlayer);
    el("lower-file").addEventListener("change",followPlayer);
    form.addEventListener("reset",()=>setTimeout(()=>{hasTriedFile=false;step=0;updateFile();reflect();},0));
    for(const eventName of ["dragenter","dragover","dragleave","drop"]){
      drop.addEventListener(eventName,event=>{
        event.preventDefault();drop.classList.toggle("is-drop-target",eventName==="dragenter"||eventName==="dragover");
        if(eventName!=="drop"||busy||!event.dataTransfer?.files.length)return;
        if(event.dataTransfer.files.length!==1){note.textContent="Escolha apenas um MP4 por projeto.";return;}
        try{checkSourceFile(event.dataTransfer.files[0]);file.files=event.dataTransfer.files;file.dispatchEvent(new Event("change",{bubbles:true}));}
        catch(error){note.textContent=error.message;}
      });
    }
    reflect();
    wizard={
      setBusy(value){busy=value;synchronize();},
      edit(){history.replaceState(null,"","/studio#project-form");openSection("edit");step=0;reflect(true);},
      projects(id){history.replaceState(null,"","/studio"+targets.projects+(id?":"+id:""));openSection("projects",{moveFocus:true});},
    };
    return wizard;
  }
  function projectFilter(filter,status){return filter==="all"||(queueFilters[filter]||[]).includes(status);}
  function selectProject(projectId){return "/studio#studio-projects"+(projectId?":"+encodeURIComponent(projectId):"");}
  function selectedProject(){
    const match=/^#studio-projects:([0-9a-f-]{36})$/i.exec(location.hash);
    return match?match[1].toLowerCase():"";
  }
  if(typeof document!=="undefined"&&document.body?.classList)setupWorkspace();
  return {setupWizard,projectFilter,selectProject,selectedProject};
})();
