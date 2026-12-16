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
  let active="cut",run=0,playing=false,time=0;
  function clock(){
    scrub.value=time; $("#stamp").textContent="0:0"+Math.floor(time)+" / 0:06";
    $(".crop").classList.toggle("right",time>=3);
  }
  function seek(t){
    time=Math.min(5.97,Math.max(0,t));clock();
    for(const v of films)if(v.readyState)v.currentTime=time;
  }
  function control(){
    toggle.setAttribute("aria-label",playing?"Pausar":"Reproduzir");
    toggle.querySelector("use").setAttribute("href",playing?"#pause":"#play");
  }
  function pause(){run++;playing=false;films.forEach(v=>v.pause());control();}
  const master=()=>phone.matches&&active==="cut"?cut:original;
  async function play(){
    if(!demo.open)return;
    const attempt=++run;
    playing=true;control();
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
    seek(time);
    if(playing)play();
  }
  for(const v of films){
    v.addEventListener("loadedmetadata",()=>{v.currentTime=time;});
    v.addEventListener("timeupdate",()=>{
      if(v!==master()||!playing||v.seeking)return;
      time=v.currentTime;clock();
      if(!phone.matches && Math.abs(cut.currentTime-time)>.135 && cut.readyState && !cut.seeking)cut.currentTime=time;
    });
    v.addEventListener("click",()=>toggle.click());
  }
  for(const b of all(".angles button"))b.onclick=()=>choose(b.dataset.view);
  for(const panel of all(".monitor,.smartphone"))panel.onclick=()=>$(".orb").click();
  for(const b of all("[data-demo]"))b.onclick=()=>{
    if(typeof Rabbit!=="undefined")Rabbit.trackDemo?.();
    demo.showModal();
    $("#demo-note").textContent="Demonstração ilustrativa, sem áudio. O enquadramento acompanha quem está falando.";
    for(const v of films){if(!v.hasAttribute("src"))v.src=v.dataset.src;}
    time=b.dataset.demo==="focus"?2.35:0;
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
  demo.addEventListener("close",pause);document.addEventListener("visibilitychange",()=>{if(document.hidden)pause();});
  phone.addEventListener("change",()=>{if(demo.open)choose(active);});
  for(const d of [demo,$("#review")]){
    d.querySelector(".exit").onclick=()=>d.close();
    d.addEventListener("click",e=>{if(e.target!==d)return;const r=d.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)d.close();});
  }
  const stars=all("[data-stars]"), score=$("#nota");
  function highlight(n){stars.forEach(b=>{b.classList.toggle("filled",+b.dataset.stars<=n);b.setAttribute("aria-pressed",String(b.dataset.stars===score.value));});}
  for(const b of stars){
    b.onmouseenter=()=>highlight(+b.dataset.stars);
    b.onclick=()=>{score.value=b.dataset.stars;highlight(+score.value);};
  }
  $(".rating").onmouseleave=score.onchange=()=>highlight(+score.value);
  $("#review-open").onclick=()=>$("#review").showModal();
  $("#review-form").onsubmit=e=>{
    e.preventDefault();
    const message="Minha nota para a Rabbit Design é "+score.value+"/5.\r\n\r\n"+$("#comment").value.trim();
    location.href="mailto:conta@rabbitdesign.com.br?subject="+encodeURIComponent("Avaliação da Rabbit Design")+"&body="+encodeURIComponent(message);
  };
})();
