"use strict";
const RabbitPrimeiroCorte=(()=>{
  const key="rabbit_first_cut_theme_v1";
  const themes=Object.freeze({
    games:{title:"Uma lição de partida",tip:"Mostre uma decisão da sua própria partida e explique o que faria diferente.",next:"Que dica você daria a quem joga a primeira partida hoje?"},
    historias:{title:"Uma história que volta toda vez",tip:"Comece contando onde você estava e por que a situação não saiu como esperava.",next:"Que detalhe dessa história sempre faz seus amigos rirem?"},
    trabalho:{title:"Uma dica que aprendi na prática",tip:"Escolha um erro concreto e diga como alguém pode evitá-lo sem expor colegas.",next:"Que hábito teria facilitado a sua primeira semana?"}
  });
  const el=id=>document.getElementById(id);
  const selected=()=>{try{const v=sessionStorage.getItem(key);return Object.hasOwn(themes,v)?v:null;}catch{return null;}};
  const theme=()=>themes[selected()]||null;
  function initPage(){
    const primary=el("main-cta"),upload=el("upload-link"),back=el("return-link");
    if(!primary)return;
    if(typeof Rabbit!=="undefined"){
      Rabbit.trackFunnel?.("guide_view",{entry:true});
      for(const link of [primary,upload])link.addEventListener("click",()=>Rabbit.trackFunnel?.("guide_cta"));
      back.addEventListener("click",()=>Rabbit.trackFunnel?.("guide_login_cta"));
    }
    try{
      if(JSON.parse(sessionStorage.getItem("rabbit_session")||"null")?.access_token){
        primary.textContent="Abrir o Estúdio";
        for(const link of [primary,upload,back])link.href="/studio#project-form";
      }else{
        fetch("/api/config",{cache:"no-store"}).then(r=>r.ok?r.json():null).then(config=>{
          if(config?.welcome_minutes===10){primary.textContent="Criar meu primeiro corte grátis";el("trial").hidden=false;}
        }).catch(()=>{});
      }
    }catch{}
    const buttons=[...document.querySelectorAll("[data-theme]")];
    function choose(id){
      if(!Object.hasOwn(themes,id))return;
      try{sessionStorage.setItem(key,id);}catch{}
      for(const btn of buttons)btn.setAttribute("aria-pressed",String(btn.dataset.theme===id));
      el("script-title").textContent=themes[id].title;
      el("theme-tip").textContent=themes[id].tip;el("script").hidden=false;
    }
    for(const btn of buttons)btn.addEventListener("click",()=>choose(btn.dataset.theme));
    if(selected())choose(selected());
    const videos=[...document.querySelectorAll("video")];
    for(const video of videos)video.addEventListener("play",()=>videos.filter(v=>v!==video).forEach(v=>v.pause()));
  }
  function studio(account){
    if(!theme())return;
    const section=el("first-cut-studio");
    if(section){
      section.hidden=false;
      el("first-cut-theme").textContent=theme().title+" · "+theme().tip;
      el("first-cut-balance").textContent=account.unlimited_minutes?"Seu saldo é ilimitado.":Number.isFinite(account.available_minutes)?"Saldo disponível: "+account.available_minutes.toLocaleString("pt-BR")+" min.":"Saldo a confirmar.";
    }
  }
  document.addEventListener("DOMContentLoaded",initPage);
  return {theme,studio};
})();
