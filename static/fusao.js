(() => {
  "use strict";
  const $ = s => document.querySelector(s), all = s => [...document.querySelectorAll(s)];
  const burger=$(".burger"), nav=$("#fx-menu");
  function menu(open){ burger.setAttribute("aria-expanded",String(open));nav.classList.toggle("open",open); }
  burger.onclick=()=>menu(!nav.classList.contains("open"));
  document.addEventListener("click",e=>{ if(!burger.contains(e.target))menu(false); });
  document.addEventListener("keydown",e=>{ if(e.key==="Escape" && nav.classList.contains("open")){menu(false);burger.focus();} });
  for(const wave of all("[data-wave]")){
    const n=+wave.dataset.wave;
    for(let p=0;p<n;p++){
      const b=document.createElement("i"), env=Math.abs(Math.sin(.158*p+.5)*.61+Math.sin(.093*p+.3)*.39);
      b.style.setProperty("--h",(7+(25+64*env)*(.28+.72*Math.abs(Math.sin(2.71*p+.32))))+"%");
      b.style.setProperty("--w",(66/n)+"%");b.style.setProperty("--d", -(p*0.127%2.5)+"s");wave.append(b);
    }
  }
  const mark=()=>all(".rd-offer").forEach(card=>card.classList.toggle("featured",!!card.querySelector('[data-oneoff-buy="essencial"]')));
  new MutationObserver(mark).observe($("#rd-catalog"),{childList:true});mark();
  if("IntersectionObserver" in window){
    const reveal=new IntersectionObserver(entries=>{for(const entry of entries)if(entry.isIntersecting){entry.target.classList.add("reveal");reveal.unobserve(entry.target);}},{rootMargin:"55px"});
    all(".fx-rise").forEach(entry=>reveal.observe(entry));
  }
  const demo=$("#demo"),original=$("#rd-source"), cut=$("#rd-cut"), films=[original,cut], scrub=$("#seek"),toggle=$("#switch"), expand=$("#expand");
  const phone=matchMedia("(max-width:760px)");
  const sound=$("#demo-sound");
  const description="Mesmo trecho nos dois formatos. O editor processou uma gravação e voz sintéticas com transcrição fornecida; não é depoimento de cliente.";
  let active="cut",run=0,playing=false,time=0,duration=22.06,withSound=false;
  let progressFrom=null;
  const stamp=t=>Math.floor(t/60)+":"+String(Math.floor(t%60)).padStart(2,"0");
  function applySound(){
    for(const v of films)v.muted=!withSound||v!==master();
    sound.setAttribute("aria-pressed",String(withSound));
    sound.textContent=withSound?"Silenciar":"Ativar som";
  }
  sound.onclick=()=>{withSound=!withSound;applySound();};
  for(const a of all("[data-close-demo]"))a.onclick=()=>{
    if(a.matches("a[href]")&&typeof Rabbit!=="undefined")Rabbit.trackFunnel?.(a.getAttribute("href")==="#planos"?"demo_plan_cta":"demo_trial_cta");
    demo.close();
  };
  function clock(){
    scrub.value=time; $("#stamp").textContent=stamp(time)+" / "+stamp(duration);
  }
  function seek(t){
    progressFrom=null;time=Math.min(duration-.01,Math.max(0,t));clock();
    for(const v of films)if(v.readyState)v.currentTime=time;
  }
  function control(){
    toggle.setAttribute("aria-label",playing?"Pausar":"Reproduzir");
    toggle.querySelector("use").setAttribute("href",playing?"#pause":"#play");
  }
  function pause(){progressFrom=null;run++;playing=false;films.forEach(v=>v.pause());control();}
  const master=()=>active==="cut"?cut:original;
  async function play(){
    if(!demo.open)return;
    const attempt=++run;
    playing=true;control();applySound();
    const visible=phone.matches?[master()]:films;
    for(const v of films)if(!visible.includes(v))v.pause();
    try{
      await Promise.all(visible.map(v=>v.play()));
      if(attempt!==run)return;
      if(!demo.open)pause();
    }catch(err){
      if(attempt===run){
        pause();if(err.name!=="AbortError")$("#demo-note").textContent="A reprodução não iniciou. Tente o botão de reprodução ou consulte a transcrição.";
      }
    }
  }
  function choose(view){
    active=view;demo.dataset.view=view;
    all(".angles button").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.view===view)));
    seek(time);applySound();
    if(playing)play();
  }
  for(const v of films){
    v.addEventListener("loadedmetadata",()=>{
      if(Number.isFinite(v.duration)&&v.duration>0){duration=Math.min(duration,v.duration);scrub.max=duration;}
      v.currentTime=Math.min(time,duration-.01);clock();
    });
    v.addEventListener("timeupdate",()=>{
      if(v!==master()||!playing||v.seeking)return;
      time=v.currentTime;clock();
      if(demo.open&&!document.hidden&&!v.paused){
        const advance=progressFrom===null?0:time-progressFrom;
        if(advance>.15&&advance<1.5&&typeof Rabbit!=="undefined")Rabbit.trackFunnel?.("demo_progress");
        progressFrom=time;
      }else progressFrom=null;
      const follower=v===cut?original:cut;
      if(!phone.matches && Math.abs(follower.currentTime-time)>.18 && follower.readyState && !follower.seeking)follower.currentTime=time;
    });
    v.addEventListener("seeking",()=>{progressFrom=null;});
    v.addEventListener("click",()=>toggle.click());
  }
  for(const b of all(".angles button"))b.onclick=()=>choose(b.dataset.view);
  for(const panel of all(".monitor,.smartphone"))panel.onclick=()=>$(".orb").click();
  for(const b of all("[data-demo]"))b.onclick=()=>{
    if(typeof Rabbit!=="undefined")Rabbit.trackDemo?.();
    demo.showModal();
    $("#demo-note").textContent=description;
    withSound=false;applySound();
    for(const v of films){
      if(!v.hasAttribute("src"))v.src=v.dataset.src;
      for(const track of v.querySelectorAll("track[data-src]"))if(!track.hasAttribute("src"))track.src=track.dataset.src;
    }
    time=0;
    choose(b.dataset.demo==="original"?"original":"cut");
    play();
  };
  scrub.oninput=()=>seek(+scrub.value);
  toggle.onclick=()=>playing?pause():play();
  $("#again").onclick=()=>{seek(0);play();};
  // A dialog cannot itself enter fullscreen. Use the active video on mobile.
  expand.hidden=!cut.requestFullscreen&&!cut.webkitEnterFullscreen;
  expand.onclick=async()=>{
    const v=active==="cut"?cut:original;
    try{if(v.requestFullscreen)await v.requestFullscreen();else v.webkitEnterFullscreen();}
    catch{expand.hidden=true;}
  };
  demo.addEventListener("close",()=>{pause();withSound=false;applySound();});document.addEventListener("visibilitychange",()=>{if(document.hidden)pause();});
  phone.addEventListener("change",()=>{if(demo.open)choose(active);});
  for(const d of [demo]){
    d.querySelector(".exit").onclick=()=>d.close();
    d.addEventListener("click",e=>{if(e.target!==d)return;const r=d.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)d.close();});
  }
})();
