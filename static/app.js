
"use strict";
const Rabbit = (() => {
  const PLANS = [
    {code:"essencial",display_name:"Essencial",price_brl:100,included_minutes:320},
    {code:"creator",display_name:"Creator",price_brl:150,included_minutes:430},
    {code:"studio",display_name:"Pro",price_brl:250,included_minutes:null}
  ];
  const el=id=>document.getElementById(id);
  const PREVIEW_UPLOAD_LIMITS=Object.freeze({min_bytes:1024,max_bytes:200000000});
  let uploadLimits=PREVIEW_UPLOAD_LIMITS;
  function readUploadLimits(value){
    const minimum=value?.min_bytes,maximum=value?.max_bytes;
    if(!Number.isSafeInteger(minimum)||!Number.isSafeInteger(maximum)||minimum<1||maximum<minimum)return;
    uploadLimits={min_bytes:minimum,max_bytes:maximum};
  }
  const maxUploadLabel=()=>(uploadLimits.max_bytes/1000000).toLocaleString("pt-BR")+" MB";
  function checkSourceFile(file){
    if(!file||file.type!=="video/mp4"||!file.name.toLowerCase().endsWith(".mp4"))throw Error("Selecione um arquivo MP4.");
    if(file.size<uploadLimits.min_bytes)throw Error("O arquivo MP4 está vazio ou é pequeno demais.");
    if(file.size>uploadLimits.max_bytes)throw Error("Cada vídeo original pode ter até "+maxUploadLabel()+". Escolha um arquivo menor.");
  }
  const PAYMENT_RETURN_KEY="rabbit_subscription_return";
  const PAYMENT_RETURN_TTL_MS=15*60*1000;
  const ASAAS_RETURN_STATES=new Map([["1","pending"],["expired","expired"],["cancelled","cancelled"]]);
  function storedPaymentReturn(){
    try{
      const raw=sessionStorage.getItem(PAYMENT_RETURN_KEY)||"";
      const match=/^(?:(pending|expired|cancelled):)?([0-9]+)$/.exec(raw);
      const started=Number(match?.[2]);
      const age=Date.now()-started;
      if(started>0&&Number.isSafeInteger(started)&&age>=0&&age<=PAYMENT_RETURN_TTL_MS)return match[1]||"abacate";
      sessionStorage.removeItem(PAYMENT_RETURN_KEY);
    }catch(_){}
    return null;
  }
  function rememberPaymentReturn(){
    const query=new URLSearchParams(location.search);
    const asaas=query.getAll("asaas_return"), abacate=query.getAll("abacate_return");
    const state=asaas.length===1&&!abacate.length?ASAAS_RETURN_STATES.get(asaas[0])
      :abacate.length===1&&!asaas.length&&abacate[0]==="1"?"abacate":null;
    if(!state)return null;
    try{sessionStorage.setItem(PAYMENT_RETURN_KEY,(state==="abacate"?"":state+":")+Date.now());}catch(_){}
    history.replaceState({},"","/dashboard");
    return state;
  }
  function paymentReturnMessage(state,active){
    const current=active
      ?"Sua conta tem acesso ao Studio. Esta tela não é um comprovante de uma nova compra."
      :"O retorno do checkout não confirma o pagamento. Assim que a assinatura estiver ativa nesta conta, o Studio será liberado. Se acabou de pagar, aguarde e atualize o painel, sem pagar novamente.";
    if(state==="abacate")return current;
    if(state==="expired")return "Você voltou de uma sessão do Asaas sinalizada como expirada. "+current;
    if(state==="cancelled")return "Você voltou de uma sessão do Asaas sinalizada como cancelada. Isso não é cancelamento de uma assinatura ativa. "+current;
    return "Você voltou do Asaas. "+current;
  }
  let config=null, token=null,mode="login";
  let authTrigger=null, authPending=false, authEpoch=0;
  function sessionFields(x){
    if(typeof x?.access_token!=="string"||!x.access_token)return null;
    const fields={access_token:x.access_token};
    if(typeof x.refresh_token==="string"&&x.refresh_token)fields.refresh_token=x.refresh_token;
    if(Number.isFinite(x.expires_at)&&x.expires_at>0)fields.expires_at=x.expires_at;
    return fields;
  }
  function getSaved(){
    try{
      const raw=sessionStorage.getItem("rabbit_session");
      if(!raw)return null;
      const clean=sessionFields(JSON.parse(raw));
      if(!clean){sessionStorage.removeItem("rabbit_session");return null}
      const next=JSON.stringify(clean);
      if(next!==raw)sessionStorage.setItem("rabbit_session",next);
      return clean;
    }catch{return null}
  }
  function save(x){token=sessionFields(x);token?sessionStorage.setItem("rabbit_session",JSON.stringify(token)):sessionStorage.removeItem("rabbit_session")}
  function feedback(id,msg,kind=""){const v=el(id);if(!v)return;v.hidden=false;v.className="feedback "+kind;v.textContent=msg}
  function clear(id){const v=el(id);if(v){v.hidden=true;v.textContent=""}}
  function showAuth(next, trigger){
    const dialog=el("login-card");
    if(dialog.open)return;
    authTrigger=trigger;
    setMode(next);
    dialog.showModal();
    el("auth-email").focus();
  }
  function checkoutFlow(){
    if(!config)return null;
    const query=new URLSearchParams(location.search);
    if(query.get("asaas_test")==="1")return config.asaas_sandbox_enabled===true?"asaas-test":null;
    if(query.get("abacate_test")==="1")return config.billing_mode==="abacatepay_sandbox"?"abacate-test":null;
    if(config.sales_enabled!==true)return null;
    if(config.billing_mode==="asaas_public_subscription")return "asaas-live";
    return config.billing_mode==="abacatepay_subscription"?"abacate-live":null;
  }
  async function gotoCheckout(code, trigger){
    if(!PLANS.some(p=>p.code===code))return;
    if(!config){try{await initConfig()}catch(err){alert(err.message);return}}
    const flow=checkoutFlow();
    if(!flow){alert("As assinaturas ainda não estão disponíveis. Nenhuma cobrança foi iniciada.");return}
    if(!token?.access_token){
      showAuth("login",trigger);
      const hint=el("plan-hint");
      hint.textContent="Entre ou crie sua conta para contratar o plano "+PLANS.find(plan=>plan.code===code).display_name+".";
      hint.hidden=false;
      return;
    }
    if(flow==="asaas-live"){
      if(trigger?.dataset.checkoutPending==="1")return;
      if(trigger){trigger.disabled=true;trigger.dataset.checkoutPending="1";}
      try{
        const result=await request("/api/asaas/production/checkout",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({plan_code:code})});
        const target=new URL(result.checkout_url);
        if(result.pilot!==false||result.sandbox!==false||target.origin!=="https://asaas.com"
          ||target.pathname!=="/checkoutSession/show"||!/^\?id=[A-Za-z0-9_-]{4,90}$/.test(target.search)
          ||target.hash||target.username||target.password)throw Error("Destino de checkout oficial inválido");
        location.assign(target.href);
      }catch(err){alert(err.message);if(trigger){trigger.disabled=false;delete trigger.dataset.checkoutPending;}}
      return;
    }
    if(flow==="asaas-test"){
      try{
        const result=await request("/api/asaas/sandbox/checkout",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({plan_code:code})});
        const target=new URL(result.checkout_url);
        if(result.sandbox!==true||target.origin!=="https://sandbox.asaas.com"||!/^\/000\/checkoutSession\/show\/[A-Za-z0-9_-]{8,120}$/.test(target.pathname)||target.search||target.hash||target.username||target.password)throw Error("Destino de checkout de teste inválido");
        location.assign(target.href);
      }catch(err){alert(err.message)}
      return;
    }
    if(flow==="abacate-live"||flow==="abacate-test"){
      try{
        const result=await request("/api/abacatepay/checkout",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({plan_code:code})});
        const target=new URL(result.checkout_url);
        if(result.sandbox!==(flow==="abacate-test")||target.origin!=="https://app.abacatepay.com"||!/^\/pay\/bill_[A-Za-z0-9_-]{6,140}$/.test(target.pathname)||target.search||target.hash||target.username||target.password)throw Error("Destino de checkout inválido");
        location.assign(target.href);
      }catch(err){alert(err.message)}
      return;
    }
  }
  async function initConfig(){const response=await fetch("/api/config",{cache:"no-store"});if(!response.ok)throw Error("Configuração do login indisponível");config=await response.json();if(!config.supabase_url||!config.supabase_publishable_key)throw Error("Supabase não está configurado")}
  async function renew(){
    if(!token?.refresh_token||!config)throw Error("Faça login novamente.");
    const epoch=authEpoch;
    const r=await fetch(config.supabase_url+"/auth/v1/token?grant_type=refresh_token",{method:"POST",headers:{apikey:config.supabase_publishable_key,"Content-Type":"application/json"},body:JSON.stringify({refresh_token:token.refresh_token})});
    if(epoch!==authEpoch)throw Error("Sessão encerrada.");
    if(!r.ok){save(null);throw Error("Sua sessão expirou. Entre novamente.")}
    const refreshed=await r.json();if(!refreshed.expires_at && refreshed.expires_in)refreshed.expires_at=Math.floor(Date.now()/1000)+refreshed.expires_in;
    if(epoch!==authEpoch)throw Error("Sessão encerrada.");
    save(refreshed);
  }
  async function request(path,opts={},retry=true){
    if(!token?.access_token)throw Error("Faça login para continuar");
    const epoch=authEpoch;
    if(token.expires_at && token.expires_at-Date.now()/1000 < 45)await renew();
    if(epoch!==authEpoch||!token?.access_token)throw Error("Sessão encerrada.");
    let res=await fetch(path,{...opts,headers:{...(opts.headers||{}),Authorization:"Bearer "+token.access_token}});
    if(epoch!==authEpoch)throw Error("Sessão encerrada.");
    if(res.status===401&&retry&&token?.refresh_token){await renew();return request(path,opts,false)}
    const data=await res.json().catch(()=>({}));
    if(epoch!==authEpoch)throw Error("Sessão encerrada.");
    if(!res.ok){const err=Error(typeof data.detail==="string"?data.detail:"Falha na solicitação");err.status=res.status;throw err;}
    return data
  }
  // Google OAuth: authorization code + PKCE, verifier scoped to this browser tab.
  function base64url(bytes){
    let raw="";for(const n of bytes)raw+=String.fromCharCode(n);
    return btoa(raw).split("+").join("-").split("/").join("_").replace(/=+$/,"");
  }
  async function signInGoogle(){
    if(!config)await initConfig();
    if(!window.crypto?.subtle){throw Error("Login seguro requer uma conexão HTTPS")}
    const verifier=base64url(crypto.getRandomValues(new Uint8Array(48)));
    const challenge=base64url(new Uint8Array(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(verifier))));
    sessionStorage.setItem("rabbit_oauth_verifier",verifier);
    sessionStorage.setItem("rabbit_oauth_started",String(Date.now()));
    const url=new URL(config.supabase_url+"/auth/v1/authorize");
    url.searchParams.set("provider","google");
    url.searchParams.set("redirect_to",location.origin+"/auth/callback");
    url.searchParams.set("code_challenge",challenge);
    url.searchParams.set("code_challenge_method","s256");
    window.location.assign(url.toString());
  }
  async function finishGoogleOAuth(){
    const query=new URLSearchParams(location.search);
    const code=query.get("code"),error=query.get("error_description")||query.get("error");
    history.replaceState(null,"","/auth/callback");
    if(error)throw Error("Google não autorizou o login: "+error);
    const verifier=sessionStorage.getItem("rabbit_oauth_verifier");
    const started=Number(sessionStorage.getItem("rabbit_oauth_started")||"0");
    sessionStorage.removeItem("rabbit_oauth_verifier");
    sessionStorage.removeItem("rabbit_oauth_started");
    if(!code||!verifier||!started||Date.now()-started>5*60*1000){
      throw Error("Login Google expirou ou não foi iniciado nesta aba. Tente novamente.");
    }
    if(!config)await initConfig();
    const response=await fetch(config.supabase_url+"/auth/v1/token?grant_type=pkce",{
      method:"POST",
      headers:{"apikey":config.supabase_publishable_key,"Content-Type":"application/json"},
      body:JSON.stringify({auth_code:code,code_verifier:verifier})
    });
    const data=await response.json().catch(()=>({}));
    if(!response.ok||!data.access_token||!data.refresh_token){
      throw Error(data.msg||data.error_description||data.message||"Não foi possível concluir login Google");
    }
    if(!data.expires_at && data.expires_in)data.expires_at=Math.floor(Date.now()/1000)+data.expires_in;
    save(data);
    location.replace("/dashboard");
  }
  async function signIn(email,password,signup=false){
    if(!config)await initConfig();
    const path=signup?"/auth/v1/signup":"/auth/v1/token?grant_type=password";
    const response=await fetch(config.supabase_url+path,{method:"POST",headers:{apikey:config.supabase_publishable_key,"Content-Type":"application/json"},body:JSON.stringify({email,password})});
    const result=await response.json().catch(()=>({}));
    if(!response.ok)throw Error(result.msg||result.error_description||result.message||"Não foi possível autenticar");
    if(result.access_token){if(!result.expires_at && result.expires_in)result.expires_at=Math.floor(Date.now()/1000)+result.expires_in;save(result);return true}
    return false;
  }
  async function signOut(){
    const current=token?.access_token;
    authEpoch++;
    save(null);
    try{sessionStorage.removeItem(PAYMENT_RETURN_KEY);}catch(_){}
    if(config&&current){
      try{await fetch(config.supabase_url+"/auth/v1/logout",{method:"POST",headers:{apikey:config.supabase_publishable_key,Authorization:"Bearer "+current}})}catch(_){}
    }
    location.href="/";
  }
  async function recover(email){
    if(!config)await initConfig();
    const redirect=location.origin+"/auth/reset";
    const url=config.supabase_url+"/auth/v1/recover?redirect_to="+encodeURIComponent(redirect);
    const response=await fetch(url,{method:"POST",headers:{apikey:config.supabase_publishable_key,"Content-Type":"application/json"},body:JSON.stringify({email})});
    if(!response.ok)throw Error("Não foi possível solicitar a recuperação");
  }
  function setMode(next){
    mode=next;
    const recovery=next==="recovery";
    const signup=next==="signup";
    for(const name of ["login","signup"]){
      const button=el("tab-"+name);
      button.classList.toggle("active",next===name);
      button.setAttribute("aria-pressed",String(next===name));
    }
    el("auth-title").textContent=recovery?"Recupere sua senha":signup?"Crie sua conta":"Entre na sua conta";
    el("auth-description").textContent=recovery?"Informe seu e-mail para receber o link de recuperação.":signup?"Crie seu acesso ao Rabbit Design.":"Acesse seu painel Rabbit Design.";
    el("auth-submit").textContent=recovery?"Enviar link de recuperação":signup?"Criar minha conta":"Entrar na conta";
    el("auth-methods").hidden=recovery;
    el("auth-password-field").hidden=recovery;
    const password=el("auth-password");
    password.value="";
    password.disabled=recovery;
    password.required=!recovery;
    password.autocomplete=signup?"new-password":"current-password";
    el("forgot-password").hidden=next!=="login";
    el("back-to-login").hidden=!recovery;
    authMessage("");
  }
  function authMessage(message, kind=""){
    const status=el("auth-message");
    status.className=message?"feedback "+kind:"";
    status.textContent=message;
  }
  function mountAuth(){
    const form=el("auth-form");if(!form)return;
    const dialog=el("login-card");
    const email=el("auth-email");
    const submit=el("auth-submit");
    const google=el("google-login");
    const modeButtons=["tab-login","tab-signup","forgot-password","back-to-login"].map(el);
    function setPending(value){
      authPending=value;
      for(const button of [submit,google,...modeButtons])button.disabled=value;
    }
    el("auth-close").onclick=()=>dialog.close();
    let pressedBackdrop=false;
    dialog.addEventListener("pointerdown",event=>{pressedBackdrop=event.target===dialog;});
    dialog.addEventListener("click",event=>{
      if(pressedBackdrop && event.target===dialog)dialog.close();
      pressedBackdrop=false;
    });
    dialog.addEventListener("close",()=>{
      if(dialog.open)return;
      form.reset();
      authMessage("");
      el("plan-hint").hidden=true;
      const trigger=authTrigger;
      authTrigger=null;
      if(trigger?.isConnected){trigger.focus();return;}
      const plan=trigger?.dataset.planCode;
      const replacement=plan && document.querySelector('[data-plan-code="'+plan+'"]');
      (replacement||el("header-login")).focus();
    });
    dialog.addEventListener("keydown",event=>{
      if(event.key!=="Tab")return;
      const controls=[...dialog.querySelectorAll("button:not(:disabled), input:not(:disabled)")]
        .filter(control=>control.getClientRects().length);
      const first=controls[0], last=controls.at(-1);
      if(event.shiftKey && document.activeElement===first){
        event.preventDefault();
        last.focus();
      }else if(!event.shiftKey && document.activeElement===last){
        event.preventDefault();
        first.focus();
      }
    });
    el("tab-login").onclick=()=>setMode("login");
    el("tab-signup").onclick=()=>setMode("signup");
    el("forgot-password").onclick=()=>{setMode("recovery");email.focus();};
    el("back-to-login").onclick=()=>{setMode("login");email.focus();};
    form.onsubmit=async(e)=>{
      e.preventDefault();
      if(authPending)return;
      const submittedMode=mode;
      setPending(true);
      authMessage("");
      try{
        if(submittedMode==="recovery"){
          await recover(email.value.trim());
          if(dialog.open && mode===submittedMode)authMessage("Se este e-mail estiver cadastrado, enviaremos um link de recuperação.","good");
          return;
        }
        const signedIn=await signIn(email.value.trim(),el("auth-password").value,submittedMode==="signup");
        if(signedIn){location.assign("/dashboard");return;}
        if(dialog.open && mode===submittedMode){
          setMode("login");
          email.focus();
          authMessage("Confira seu e-mail de confirmação e depois entre.","good");
        }
      }catch(err){
        if(dialog.open && mode===submittedMode)authMessage(err.message,"error");
      }finally{
        setPending(false);
      }
    };
    google.onclick=async()=>{
      if(authPending)return;
      setPending(true);
      authMessage("");
      try{await signInGoogle();}
      catch(err){
        if(dialog.open)authMessage(err.message,"error");
        setPending(false);
      }
    };
    setMode("login");
  }
  function renderPlans(plans){
    const target=el("plan-grid");if(!target)return;
    target.replaceChildren();
    const list=Array.isArray(plans)?plans:PLANS;
    for(const p of list){
      if(!PLANS.some(plan=>plan.code===p.code))continue;
      const card=document.createElement("article");
      card.className="card"+(p.code==="creator"?" featured":"");
      if(p.code==="creator"){const ribbon=document.createElement("span");ribbon.className="ribbon";ribbon.textContent="MAIS ESCOLHIDO";card.append(ribbon)}
      const heading=document.createElement("h3");heading.className="card-label";heading.textContent=p.display_name;
      const price=document.createElement("div");price.className="price";price.textContent="R$ "+Number(p.price_brl).toLocaleString("pt-BR");
      const per=document.createElement("small");per.textContent=" /mês";price.append(per);
      const minutes=document.createElement("div");minutes.className="minutes";minutes.textContent=p.included_minutes===null?"Minutos ilimitados":p.included_minutes+" minutos de vídeos originais";
      const listEl=document.createElement("ul");listEl.className="features-list";
      for(const line of ["Painel com histórico e saldo",p.included_minutes===null?"Edição ilimitada durante a assinatura":"Créditos por período contratado","Acompanhamento da assinatura","Prévia: MP4 de até "+maxUploadLabel()+" por arquivo"]){const li=document.createElement("li");li.textContent=line;listEl.append(li)}
      const cta=document.createElement("button");
      cta.type="button";
      cta.className="btn "+(p.code==="creator"?"primary":"ghost")+" full";
      const flow=checkoutFlow();
      cta.disabled=!flow;
      cta.textContent=flow?(flow.endsWith("-test")?"Testar ":"Assinar ")+p.display_name:"Abertura em preparação";
      cta.dataset.planCode=p.code;
      cta.onclick=()=>gotoCheckout(p.code,cta);
      card.append(heading,price,minutes,listEl,cta);target.append(card);
    }
  }
  async function initLanding(){
    mountAuth();
    token=getSaved();
    for(const [id,authMode] of [["header-login","login"],["hero-login","signup"]]){
      const button=el(id);
      if(!button)continue;
      if(token?.access_token){
        button.firstChild.textContent="Meu painel ";
        button.removeAttribute("aria-haspopup");
        button.onclick=()=>location.assign("/dashboard");
      }else{
        button.onclick=()=>showAuth(authMode,button);
      }
    }
    if(el("login-card") && new URLSearchParams(location.search).get("auth")==="login"){
      showAuth("login",el("header-login"));
    }
    renderPlans(PLANS);
    let plans=PLANS;
    await Promise.all([
      (async()=>{try{const r=await fetch("/api/plans");const p=await r.json();if(Array.isArray(p.plans)&&p.plans.length)plans=p.plans}catch(_){}})(),
      (async()=>{try{const r=await fetch("/api/projects/upload-limits");if(r.ok)readUploadLimits(await r.json())}catch(_){}})(),
      initConfig().then(()=>{const note=el("sales-note");if(note)note.hidden=["abacate-live","asaas-live"].includes(checkoutFlow());}).catch(()=>{}),
    ]);
    const uploadNote=el("upload-note");
    if(uploadNote)uploadNote.textContent="Prévia do editor com vídeos MP4 de até "+maxUploadLabel()+" por arquivo.";
    const focusedPlan=document.activeElement?.dataset?.planCode;
    renderPlans(plans);
    if(focusedPlan)document.querySelector('[data-plan-code="'+focusedPlan+'"]')?.focus();
  }
  const dateStr=x=>{if(!x)return"—";const d=new Date(x);return Number.isNaN(d.valueOf())?"—":d.toLocaleDateString("pt-BR")};
  async function verifyReturnFromCheckout(){
    const q=new URLSearchParams(location.search);
    const order_nsu=q.get("order_nsu"),transaction_nsu=q.get("transaction_nsu"),slug=q.get("slug");
    if(!order_nsu||!transaction_nsu||!slug)return;
    history.replaceState({},"",location.pathname);
    try{
      const result=await request("/api/checkout/verify",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({order_nsu,transaction_nsu,slug})});
      if(el("payment-return")){el("payment-return").hidden=false;el("payment-return").textContent=result.status==="paid"?"Pagamento verificado pela InfinitePay. Atualize seu saldo.":"Pagamento ainda não confirmado. Nenhum crédito liberado."}
    }catch(err){if(el("payment-return")){el("payment-return").hidden=false;el("payment-return").textContent="Pagamento não confirmado: "+err.message}}
  }
  function showAsaasPilot(offer){
    const box=el("asaas-pilot"), button=el("asaas-pilot-open"), status=el("asaas-pilot-status");
    if(!box||!button||!status)return;
    box.hidden=true;
    if(!offer||offer.code!=="essencial"||offer.amount_cents!==10000)return;
    el("asaas-pilot-price").textContent="Essencial · R$ 100,00 por mês, com renovação automática.";
    box.hidden=false;
    button.onclick=async()=>{
      button.disabled=true;
      status.textContent="Criando o link privado…";
      try{
        const r=await request("/api/asaas/production/piloto/checkout",{
          method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({plan_code:"essencial"})
        },false);
        const target=new URL(r.checkout_url);
        if(r.pilot!==true||target.origin!=="https://asaas.com"||target.pathname!=="/checkoutSession/show"
            ||!/^[A-Za-z0-9_-]{4,90}$/.test(target.searchParams.get("id")||"")||target.hash
            ||Array.from(target.searchParams.keys()).join(",")!=="id")throw Error("Link do Asaas não reconhecido.");
        status.textContent="O pagamento será concluído somente no Asaas.";
        location.assign(target.href);
      }catch(e){
        status.textContent=e.status===502||e.status===409
          ?"Ainda não foi possível confirmar o link. Não tente pagar nem use outro link; avise o suporte."
          :(e.message||"Checkout temporariamente indisponível.");
        if(e.status!==502&&e.status!==409)button.disabled=false;
      }
    };
  }
  async function loadDashboardProjects(hasAccess){
    const root=el("dashboard-projects");
    if(!root)return;
    const setNote=message=>{
      const note=document.createElement("p");
      note.className="work-empty";
      note.textContent=message;
      root.replaceChildren(note);
    };
    if(!hasAccess){setNote("Os projetos ficam disponíveis quando seu acesso ao estúdio estiver ativo.");return}
    try{
      const {projects}=await request("/api/projects",{cache:"no-store"});
      if(!Array.isArray(projects))throw Error("Projetos indisponíveis");
      if(!projects.length){setNote("Nenhum projeto ainda. Envie seu primeiro MP4 no estúdio.");return}
      const states={
        draft:["Envio pendente","neutral"],uploaded:["Pronto para editar","neutral"],
        queued:["Na fila","neutral"],claimed:["Na fila","neutral"],processing:["Em edição","neutral"],
        awaiting_review:["Em revisão","neutral"],completed:["Concluído","good"],
        failed:["Falhou","warning"],partial:["Parcial","warning"],cancelled:["Cancelado","warning"]
      };
      const list=document.createElement("ul");
      list.className="work-project-list";
      for(const project of projects.slice(0,4)){
        const row=document.createElement("li"),icon=document.createElement("span"),details=document.createElement("div"),
          title=document.createElement("strong"),time=document.createElement("time"),state=document.createElement("span");
        row.className="work-project-row";icon.className="work-project-icon";details.className="work-project-text";
        icon.setAttribute("aria-hidden","true");icon.textContent="▷";
        title.textContent=typeof project?.title==="string"&&project.title?project.title:"Vídeo sem título";
        title.title=title.textContent;
        const date=new Date(project?.created_at||"");
        if(!Number.isNaN(date.valueOf())){time.dateTime=date.toISOString();time.textContent=dateStr(project.created_at)}
        details.append(title,time);
        const [label,tone]=Object.hasOwn(states,project?.status)?states[project.status]:["Salvo","neutral"];
        state.className="work-project-state";state.dataset.tone=tone;state.textContent=label;
        row.append(icon,details,state);list.append(row);
      }
      root.replaceChildren(list);
    }catch{
      setNote("Não foi possível carregar seus projetos. Atualize o painel ou abra o estúdio.");
    }
  }
  async function initDashboard(){
    const returned=rememberPaymentReturn()||storedPaymentReturn();
    const login=()=>location.replace(returned?"/?auth=login":"/");
    token=getSaved();
    if(!token?.access_token){login();return}
    if(returned&&returned!=="abacate"&&el("dashboard-plan-link"))el("dashboard-plan-link").hidden=true;
    let showLegacy=false;
    const logout=el("logout");if(logout)logout.onclick=signOut;
    const refresh=el("refresh-dashboard");if(refresh)refresh.onclick=()=>location.reload();
    try{
      await initConfig();
      showLegacy=config.billing_mode==="infinitepay_recurring_manual_reconciliation";
      if(!returned)await verifyReturnFromCheckout();
      const me=await request("/api/me",{cache:"no-store"});
      showAsaasPilot(!returned&&me.subscription_active===false?me.asaas_pilot:null);
      const notice=el("payment-return");
      if(returned&&notice){
        notice.hidden=false;
        notice.textContent=paymentReturnMessage(returned,me.subscription_active===true);
      }
      for(const id of ["legacy-claim-nav","solicitacoes","legacy-claim-history"])if(el(id))el(id).hidden=!showLegacy;
      if(el("account-email"))el("account-email").textContent=me.email||"Conta conectada";
      if(el("account-plan"))el("account-plan").textContent=me.owner_preview===true?"Cortesia":PLANS.find(p=>p.code===me.plan)?.display_name||me.plan||"Sem assinatura";
      if(el("admin-navigation"))el("admin-navigation").hidden=me.admin_access!==true;
      if(el("account-balance"))el("account-balance").textContent=me.unlimited_minutes?"Ilimitados":String(me.available_minutes||0);
      if(el("account-expiry"))el("account-expiry").textContent=dateStr(me.period_end);
      if(el("account-status")){
        el("account-status").className="status "+(me.subscription_active?"success":"danger");
        el("account-status").textContent=me.subscription_active?(me.owner_preview===true?"Acesso de cortesia. Sem cobrança ou renovação.":"Assinatura confirmada."):"Assinatura não confirmada ou expirada. O editor permanece bloqueado.";
      }
      if(el("studio-entry"))el("studio-entry").hidden=!me.subscription_active;
      const uploadState=el("upload-state");
      if(uploadState){
        uploadState.textContent=!me.subscription_active
          ?"O estúdio é liberado quando seu plano estiver ativo."
          :me.editing_engine_online===true
          ?"O editor está disponível. Abra o estúdio para enviar um MP4 e gerar cortes."
          :"Seu plano está ativo, mas o editor está temporariamente indisponível. Tente novamente mais tarde.";
      }
      void loadDashboardProjects(me.subscription_active===true);
      const claims=showLegacy?await request("/api/payment-claims").catch(()=>null):null;
      const root=el("claim-list");if(root&&showLegacy){root.replaceChildren();if(!claims)root.textContent="Não foi possível consultar o histórico.";else if(!claims.claims?.length)root.textContent="Nenhuma solicitação enviada.";else for(const c of claims.claims){const line=document.createElement("div");line.className="list-item";line.textContent=(c.plan_code==="studio"?"PRO":c.plan_code.toUpperCase())+" · "+(c.status==="pending"?"Em conferência":c.status==="approved"?"Aprovado":"Rejeitado")+" · "+dateStr(c.created_at);root.append(line)}}
    }catch(err){if(returned&&(err.status===401||!token?.access_token)){save(null);login();return}if(el("account-status")){el("account-status").className="status danger";el("account-status").textContent="Não foi possível validar sua sessão: "+err.message}if(el("dashboard-projects"))el("dashboard-projects").textContent="Atualize o painel para consultar os seus projetos.";if(el("upload-state"))el("upload-state").textContent="Atualize o painel para verificar o acesso ao editor."}
    const form=el("claim-form");
    if(form&&showLegacy)form.onsubmit=async(e)=>{
      e.preventDefault();const b=el("claim-submit");b.disabled=true;
      try{
        const result=await request("/api/payment-claims",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({plan_code:el("claim-plan").value,reference:el("claim-ref").value.trim()})});
        feedback("claim-message",result.message,"good");el("claim-ref").value="";setTimeout(()=>location.reload(),900);
      }catch(err){feedback("claim-message",err.message,"error")}finally{b.disabled=false}
    };
  }

  async function initStudio(){
    token=getSaved();if(!token?.access_token){location.replace("/");return}
    const status=el("studio-status"),list=el("studio-projects");
    try{
      await initConfig();
      const me=await request("/api/me");
      if(!me.subscription_active){status.className="status danger";status.textContent="Sua assinatura não está ativa. Faça a confirmação do pagamento antes de enviar vídeos.";el("upload-btn").disabled=true;if(typeof ClipSocial!=="undefined")ClipSocial.allowRevoke();return}
      const data=await request("/api/projects");
      readUploadLimits(data.upload_limits);
      const fileLabel=document.querySelector('label[for="project-file"]');
      if(fileLabel)fileLabel.textContent="Vídeo original (MP4, até "+maxUploadLabel()+" por arquivo)";
      status.className="status "+(data.worker_online?"success":"");
      status.textContent=data.worker_online?"Estúdio disponível para gerar cortes.":"Armazenamento privado disponível. A edição está temporariamente indisponível.";
      await refreshStudio();
    }catch(err){status.className="status danger";status.textContent=err.message;el("upload-btn").disabled=true}
    if(typeof ClipStudio!=="undefined")ClipStudio.setup();
    if(typeof ClipSocial!=="undefined")ClipSocial.setup();
    const form=el("project-form");
    const layout=el("project-layout");
    const lowerInput=el("lower-file");
    let draft=null;
    async function uploadPart(url,file,label){
      const response=await fetch(url,{method:"POST",headers:{apikey:config.supabase_publishable_key,Authorization:"Bearer "+token.access_token,"Content-Type":file.type,"x-upsert":"false"},body:file});
      if(response.ok)return;
      const failure=await response.json().catch(()=>({}));
      // A lost response can leave this exact file in our existing draft.
      // Finalization checks its server-side size before allowing the job to queue.
      if(failure.error==="Duplicate" || failure.code==="ResourceAlreadyExists")return;
      if(response.status===413 || Number(failure.statusCode)===413)throw Error(label+" excede o limite de "+maxUploadLabel()+".");
      throw Error("Falha no envio. Confira a conexão e tente novamente.");
    }
    async function uploadFile(url,parts,file,label,progress){
      if(!parts?.length){await uploadPart(url,file,label);return;}
      while(progress.index<parts.length){
        const part=parts[progress.index];
        feedback("upload-message",label+" · parte "+(progress.index+1)+" de "+parts.length);
        const end=progress.offset+part.size;
        await uploadPart(part.url,file.slice(progress.offset,end,"application/octet-stream"),label);
        progress.offset=end;
        progress.index++;
      }
    }
    function syncLayout(){
      const split=["split","broll"].includes(layout.value);
      const broll=layout.value==="broll";
      el("lower-field").hidden=!split;
      if(el("webcam-field"))el("webcam-field").hidden=layout.value!=="gameplay";
      lowerInput.required=split;
      lowerInput.disabled=!split;
      const mediaLabel=document.querySelector('label[for="lower-file"]');
      if(mediaLabel)mediaLabel.textContent=broll?"Vídeo ou imagem de apoio":"Vídeo ou imagem para a parte de baixo";
      el("layout-hint").textContent=broll?"A mídia aparece em tela cheia por até quatro segundos durante o corte, mantendo o áudio original.":split
        ?"O vídeo principal ocupa os 45% superiores. A mídia escolhida preenche a parte de baixo."
        :layout.value==="gameplay"?"A webcam ocupa a parte superior e o jogo fica embaixo. Se a detecção automática for incerta, o editor preserva a tela inteira.": "O corte preenche a tela vertical em 9:16 e acompanha o rosto. Sem um rosto detectado, o enquadramento volta ao centro.";
    }
    if(layout){layout.onchange=syncLayout;syncLayout();}
    form.onsubmit=async(e)=>{
      e.preventDefault();
      const button=el("upload-btn");button.disabled=true;
      const file=el("project-file").files[0];
      try{
        checkSourceFile(file);
        const needsMedia=["split","broll"].includes(layout?.value);
        const lower=needsMedia?lowerInput.files[0]:null;
        const lowerTypes={"video/mp4":"mp4","image/jpeg":"jpg","image/png":"png","image/webp":"webp"};
        if(needsMedia && (!lower || !lowerTypes[lower.type] || lower.size<1 || lower.size>uploadLimits.max_bytes)){
          throw Error("Selecione uma imagem JPG, PNG ou WebP ou um vídeo MP4 de até "+maxUploadLabel()+".");
        }
        feedback("upload-message","Criando projeto protegido...");
        const title=el("project-title").value.trim();
        const settings=typeof ClipStudio==="undefined"?null:ClipStudio.readSettings();
        const music=el("music")?.files[0];
        if(music && (!/\.mp3$/i.test(music.name)||music.size<1||music.size>32000000))throw Error("Escolha uma trilha MP3 de até 32 MB.");
        const settingsKey=JSON.stringify(settings);
        if(!draft || draft.source!==file || draft.lower!==lower || draft.title!==title || draft.music!==music || draft.settingsKey!==settingsKey){
          const project=await request("/api/projects",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({title,studio_settings:settings,music_bytes:music?.size,source_size_bytes:file.size,lower_media_ext:lower?lowerTypes[lower.type]:null,lower_size_bytes:lower?.size})});
          draft={project,source:file,lower,title,music,settingsKey,sourceUploaded:false,lowerUploaded:false,sourceProgress:{index:0,offset:0},lowerProgress:{index:0,offset:0}};
        }
        const project=draft.project;
        readUploadLimits(project);
        checkSourceFile(file);
        if(!draft.sourceUploaded){
          feedback("upload-message","Enviando arquivo para a pasta privada...");
          await uploadFile(project.storage_url,project.source_parts,file,"O vídeo original",draft.sourceProgress);
          draft.sourceUploaded=true;
        }
        if(lower && !draft.lowerUploaded){
          feedback("upload-message","Enviando a mídia da parte de baixo...");
          if(!project.lower_storage_url)throw Error("O servidor não disponibilizou o envio da mídia inferior.");
          await uploadFile(project.lower_storage_url,project.lower_parts,lower,"A mídia inferior",draft.lowerProgress);
          draft.lowerUploaded=true;
        }
        if(music && !draft.musicUploaded){
          feedback("upload-message","Enviando a trilha sonora…");
          await uploadPart(project.music_url,music.slice(0,music.size,"audio/mpeg"),"A trilha");
          draft.musicUploaded=true;
        }
        await request("/api/projects/"+project.id+"/upload-complete",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({source_size_bytes:file.size,lower_size_bytes:lower?.size})});
        feedback("upload-message","Projeto salvo. Use Gerar cortes com IA na lista de projetos.","good");
        draft=null;
        form.reset();if(layout)syncLayout();await refreshStudio();
      }catch(err){feedback("upload-message",err.message,"error")}finally{button.disabled=false}
    };
    if(el("refresh-studio"))el("refresh-studio").onclick=()=>refreshStudio().catch(err=>feedback("upload-message",err.message,"error"));
    if(typeof window!=="undefined" && typeof window.setInterval==="function"){
      const timer=window.setInterval(()=>{if(!document.hidden && studioBusy)refreshStudio().catch(()=>{});},12000);
      window.addEventListener("pagehide",()=>clearInterval(timer),{once:true});
    }
    if(el("logout"))el("logout").onclick=signOut;
  }
  let studioBusy=false, studioRefresh=0;
  async function refreshStudio(){
    const turn=++studioRefresh;
    const p=await request("/api/projects");
    const jobs=await request("/api/jobs");
    const outputs=await request("/api/outputs");
    if(turn!==studioRefresh)return;
    const names=new Map(p.projects.map(project=>[project.id,project.title]));
    studioBusy=jobs.jobs.some(j=>["queued","processing","claimed"].includes(j.status));
    const root=el("studio-projects");root.replaceChildren();
    if(!p.projects.length)root.textContent="Nenhum projeto criado.";
    for(const project of p.projects){
      const line=document.createElement("div");line.className="list-item";
      const label=document.createElement("strong");const cfg=project.studio_settings;
      label.textContent=project.title+" · "+(cfg?ClipStudio.layouts[cfg.layout]:project.lower_media_ext?"Tela dividida":"Smart Face")+" · "+(typeof ClipStudio==="undefined"?project.status:ClipStudio.states[project.status]||project.status);
      if(cfg)label.append(" · até "+cfg.requested_clips+" corte(s)");
      line.append(label);
      if(project.status==="uploaded"&&p.worker_online){
        const button=document.createElement("button");button.className="btn ghost sm";button.textContent="Gerar cortes com IA";
        button.onclick=async()=>{
          button.disabled=true;
          try{
            const result=await request("/api/projects/"+project.id+"/queue",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({requested_clips:cfg?.requested_clips||Number(el("clip-count").value),clip_duration_target:cfg?.clip_duration_target||80})});
            feedback("upload-message","Trabalho criado: "+result.job_id,"good");await refreshStudio();
          }catch(err){feedback("upload-message",err.message,"error")}finally{button.disabled=false}
        };line.append(button);
      }
      if(cfg)line.append(ClipStudio.button("Reutilizar ajustes",()=>ClipStudio.useSettings(cfg)));
      root.append(line)
    }
    const j=el("studio-jobs");j.replaceChildren();
    if(!jobs.jobs.length)j.textContent="Nenhum trabalho solicitado.";
    for(const item of jobs.jobs){
      const line=document.createElement("div");line.className="list-item";
      line.textContent=(names.get(item.project_id)||"Projeto")+" · "+(ClipStudio.states[item.status]||item.status)+" · "+item.progress+"%"+(item.error_message?" · "+item.error_message:"");
      if(item.status==="awaiting_review")line.append(ClipStudio.button("Revisar trechos",()=>ClipStudio.openPlan(item,request,refreshStudio)));
      j.append(line);
    }
    const o=el("studio-outputs");o.replaceChildren();
    if(!outputs.outputs.length)o.textContent="Nenhum corte disponível.";
    for(const item of outputs.outputs){
      const line=document.createElement("div");line.className="list-item";
      const label=document.createElement("strong");label.textContent=(names.get(item.project_id)||"Corte")+" · "+Math.round(item.duration_seconds)+" s";
      line.append(label, ClipStudio.button("Revisar e baixar",()=>ClipStudio.openOutput(item,request)));o.append(line);
    }
  }
  async function initAdmin(){
    const status=el("admin-status"), overview=el("admin-overview"), login=el("admin-login");
    const refresh=el("admin-refresh"), logout=el("logout");
    const states=["queued","processing","completed","failed","partial","cancelled"];
    const probeButton=el("admin-asaas-probe"), probeResult=el("admin-asaas-probe-result");
    const sellerSection=el("dados-vendedor"), sellerForm=el("admin-seller-form");
    const sellerStatus=el("admin-seller-status"), sellerWithdraw=el("admin-seller-withdraw");
    const sellerSubmit=el("admin-seller-submit");
    let generation=0, probeRunning=false, sellerRunning=false;
    function drawSeller(state){
      if(!sellerSection||!sellerForm)return;
      sellerSection.hidden=false;
      sellerForm.hidden=!state?.address_ready;
      sellerWithdraw.hidden=!state?.published;
      sellerStatus.textContent=state?.published
        ?"Identificação publicada. O formulário não exibe o CPF salvo."
        :state?.address_ready?"Nome e CPF ainda não foram publicados.":"Dados do vendedor indisponíveis. Atualize o painel e tente de novo.";
    }
    async function checkSeller(turn){
      if(!sellerSection)return;
      try{
        const data=await request("/api/admin/seller-identity",{cache:"no-store",credentials:"omit",redirect:"error"});
        if(turn===generation&&!overview.hidden)drawSeller(data);
      }catch{
        if(turn===generation&&!overview.hidden)drawSeller(null);
      }
    }
    async function changeSeller(method,body){
      if(sellerRunning||overview.hidden||sellerSection.hidden)return;
      const turn=generation;
      sellerRunning=true;sellerSubmit.disabled=true;sellerWithdraw.disabled=true;
      sellerForm.reset?.();
      sellerStatus.textContent=method==="POST"?"Publicando os dados autorizados…":"Retirando identificação…";
      try{
        const r=await request("/api/admin/seller-identity",{method,credentials:"omit",redirect:"error",
          ...(body?{headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}:{})});
        if(turn===generation)drawSeller({published:r.published===true,address_ready:true});
      }catch(err){
        if(turn===generation)sellerStatus.textContent=err.status===422
          ?"Confira o nome completo, o CPF e a autorização de publicação."
          :"Não foi possível confirmar a alteração. Atualize o painel para verificar o status.";
      }finally{
        sellerRunning=false;sellerSubmit.disabled=false;sellerWithdraw.disabled=false;
      }
    }
    if(sellerForm&&sellerWithdraw){
      sellerForm.onsubmit=e=>{
        e.preventDefault();
        if(sellerForm.hidden||!el("admin-seller-consent").checked)return;
        return changeSeller("POST",{full_name:el("admin-seller-name").value,
          cpf:el("admin-seller-cpf").value,consent_to_publication:true});
      };
      sellerWithdraw.onclick=()=>{
        if(sellerWithdraw.hidden||sellerRunning)return;
        if(confirm("Retirar seu nome e CPF do site? Novos checkouts oficiais ficarão indisponíveis."))return changeSeller("DELETE");
      };
    }
    function clearOverview(){
      overview.hidden=true;
      if(sellerForm){sellerForm.reset?.();sellerForm.hidden=true;}
      if(sellerSection)sellerSection.hidden=true;
      if(probeResult){probeResult.hidden=true;probeResult.textContent="";}
      if(probeButton)probeButton.disabled=probeRunning;
      for(const id of ["worker","sales",...states])el("admin-"+id).textContent="—";
    }
    function announce(text, kind=""){
      status.className=kind?"status "+kind:"status";
      status.textContent=text;
    }
    async function load(){
      const turn=++generation;
      clearOverview();
      token=getSaved();
      const hasSession=typeof token?.access_token==="string"&&token.access_token.length>0;
      logout.hidden=!hasSession;
      login.hidden=hasSession;
      refresh.hidden=!hasSession;
      if(!hasSession){
        announce("Entre no Rabbit com a conta profissional autorizada e volte a este endereço.");
        return;
      }
      refresh.disabled=true;
      announce("Verificando o acesso administrativo...");
      try{
        await initConfig();
        if(turn!==generation)return;
        const r=await request("/api/admin/overview",{cache:"no-store",credentials:"omit",redirect:"error"});
        if(turn!==generation)return;
        if(typeof r?.worker_online!=="boolean"||typeof r?.sales_enabled!=="boolean"||r?.jobs_window_hours!==24||
          !states.every(key=>Number.isSafeInteger(r.jobs?.[key])&&r.jobs[key]>=0))throw Error("Invalid overview");
        el("admin-worker").textContent=r.worker_online?"Disponível":"Indisponível";
        el("admin-sales").textContent=r.sales_enabled?"Habilitadas":"Desativadas";
        for(const key of states)el("admin-"+key).textContent=String(r.jobs[key]);
        overview.hidden=false;
        announce("Acesso administrativo confirmado.","success");
        void checkSeller(turn);
      }catch{
        if(turn!==generation)return;
        clearOverview();
        login.hidden=false;
        announce("Não foi possível abrir este painel. Confira se está na conta profissional autorizada ou tente atualizar.","danger");
      }finally{
        if(turn===generation)refresh.disabled=false;
      }
    }
    function scrub(){
      generation++;
      clearOverview();
      announce("Verificando o acesso administrativo...");
    }
    refresh.onclick=load;
    logout.onclick=()=>{
      scrub();
      refresh.disabled=true;
      return signOut();
    };

    if(probeButton&&probeResult)probeButton.onclick=async()=>{
      if(probeRunning||overview.hidden)return;
      const turn=generation;
      probeRunning=true;probeButton.disabled=true;
      probeResult.hidden=false;
      probeResult.textContent="Consultando o ambiente de testes do Asaas…";
      try{
        const r=await request("/api/admin/asaas-sandbox-contract",{method:"POST",credentials:"omit",redirect:"error"});
        if(turn!==generation)return;
        const messages={
          accepted:"Checkout aceito no Asaas de teste, sem cobrança.",
          auth:"Asaas de teste recusou a autenticação.",
          end_date:"Asaas de teste recusou a configuração da data final.",
          due_date:"Asaas de teste recusou a data da primeira cobrança.",
          rejected:"Asaas de teste recusou o formato do checkout.",
          uncertain:"A sessão não pôde ser confirmada. Não repita sem conferir o Asaas."
        };
        const msg=Object.hasOwn(messages,r?.result)?messages[r.result]:messages.uncertain;
        probeResult.textContent=msg+(r?.result==="accepted"
          ?(r.recurring_without_end_date===true?" Recorrência mensal sem data final confirmada na resposta.":" A resposta não confirmou recorrência sem data final.")
             +(r.canceled===true?" Sessão de teste cancelada.":" Cancelamento não confirmado; a sessão tem validade de 30 minutos.")
          :"");
      }catch(err){
        if(turn===generation)probeResult.textContent=err.status===429
          ?"Já foi feita uma tentativa recentemente. Aguarde alguns minutos."
          :"Não foi possível iniciar a validação segura. Nenhuma compra foi iniciada no Rabbit.";
      }finally{
        probeRunning=false;
        if(probeButton)probeButton.disabled=false;
      }
    };
    window.addEventListener("pagehide",scrub);
    window.addEventListener("pageshow",event=>{if(event.persisted)void load();});
    await load();
  }

  return {initLanding,initDashboard,initStudio,initAdmin,finishGoogleOAuth,save,request,initConfig};
})();
document.addEventListener("DOMContentLoaded",()=>{
  const page=document.body.dataset.page;
  if(page==="home")Rabbit.initLanding();
  if(page==="dashboard")Rabbit.initDashboard();
  if(page==="admin")Rabbit.initAdmin();
  if(page==="studio")Rabbit.initStudio();
  if(page==="auth-callback")Rabbit.finishGoogleOAuth().catch(err=>{const target=document.getElementById("callback-status");if(target){target.className="status danger";target.textContent=err.message+" Volte à página inicial e tente novamente."}});
});
