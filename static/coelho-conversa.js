(() => {
  "use strict";
  const root=document.getElementById("rd-papo");
  const dialog=document.getElementById("rp-dialog");
  if(!root || root.dataset.ready || !dialog?.showModal) return;
  root.dataset.ready="true";
  const get=sel=>root.querySelector(sel);
  const flow={
  "inicio": {
    "lead": "Oi, eu sou o Carlitto! Falou “só mais um vídeo” e já passou uma hora?",
    "title": "Tá na hora de ganhar dinheiro com as redes sociais!",
    "body": "Já assistiu a uma live e pensou “essa parte daria um corte”? Você escolhe a ideia e eu te ajudo com a edição.",
    "ask": "Por onde você quer começar?",
    "choices": [
      [
        "Quero criar meu canal",
        "canal"
      ],
      [
        "Quero vender cortes",
        "clientes"
      ],
      [
        "Já quero ver os preços",
        "oferta"
      ]
    ]
  },
  "canal": {
    "title": "Qual assunto te faz falar por horas?",
    "body": "Grava uma dica ou história sua no celular. Eu separo os trechos e coloco as legendas. Você escolhe o melhor, publica e vê o que a galera curtiu.",
    "ask": "Qual é a sua dúvida?",
    "choices": [
      [
        "Como eu monetizo?",
        "monetizar"
      ],
      [
        "Mas eu não sei editar",
        "editar"
      ]
    ]
  },
  "clientes": {
    "title": "Seu primeiro cliente pode estar no seu feed.",
    "body": "Sabe aquele criador que faz lives e quase nunca posta cortes? Peça autorização pra fazer uma amostra. Se ele curtir, ofereça um pacote semanal.",
    "ask": "Quer uma mão pra começar?",
    "choices": [
      [
        "O que eu mando pro cliente?",
        "contato"
      ],
      [
        "Mas eu não sei editar",
        "editar"
      ]
    ]
  },
  "monetizar": {
    "title": "O que faria alguém voltar pro seu canal amanhã?",
    "body": "Transforme suas dicas e histórias numa série de cortes. Quando seu canal cumprir as regras da rede, você pode pedir a monetização. A aprovação e os ganhos variam.",
    "ask": "Bora tirar o primeiro vídeo do papel?",
    "choices": [
      [
        "Me dá uma ideia",
        "ideia"
      ]
    ]
  },
  "ideia": {
    "title": "“A coisa que eu queria saber antes de começar…”",
    "body": "Completa a frase com algo que você aprendeu na prática. Conta o erro, o que aconteceu e o que faria hoje. Pronto, você já tem o que gravar.",
    "ask": "Você grava. Eu te ajudo a transformar em cortes.",
    "choices": []
  },
  "contato": {
    "title": "Eu puxaria papo assim…",
    "body": "“Oi! Vi sua última live e pensei num trecho que daria um ótimo vídeo curto. Posso fazer uma amostra com legenda pra você avaliar? Se curtir, a gente combina um pacote.”",
    "ask": "Depois que ele autorizar, use a gravação pra criar sua amostra.",
    "choices": []
  },
  "editar": {
    "title": "Ainda bem que você me chamou!",
    "body": "Você envia o vídeo e eu separo os trechos em formato vertical, com legendas em português. É só conferir, ajustar o que quiser e baixar.",
    "ask": "Bora fazer seu primeiro corte?",
    "choices": []
  },
  "oferta": {
    "title": "Bora fazer o primeiro corte?",
    "body": "Eu separo os melhores trechos e coloco as legendas. Seu saldo só conta a duração do vídeo enviado, mesmo que você baixe vários cortes.",
    "ask": "Compre uma vez e use os minutos no seu ritmo.",
    "choices": []
  }
};
  const history=["inicio"];
  const back=get(".rp-back"), choices=get(".rp-answers"), go=get(".rp-go");
  const price=get(".rp-price"), test=get(".rp-test");
  const catalog=document.getElementById("rd-catalog");
  const trial=document.getElementById("hero-trial");

  function sync(){
    const card=catalog?.querySelector('[data-oneoff-buy="starter"]')?.closest(".rd-offer");
    const value=card?.querySelector(".rd-price")?.textContent.trim();
    const units=card?.querySelector(".rd-minutes")?.textContent.trim();
    const listed=Boolean(value && units && !card.closest("[hidden]"));
    price.hidden=!listed;
    price.textContent=listed ? value+" por "+units+". Sem mensalidade. Seus minutos não vencem." : "";
    go.textContent=listed ? "Quero o Starter por "+value+" →" : "Ver pacotes →";
    test.hidden=!trial || trial.hidden || trial.disabled;
  }

  function paint(moveFocus){
    const key=history[history.length-1], item=flow[key];
    const lead=get(".rp-lead");
    lead.hidden=!item.lead;
    lead.textContent=item.lead || "";
    get(".rp-head").textContent=item.title;
    get(".rp-story").textContent=item.body;
    get(".rp-question").textContent=item.ask;
    get(".rp-question").hidden=false;
    back.hidden=history.length===1;
    choices.replaceChildren();
    for(const [label,next] of item.choices){
      const btn=document.createElement("button");
      btn.type="button";
      btn.textContent=label;
      btn.addEventListener("click",()=>{ history.push(next); paint(true); });
      choices.append(btn);
    }
    get(".rp-buy").hidden=key==="inicio";
    sync();
    if(moveFocus) {
      const first=choices.firstElementChild || go;
      first.focus({preventScroll:true});
      if(!window.matchMedia("(prefers-reduced-motion: reduce)").matches){
        get(".rp-speech").animate?.([{transform:"translateY(6px)",opacity:.7},{transform:"translateY(0)",opacity:1}],{duration:190,easing:"ease-out"});
      }
      first.scrollIntoView?.({block:"nearest",behavior:"instant"});
    }
  }
  back.addEventListener("click",()=>{if(history.length>1)history.pop();paint(true);});
  test.addEventListener("click",()=>{
    if(!trial||trial.hidden||trial.disabled)return;
    dialog.close();
    trial.click();
  });
  go.addEventListener("click",()=>dialog.close());
  get(".rp-close").addEventListener("click",()=>dialog.close());
  const seenKey="rabbit_welcome_coelho_v1";
  function showFirstVisit(){
    const params=new URLSearchParams(location.search);
    if(["auth","pacote","asaas_test","abacate_test","order_nsu"].some(k=>params.has(k)))return;
    if(dialog.open||document.querySelector("dialog[open]"))return;
    // A local presentation preference only: no identifier, user data or request.
    let preference=null;
    for(const storageName of ["localStorage","sessionStorage"]){
      try{
        const storage=window[storageName];
        if(!storage)continue;
        if(storage.getItem(seenKey)==="1")return;
        storage.setItem(seenKey,"1");
        preference=storage;
        break;
      }catch(_){}
    }
    if(!preference)return;
    try{dialog.showModal();dialog.scrollTop=0;}
    catch(_){try{preference.removeItem(seenKey);}catch(_){}}
  }
  const observer=new MutationObserver(sync);
  if(catalog) observer.observe(catalog,{childList:true,subtree:true,characterData:true,attributes:true,attributeFilter:["hidden"]});
  if(trial) observer.observe(trial,{attributes:true,attributeFilter:["hidden","disabled"]});
  paint(false);
  if(document.prerendering)document.addEventListener("prerenderingchange",showFirstVisit,{once:true});
  else showFirstVisit();
})();
