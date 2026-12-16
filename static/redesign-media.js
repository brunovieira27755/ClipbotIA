(() => {
  const id=x=>document.getElementById(x);
  const hero=id("rd-hero-video"), source=id("rd-source"), cut=id("rd-cut");
  if(!hero||!source||!cut)return;
  const prefers=matchMedia("(prefers-reduced-motion: reduce)");
  const mobile=matchMedia("(max-width: 760px)");
  const duration=6;
  const footage=[hero,source,cut];
  const heroBox=id("hero-player"), compareBox=id("rd-comparison");
  let copied=false, shown=null, refreshQueued=false;
  const groups=[
    {box:heroBox, videos:[hero], primary:hero, btn:id("rd-hero-play"), scrub:id("rd-hero-progress"), time:id("rd-hero-time"), key:"demonstração", manual:null, blocked:false},
    {box:compareBox, videos:[source,cut], primary:source, btn:id("rd-compare-play"), scrub:id("rd-compare-progress"),time:id("rd-compare-time"),key:"comparação",manual:null,blocked:false}
  ];
  const setTime=(video,t)=>{if(video.readyState>0)video.currentTime=Math.min(duration-.01,Math.max(0,t));};
  function mount(video){if(!video.hasAttribute("src")){video.src=video.dataset.src;video.muted=true;}}
  function control(group){
    const {btn,primary,key}=group;
    const playing=!primary.paused;
    btn.textContent=playing?"Ⅱ":"▷";
    btn.setAttribute("aria-label",(playing?"Pausar ":"Reproduzir ")+key);
  }
  function sync(force=false){
    if(source.readyState&&cut.readyState&&(force||Math.abs(source.currentTime-cut.currentTime)>.13))setTime(cut,source.currentTime);
    compareBox.querySelector(".rd-crop").dataset.right=String(source.currentTime>=3);
  }
  function tick(group){
    const time=group.primary.currentTime||0;
    group.scrub.value=String(time);
    group.time.textContent="0:0"+Math.min(6,Math.floor(time))+" / 0:06";
    if(group.primary===source)sync();
  }
  function shouldAutoplay(){return !prefers.matches&&!navigator.connection?.saveData;}
  function pause(group){group.videos.forEach(video=>{if(!video.paused)video.pause();});}
  async function play(group){
    if(document.hidden||group.starting)return;
    group.starting=true;
    try{
      if(group.primary===source&&!copied){
        copied=true;
        const t=hero.currentTime;
        if(t>0)source.addEventListener("loadedmetadata",()=>{setTime(source,t);sync(true);},{once:true});
      }
      const use=group.primary===source&&mobile.matches&&compareBox.dataset.angle==="original"?[source]:group.videos;
      group.videos.filter(v=>!use.includes(v)).forEach(v=>v.pause());
      if(use.every(v=>!v.paused))return;
      use.forEach(mount);
      await Promise.all(use.map(video=>video.play()));
      if(shown!==group||document.hidden||group.manual===false)pause(group);
      else if(group.primary===source){sync(true);if(!use.includes(cut))cut.pause();}
    }catch(_){group.blocked=true;pause(group);}
    finally{group.starting=false;control(group);}
  }
  function update(){
    refreshQueued=false;
    function score(box){
      const r=box.getBoundingClientRect();
      return Math.max(0,Math.min(r.bottom,innerHeight)-Math.max(r.top,0))/Math.min(r.height||1,innerHeight);
    }
    const ranked=groups.map(g=>[g,score(g.box)]).sort((a,b)=>b[1]-a[1]);
    const winner=ranked[0]?.[1]>=.36 ? ranked[0][0] : null;
    shown=document.hidden?null:winner;
    for(const g of groups){
      if(g!==shown||g.manual===false)pause(g);
      else if(g.manual===true||(shouldAutoplay()&&!g.blocked))void play(g);
    }
  }
  function schedule(){if(!refreshQueued){refreshQueued=true;requestAnimationFrame(update);}}
  function toggle(group){
    if(!group.primary.paused){group.manual=false;pause(group);return;}
    group.manual=true;group.blocked=false;shown=group;
    groups.filter(g=>g!==group).forEach(pause);
    void play(group);
  }
  for(const g of groups){
    g.btn.closest(".rd-transport").hidden=false;
    g.btn.onclick=()=>toggle(g);
    for(const event of ["pause","playing","play"])g.primary.addEventListener(event,()=>control(g));
    g.primary.addEventListener("timeupdate",()=>tick(g));
    g.scrub.addEventListener("input",()=>{
      const position=Number(g.scrub.value);
      if(!g.primary.readyState){
        g.primary.addEventListener("loadedmetadata",()=>{setTime(g.primary,position);tick(g);},{once:true});
        mount(g.primary);
      }else{setTime(g.primary,position);tick(g);}
    });
  }
  cut.addEventListener("loadedmetadata",()=>sync(true));
  id("rd-compare-reset").onclick=()=>{setTime(source,0);setTime(cut,0);tick(groups[1]);};
  const selectors=compareBox.querySelectorAll("[data-angle-select]");
  compareBox.querySelector(".rd-angle").hidden=false;
  for(const b of selectors)b.onclick=()=>{
    compareBox.dataset.angle=b.dataset.angleSelect;
    for(const other of selectors)other.setAttribute("aria-pressed",String(other===b));
    if(b.dataset.angleSelect==="cut"){
      mount(cut);
      if(cut.readyState)sync(true);
      // load the corresponding frame even if the viewer paused the original.
      else cut.preload="metadata";
      if(!source.paused)void play(groups[1]);
    }else if(mobile.matches)cut.pause();
  };
  const full=id("rd-hero-full");
  if(!heroBox.requestFullscreen)full.hidden=true;
  else full.onclick=async()=>{
    try{
      if(document.fullscreenElement)await document.exitFullscreen();else await heroBox.requestFullscreen();
    }catch(_){}
  };
  for(const name of ["scroll","resize"])window.addEventListener(name,schedule,{passive:true});
  document.addEventListener("visibilitychange",()=>{if(document.hidden)groups.forEach(pause);schedule();});
  prefers.addEventListener("change",()=>{if(!shouldAutoplay())groups.filter(g=>g.manual!==true).forEach(pause);schedule();});
  mobile.addEventListener("change",schedule);
  for(const video of footage)video.addEventListener("error",()=>{
    const transport=video.closest(".rd-player")?.querySelector(".rd-transport")||id("rd-compare-play").parentElement;
    if(transport.querySelector(".rd-media-unavailable"))return;
    const note=document.createElement("span");note.className="rd-media-unavailable";note.textContent="Vídeo indisponível. O pôster continua visível.";note.setAttribute("role","status");
    transport.insertAdjacentElement("afterend",note);
  });
  schedule();
})();
