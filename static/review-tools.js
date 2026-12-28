/* Review stays within the approved plan. Suggestions are advisory; only a user click changes a trim. */
const RabbitReviewTools=(()=>{
  "use strict";
  const fold=s=>s.normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu," ").trim();
  const depends=/^(?:oi|ola|bom dia|boa tarde|boa noite|fala galera|e ai|seja bem vindo|sejam bem vindos|antes de comecar|inscreva|curte|entao|porem|mas|porque|por isso|tipo|pois|assim|ele|ela|eles|elas|isso|essa|esse|ai|sim|e|so que|ne|aham|bom pessoal|como eu disse)\b/;
  const filler=/^(?:gente|galera|pessoal|bom|beleza|tudo bem|tudo bom|legal|obrigado|obrigada|valeu|tamo junto|meu deus|nao e|nao sei|voce sabe|com certeza|prazer em conhecer)\b/;
  const stopWords=new Set("voce voces uma para pelo pela por nosso nossa que com das dos como quando isso tem tinha meu esse essa foi mais muito fazer seu sua nos ate aos vim".split(" "));
  function suggest(lines,end){
    if(!Number.isSafeInteger(end))return [];
    const pool=[];
    for(const [i,line] of lines.entries()){
      const {start_ms:a,end_ms:b,text,check}=line;
      if(check||!Number.isSafeInteger(a)||!Number.isSafeInteger(b)||b<=a||b>end||
          end-a<15000||end-a>90000||typeof text!=="string"||text.length>210)continue;
      const phrase=fold(text),words=phrase.split(" ");
      if(words.length<4||words.length>32||depends.test(phrase)||filler.test(phrase))continue;
      const prior=lines[i-1];
      if(prior&&(prior.end_ms>a||(!/[.!?…]["'”’)]?\s*$/.test(prior.text)&&a-prior.end_ms<550)))continue;
      if(!/[.!?]["'”’)]?\s*$/.test(text)||/\b(?:de|se|para|por|com|mas|que|e|ou|porque|quando)$/.test(phrase))continue;
      const question=/\?["'”’)]?\s*$/.test(text);
      const next=lines[i+1];
      if(question&&(!next||next.start_ms<b||next.start_ms-b>4000||next.end_ms>end||next.check||
          fold(next.text).split(" ").length<3||/\?\s*$/.test(next.text)))continue;
      const turn=/\b(?:ate que|de repente|do nada|virou|mudou|inesperado|contrario|ninguem imaginava|acabou|deu errado|deu certo|na verdade|mas|so que)\b/.test(phrase);
      const fact=/\b\d+\b|\b(?:dobrou|triplicou|milhao|milhoes|reais|por cento)\b/.test(phrase);
      const story=/\b(?:eu|minha|meu|quando|decidi|perdi|ganhei|comecei|aprendi|descobri|quase|consegui|lembro)\b/.test(phrase);
      const advice=/\b(?:erro|segredo|evite|nunca|precisa|aprenda|dica|pare de|primeiro passo|jeito|melhor forma)\b/.test(phrase);
      const label=question?"Pergunta":turn?"Virada":fact?"Dado concreto":advice?"Conselho":story?"Relato":null;
      if(!label)continue;
      const terms=new Set(words.filter(w=>!stopWords.has(w)&&(w.length>2||/\d/.test(w))));
      if(terms.size<2)continue;
      const points=(question||turn?4:3)+(words.length<=16?2:0)+(b-a<=5500?2:0)+(fact&&label!=="Dado concreto"?1:0);
      pool.push({line,label,terms,points});
    }
    // Choose distinct, compact, well-formed openings without inventing a retention score.
    const picks=[],used=new Set();
    while(picks.length<3){
      let best=null,highest=-Infinity;
      for(const item of pool){
        if(picks.includes(item))continue;
        let similarity=0;
        for(const p of picks){
          if(Math.abs(p.line.start_ms-item.line.start_ms)<2800){similarity=1;break}
          const shared=[...item.terms].filter(w=>p.terms.has(w)).length;
          similarity=Math.max(similarity,shared/(item.terms.size+p.terms.size-shared));
        }
        if(similarity>=.68)continue;
        const score=item.points-(used.has(item.label)?4:0)-similarity*3;
        if(score>highest){highest=score;best=item}
      }
      if(!best)break;
      picks.push(best);used.add(best.label);
    }
    return picks.map(({line,label})=>({line,label}));
  }

  // Only the latest reviewed upload is retained in this tab. Never cache file data on disk.
  let local=null,active=null;
  function stop(){
    if(active)active.dispose();
    active=null;
  }
  function clear(projectId){
    if(projectId&&local?.id!==projectId)return;
    stop();local=null;
  }
  function remember(id,file){
    if(!id||!file)return;
    stop();local={id,file};
  }
  if(typeof window!=="undefined"){
    window.addEventListener("pagehide",()=>clear());
    window.addEventListener("hashchange",stop);
    document.addEventListener("visibilitychange",()=>{if(document.hidden)stop()});
  }
  function make(tag,text,cls){
    const e=document.createElement(tag);
    if(text)e.textContent=text;
    if(cls)e.className=cls;
    return e;
  }
  function action(text,click){
    const b=make("button",text,"btn ghost sm");
    b.type="button";b.onclick=click;return b;
  }
  function preview(project,from,to,index){
    const {id,source_size_bytes:size}=project;
    const panel=make("div","","original-preview");
    const actions=make("div","","studio-actions"),stage=make("div","","original-stage");
    const notice=make("p","","original-notice");notice.setAttribute("role","status");
    const picker=make("input");picker.type="file";picker.accept=".mp4,video/mp4";picker.hidden=true;
    const select=action("Selecionar original",()=>{picker.value="";picker.click()});
    const begin=action("Ver início · 5 s",()=>play(false));
    const last=action("Ver final · 5 s",()=>play(true));
    const pause=action("Parar prévia",stop);pause.hidden=true;
    for(const control of [begin,last,select])control.setAttribute("aria-label",control.textContent+" do corte "+(index+1));
    function refresh(){
      select.textContent=local?.id===id?"Trocar original":"Selecionar original";
      select.setAttribute("aria-label",select.textContent+" do corte "+(index+1));
    }
    refresh();
    function reset(){
      if(active?.panel===panel)stop();
      notice.textContent="";refresh();
    }
    picker.onchange=()=>{
      const file=picker.files?.[0];picker.value="";
      if(!file)return;
      if(!file.size||!(/\.mp4$/i.test(file.name)||file.type==="video/mp4")||(size&&file.size!==size)){
        notice.textContent="Escolha o mesmo MP4 enviado neste projeto. Confira o formato e o tamanho.";return;
      }
      remember(id,file);refresh();
      notice.textContent="Arquivo local selecionado. Confira se é a mesma gravação e escolha o início ou o final.";
    };
    function play(tail){
      stop();refresh();
      const a=from.valueAsNumber,b=to.valueAsNumber;
      if(!Number.isFinite(a)||!Number.isFinite(b)||Math.round((b-a)*1000)<15000||
          Math.round((b-a)*1000)>90000||!from.checkValidity()||!to.checkValidity()){
        notice.textContent="Ajuste o trecho para ficar entre 15 e 90 segundos.";return;
      }
      if(local?.id!==id){
        notice.textContent="Selecione o MP4 original neste aparelho e toque novamente na prévia. O arquivo fica neste dispositivo.";
        select.onclick();return;
      }
      const start=tail?b-5:a,end=tail?b:a+5;
      const video=make("video"),url=URL.createObjectURL(local.file);
      let frame=0,closed=false;
      function dispose(){
        if(closed)return;
        closed=true;cancelAnimationFrame(frame);
        video.pause();video.removeAttribute("src");video.load();
        URL.revokeObjectURL(url);stage.replaceChildren();pause.hidden=true;notice.textContent="";
        if(active?.panel===panel)active=null;
      }
      active={panel,dispose};
      function fail(msg){if(!closed){dispose();notice.textContent=msg}}
      function check(){
        if(closed||video.seeking||video.readyState<1)return;
        if(video.currentTime>=end){dispose();return}
        if(video.currentTime<start-.12)video.currentTime=start;
      }
      function tick(){check();if(!closed)frame=requestAnimationFrame(tick)}
      video.playsInline=true;video.preload="auto";
      video.setAttribute("aria-label","Prévia do vídeo original");
      video.onloadedmetadata=()=>{
        if(closed)return;
        if(!Number.isFinite(video.duration)||video.duration+.1<b){
          fail("O arquivo parece ser mais curto que o trecho. Confira o original.");return;
        }
        video.currentTime=start;
      };
      video.onplaying=()=>{if(!closed){notice.textContent=tail?"Últimos 5 s do original":"Primeiros 5 s do original";check()}};
      video.ontimeupdate=check;video.onended=dispose;
      video.onerror=()=>fail("Não foi possível reproduzir este MP4. Confira o original ou use a transcrição.");
      stage.replaceChildren(video);pause.hidden=false;
      notice.textContent="Abrindo a gravação local…";
      video.src=url;
      // Set default playback position and request play during the same user gesture on mobile.
      try{
        video.currentTime=start;
        frame=requestAnimationFrame(tick);
        video.play().catch(()=>fail("Reprodução indisponível. Confira o MP4 e tente de novo."));
      }catch{fail("O navegador não conseguiu abrir o vídeo. Use a transcrição.")}
    }
    actions.append(begin,last,pause,select);
    panel.append(make("small","Prévia do original neste aparelho, antes das legendas e da edição."),actions,stage,notice,picker);
    return {panel,reset};
  }
  return {suggest,preview,stop,remember,clear};
})();
