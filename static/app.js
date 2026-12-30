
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
    uploadLimits={min_bytes:minimum,max_bytes:maximum,resumable_large:value.resumable_large===true,large_after:value.large_after};
    return true;
  }
  const maxUploadLabel=()=>uploadLimits.max_bytes>=2000000000?"2 GB":(uploadLimits.max_bytes/1000000).toLocaleString("pt-BR")+" MB";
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
      const match=/^(pending|expired|cancelled):([0-9]+)$/.exec(raw);
      const started=Number(match?.[2]);
      const age=Date.now()-started;
      if(started>0&&Number.isSafeInteger(started)&&age>=0&&age<=PAYMENT_RETURN_TTL_MS)return match[1];
      sessionStorage.removeItem(PAYMENT_RETURN_KEY);
    }catch(_){}
    return null;
  }
  function rememberPaymentReturn(){
    const query=new URLSearchParams(location.search);
    const asaas=query.getAll("asaas_return"), abacate=query.getAll("abacate_return");
    const state=asaas.length===1&&!abacate.length?ASAAS_RETURN_STATES.get(asaas[0]):null;
    if(!state)return null;
    try{sessionStorage.setItem(PAYMENT_RETURN_KEY,state+":"+Date.now());}catch(_){}
    history.replaceState({},"","/dashboard");
    return state;
  }
  function paymentReturnMessage(state,active){
    const current=active
      ?"Sua conta tem acesso ao Studio. Esta tela não é um comprovante de uma nova compra."
      :"O retorno do checkout não confirma o pagamento. Assim que a assinatura estiver ativa nesta conta, o Studio será liberado. Se acabou de pagar, aguarde e atualize o painel, sem pagar novamente.";
    if(state==="expired")return "Você voltou de uma sessão do Asaas sinalizada como expirada. "+current;
    if(state==="cancelled")return "Você voltou de uma sessão do Asaas sinalizada como cancelada. Isso não é cancelamento de uma assinatura ativa. "+current;
    return "Você voltou do Asaas. "+current;
  }
  const STUDIO_UPLOAD="/studio#project-form";
  const UPLOAD_LOGIN="/?auth=login&entry=studio-upload";
  function isUploadLogin(){
    const query=new URLSearchParams(location.search);
    return query.get("auth")==="login"&&query.get("entry")==="studio-upload";
  }
  const isFirstCutLogin=()=>{
    const p=new URLSearchParams(location.search);
    return ["login","signup"].includes(p.get("auth"))&&p.getAll("entry").length===1&&p.get("entry")==="primeiro-corte";
  };
  const ONEOFF_ENTRY="/dashboard#oneoff-checkout";
  const ONEOFF_LOGIN="/?auth=login&entry=oneoff";
  const isOneoffLogin=()=>new URLSearchParams(location.search).get("auth")==="login"&&new URLSearchParams(location.search).get("entry")==="oneoff";
  const PARTNERS_LOGIN="/?auth=login&entry=partners";
  const isPartnersLogin=()=>new URLSearchParams(location.search).get("auth")==="login"&&new URLSearchParams(location.search).get("entry")==="partners";
  const PARTNERS_ADMIN_LOGIN="/?auth=login&entry=partners&admin=1";
  const partnersLoginPath=()=>new URLSearchParams(location.search).get("admin")==="1"?PARTNERS_ADMIN_LOGIN:PARTNERS_LOGIN;
  const partnersPath=()=>new URLSearchParams(location.search).get("admin")==="1"?"/parceiros?admin=1":"/parceiros";
  const postLoginPath=()=>isUploadLogin()||isFirstCutLogin()?STUDIO_UPLOAD:isOneoffLogin()?ONEOFF_ENTRY:isPartnersLogin()?partnersPath():"/dashboard";
  const COUPON_KEY="rabbit_partner_coupon";
  const QUICK_RETURN_KEY="rabbit_oneoff_return";
  const PACKAGE_KEY="rabbit_oneoff_package";
  const PROJECT_INTENT="rabbit_oneoff_project";
  const PROJECT_UUID=/^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/i;
  function capturePurchaseProject(){
    const ids=new URLSearchParams(location.search).getAll("projeto");
    if(ids.length===1&&PROJECT_UUID.test(ids[0]))try{
      sessionStorage.setItem(PROJECT_INTENT,JSON.stringify({id:ids[0],at:Date.now()}));
    }catch(_){}
  }
  function savedPurchaseProject(){
    try{
      const saved=JSON.parse(sessionStorage.getItem(PROJECT_INTENT)||"null");
      const age=Date.now()-saved?.at;
      return age>=0&&age<=30*60*1000&&PROJECT_UUID.test(saved?.id||"")?saved.id:"";
    }catch(_){return "";}
  }
  const packageLabels=Object.freeze({starter:"Starter",essencial:"Essencial",creator:"Creator"});
  const allowedPackage=value=>typeof value==="string"&&Object.hasOwn(packageLabels,value)?value:"";
  function capturePackage(){
    if(location.hash!=="#oneoff-checkout")return "";
    const values=new URLSearchParams(location.search).getAll("pacote");
    if(values.length!==1)return "";
    const code=allowedPackage(values[0]);
    if(code)capturePurchaseProject();
    try{if(code)sessionStorage.setItem(PACKAGE_KEY,JSON.stringify({code,at:Date.now()}));}catch(_){}
    return code;
  }
  function savedPackage(approval=false){
    try{
      const item=JSON.parse(sessionStorage.getItem(PACKAGE_KEY)||"null");
      const age=Date.now()-item?.at;
      return Number.isFinite(age)&&age>=0&&age<=30*60*1000&&(!approval||item.approved===true)?allowedPackage(item.code):"";
    }catch(_){return "";}
  }
  function normalizeCoupon(raw){
    const value=String(raw||"").trim();
    return /^[A-Za-z0-9][A-Za-z0-9_-]{2,23}$/.test(value)?value.toUpperCase():"";
  }
  function captureCoupon(){
    const query=new URLSearchParams(location.search);
    const values=query.getAll("cupom"), code=values.length===1?normalizeCoupon(values[0]):"";
    try{if(code)sessionStorage.setItem(COUPON_KEY,JSON.stringify({code,at:Date.now()}));}catch(_){}
    return code;
  }
  function savedCoupon(){
    try{
      const item=JSON.parse(sessionStorage.getItem(COUPON_KEY)||"null");
      const age=Date.now()-item?.at;
      return Number.isFinite(age)&&age>=0&&age<=30*60*1000?normalizeCoupon(item.code):"";
    }catch(_){return "";}
  }
  let config=null, token=null,mode="login",trialAuth=false;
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
  function showAuth(next, trigger,{trial=false}={}){
    const dialog=el("login-card");
    if(dialog.open)return;
    // An opted-in landing never opens an authentication form in that document.
    if(document.documentElement?.dataset?.rabbitClarity === "active"){
      location.assign(next==="signup"?(trial?"/?auth=signup&entry=teste":"/?auth=signup"):"/?auth=login");
      return;
    }
    authTrigger=trigger;trialAuth=trial;
    setMode(next);
    dialog.showModal();
    el("auth-email").focus();
  }
  function checkoutFlow(){
    if(!config)return null;
    const query=new URLSearchParams(location.search);
    if(query.has("abacate_test"))return null;
    if(query.has("asaas_test"))return query.getAll("asaas_test").length===1&&query.get("asaas_test")==="1"&&config.asaas_sandbox_enabled===true?"asaas-test":null;
    return config.sales_enabled===true&&config.billing_mode==="asaas_public_subscription"?"asaas-live":null;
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
    if(!res.ok){const detail=data.detail;const err=Error(typeof detail==="string"?detail:detail?.code==="large_draft_open"?detail.message:"Falha na solicitação");err.status=res.status;if(detail?.code==="large_draft_open"&&/^[0-9a-f-]{36}$/.test(detail.project_id))err.blockedDraft=detail.project_id;throw err;}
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
    if(isUploadLogin()||isFirstCutLogin())sessionStorage.setItem("rabbit_oauth_studio_upload","1");
    else sessionStorage.removeItem("rabbit_oauth_studio_upload");
    if(isOneoffLogin())sessionStorage.setItem("rabbit_oauth_oneoff","1");
    else sessionStorage.removeItem("rabbit_oauth_oneoff");
    if(isPartnersLogin())sessionStorage.setItem("rabbit_oauth_partners",partnersPath()==="/parceiros"?"1":"admin");
    else sessionStorage.removeItem("rabbit_oauth_partners");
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
    const verifier=sessionStorage.getItem("rabbit_oauth_verifier");
    const started=Number(sessionStorage.getItem("rabbit_oauth_started")||"0");
    sessionStorage.removeItem("rabbit_oauth_verifier");
    sessionStorage.removeItem("rabbit_oauth_started");
    const upload=sessionStorage.getItem("rabbit_oauth_studio_upload")==="1";
    sessionStorage.removeItem("rabbit_oauth_studio_upload");
    const oneoff=sessionStorage.getItem("rabbit_oauth_oneoff")==="1";
    sessionStorage.removeItem("rabbit_oauth_oneoff");
    const partnerIntent=sessionStorage.getItem("rabbit_oauth_partners");
    const partners=["1","admin"].includes(partnerIntent);
    sessionStorage.removeItem("rabbit_oauth_partners");
    if(error){
      if(partners&&el("callback-login"))el("callback-login").href=partnerIntent==="admin"?PARTNERS_ADMIN_LOGIN:PARTNERS_LOGIN;
      if(oneoff&&el("callback-login"))el("callback-login").href=ONEOFF_LOGIN;
      if(upload&&el("callback-login"))el("callback-login").href=UPLOAD_LOGIN;
      throw Error("Google não autorizou o login: "+error);
    }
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
    if(!partners)conversion("auth_session");
    if(oneoff)conversion("login_complete");
    location.replace(upload?STUDIO_UPLOAD:oneoff?ONEOFF_ENTRY:partners?(partnerIntent==="admin"?"/parceiros?admin=1":"/parceiros"):"/dashboard");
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
    if(typeof RabbitReviewTools!=="undefined")RabbitReviewTools.clear();
    const current=token?.access_token;
    authEpoch++;
    quickAttempts.clear();
    save(null);
    try{sessionStorage.removeItem(PAYMENT_RETURN_KEY);sessionStorage.removeItem(QUICK_RETURN_KEY);sessionStorage.removeItem(COUPON_KEY);sessionStorage.removeItem(PACKAGE_KEY);}catch(_){}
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
      if(isOneoffLogin())button.textContent=name==="login"?"Já tenho conta":"Criar conta";
    }
    el("auth-title").textContent=recovery?"Recupere sua senha":signup?"Crie sua conta":"Entre na sua conta";
    el("auth-description").textContent=recovery?"Informe seu e-mail para receber o link de recuperação.":signup?"Crie seu acesso ao Rabbit Design.":"Acesse seu painel Rabbit Design.";
    if(el("auth-trial-note"))el("auth-trial-note").hidden=!signup||!trialAuth||config?.welcome_minutes!==10;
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
      el("plan-hint").hidden=true;trialAuth=false;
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
        if(submittedMode==="signup"&&!isPartnersLogin())conversion("signup_response");
        if(signedIn){if(!isPartnersLogin())conversion("auth_session");if(isOneoffLogin())conversion("login_complete");location.assign(postLoginPath());return;}
        if(submittedMode==="signup"&&!isPartnersLogin())conversion("signup_confirmation_required");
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
      if(p.code==="studio"||!PLANS.some(plan=>plan.code===p.code))continue;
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
  const conversionSent=new Set();
  function conversion(name,{entry=false}={}){
    // First-party diagnostics only: no ad SDK, cookies, session identifier or raw URL.
    if(typeof navigator==="undefined"||!navigator.sendBeacon||navigator.globalPrivacyControl===true||navigator.doNotTrack==="1"||conversionSent.has(name))return;
    const url=new URLSearchParams(location.search);
    const source=(url.get("utm_source")||"").trim().toLowerCase();
    let channel="none";
    if(["facebook","fb","instagram","ig","meta"].includes(source)||url.has("fbclid"))channel="meta";
    else if(source==="google"||url.has("gclid"))channel="google";
    else if(source==="tiktok"||url.has("ttclid"))channel="tiktok";
    else if(source)channel="other";
    // Retain only the coarse channel through this tab's checkout/login flow.
    try{
      if(channel!=="none")sessionStorage.setItem("rabbit_entry_channel",JSON.stringify({channel,at:Date.now()}));
      else {
        // A fresh direct/external entry must not inherit an earlier tab campaign.
        const internal=document.referrer&&new URL(document.referrer).origin===location.origin;
        if(entry&&!internal)sessionStorage.removeItem("rabbit_entry_channel");
        const saved=JSON.parse(sessionStorage.getItem("rabbit_entry_channel")||"null");
        const age=Date.now()-saved?.at;
        if(["meta","google","tiktok","other"].includes(saved?.channel)&&age>=0&&age<=30*60*1000)channel=saved.channel;
      }
    }catch(_){}
    try{if(navigator.sendBeacon("/api/public/conversion",name+":"+channel))conversionSent.add(name);}catch(_){}
  }
  function watchVisiblePlans(grid){
    if(typeof IntersectionObserver!=="function")return;
    const observer=new IntersectionObserver(entries=>{
      if(entries.some(entry=>entry.isIntersecting)){conversion("plans_view");observer.disconnect();}
    },{threshold:.15});
    observer.observe(grid);
  }
  async function initLanding(){
    mountAuth();
    captureCoupon();
    if(isOneoffLogin()){
      const choices=new URLSearchParams(location.search).getAll("pacote");
      const incoming=choices.length===1?allowedPackage(choices[0]):"";
      if(incoming)try{sessionStorage.setItem(PACKAGE_KEY,JSON.stringify({code:incoming,at:Date.now()}));}catch(_){}
    }
    token=getSaved();
    if(token?.access_token&&(isUploadLogin()||isOneoffLogin()||isPartnersLogin())){location.replace(postLoginPath());return;}
    for(const [id,authMode] of [["header-login","login"],["hero-login","signup"]]){
      const button=el(id);
      if(!button)continue;
      if(token?.access_token){
        button.firstChild.textContent="Meu painel ";
        button.removeAttribute("aria-haspopup");
        button.onclick=()=>location.assign("/dashboard");
      }else{
        button.onclick=()=>{if(authMode==="signup")conversion("signup_cta");showAuth(authMode,button);};
      }
    }
    const params=new URLSearchParams(location.search);
    const trial=el("hero-trial");
    if(trial)trial.onclick=event=>{
      if(event.metaKey||event.ctrlKey||event.shiftKey||event.altKey)return;
      event.preventDefault();
      conversion("trial_cta");
      if(getSaved()?.access_token){location.assign("/dashboard");return;}
      showAuth("signup",trial,{trial:true});
    };
    const auth=params.getAll("auth");
    if(el("login-card")&&auth.length===1&&(auth[0]==="login"||auth[0]==="signup")){
      if(token?.access_token&&(auth[0]==="signup"||isFirstCutLogin())){location.replace(postLoginPath());return;}
      showAuth(auth[0],el("header-login"),{trial:auth[0]==="signup"&&["teste","primeiro-corte"].includes(params.get("entry"))});
    }
    renderPlans(PLANS);
    let plans=PLANS;
    if(el("rd-catalog")){
      if(!new URLSearchParams(location.search).has("auth"))conversion("landing_view",{entry:true});
      void initRedesignCatalog();
    }
    await Promise.all([
      (async()=>{try{const r=await fetch("/api/plans");const p=await r.json();if(Array.isArray(p.plans)&&p.plans.length)plans=p.plans}catch(_){}})(),
      initConfig().then(()=>{
        const note=el("sales-note");if(note)note.hidden=checkoutFlow()==="asaas-live";
        const showTrial=config?.welcome_minutes===10&&!token?.access_token;
        if(trial)trial.hidden=!showTrial;
        if(el("hero-packages"))el("hero-packages").hidden=showTrial;
        if(el("welcome-offer"))el("welcome-offer").hidden=!showTrial;
        if(el("auth-trial-note"))el("auth-trial-note").hidden=!trialAuth||mode!=="signup"||!showTrial;
      }).catch(()=>{}),
    ]);
    if(!el("rd-catalog")){
    if(config?.oneoff_sales_enabled===true){
      for(const link of document.querySelectorAll?.("[data-oneoff-buy]")||[]){
        link.hidden=false;
        link.onclick=event=>{if(event.metaKey||event.ctrlKey||event.shiftKey||event.altKey)return;event.preventDefault();void quickCheckout(link.dataset.oneoffBuy,link);};
      }
      if(el("oneoff-launch-actions"))el("oneoff-launch-actions").hidden=false;
    }else if(el("oneoff-launch-status")){
      el("oneoff-launch-status").hidden=false;
    }
    }
    const focusedPlan=document.activeElement?.dataset?.planCode;
    renderPlans(plans);
    if(focusedPlan)document.querySelector('[data-plan-code="'+focusedPlan+'"]')?.focus();
  }
  const formatBRL=cents=>new Intl.NumberFormat("pt-BR",{style:"currency",currency:"BRL"}).format(cents/100);
  const formatIncluded=minutes=>new Intl.NumberFormat("pt-BR").format(minutes);
  async function readRedesignCatalog(){
    const response=await fetch(ONEOFF_PATH+"/catalogo",{cache:"no-store",redirect:"error"});
    if(!response.ok)throw Error();
    const info=await response.json();
    if(info.provider!=="InfinitePay"||info.billing!=="one_off"||info.terms_version!=="rabbit-avulso-pj-v1"
        ||info.credit_days!==0||!Array.isArray(info.packages)||info.packages.length<2||info.packages.length>3)throw Error();
    const valid=p=>p&&typeof p.name==="string"&&p.name.length>0&&p.name.length<=35
      &&Number.isSafeInteger(p.amount_cents)&&p.amount_cents>0&&Number.isSafeInteger(p.minutes)&&p.minutes>0;
    const only=code=>{const matches=info.packages.filter(p=>p?.code===code);return matches.length===1&&valid(matches[0])?matches[0]:null;};
    const starter=only("starter"),essencial=only("essencial"),creator=only("creator");
    if(!essencial||!creator)throw Error();
    // A broken optional Starter quote never takes the two existing offers down.
    return starter?.name==="Starter"&&starter.amount_cents===3000&&starter.minutes===60
      ?[starter,essencial,creator]:[essencial,creator];
  }
  async function initRedesignCatalog(){
    const grid=el("rd-catalog"), status=el("oneoff-launch-status"), retry=el("rd-catalog-retry");
    if(!grid||!status||!retry)return;
    retry.onclick=()=>void initRedesignCatalog();
    retry.hidden=true;status.hidden=false;status.textContent="Consultando os pacotes disponíveis…";
    grid.replaceChildren();
    try{
      const packages=await readRedesignCatalog();
      if(isOneoffLogin()&&el("login-card")?.open){
        const selected=packages.find(p=>p.code===savedPackage());
        const hint=el("plan-hint");
        if(selected&&hint){
          const next=savedPackage(true)?"Depois de entrar, abriremos a InfinitePay.":"Depois de entrar, selecione este pacote para abrir a InfinitePay.";
          hint.textContent=selected.name+" · "+formatBRL(selected.amount_cents)+" · "+formatIncluded(selected.minutes)+" min de vídeo original. Compra única; minutos sem vencimento. "+next;
          hint.hidden=false;
        }
      }
      const heroPrice=el("rd-hero-price");
      if(heroPrice){heroPrice.textContent="Pacotes a partir de "+formatBRL(Math.min(...packages.map(p=>p.amount_cents)));heroPrice.hidden=false;}
      for(const p of packages){
        const node=(tag,cls,content)=>{const n=document.createElement(tag);n.className=cls;n.textContent=content;return n;};
        const card=node("article","rd-offer","");
        const name=node("h3","",p.name);
        const cost=node("p","rd-price",formatBRL(p.amount_cents));
        const minutes=node("p","rd-minutes",formatIncluded(p.minutes)+" minutos de vídeo de origem");
        const episodes=Math.floor(p.minutes/120),remaining=p.minutes%120;
        const usage=p.code==="starter"
          ?node("p","rd-podcast-count","Cobre 1 vídeo de 1 hora ou 2 de 30 minutos.")
          :episodes ? node("p","rd-podcast-count",`Cobre ${episodes} podcasts de 2 horas${remaining?" e sobram "+remaining+" min":""}.`) : null;
        const description={
          starter:"Para testar com seus próprios vídeos.",
          essencial:"Para produzir cortes com frequência.",
          creator:"Para editar uma fila de gravações.",
        };
        const useCase=node("p","rd-package-use",description[p.code]);
        const rate=node("p","rd-package-rate",formatBRL(Math.round(p.amount_cents*60/p.minutes))+" por hora de vídeo enviado.");
        const previous=p.code==="creator"?packages.find(item=>item.code==="essencial"):null;
        const extra=previous&&p.amount_cents>previous.amount_cents&&p.minutes>previous.minutes
          ?node("p","rd-package-difference","Por "+formatBRL(p.amount_cents-previous.amount_cents)+" a mais que o Essencial, você leva "+formatIncluded(p.minutes-previous.minutes)+" min extras.")
          :null;
        const select=node("button","rd-primary",p.code==="starter"?"Escolher Starter":"Comprar "+p.name);
        select.type="button";select.dataset.oneoffBuy=p.code;
        select.onclick=()=>{
          conversion("buy_"+p.code);
          return quickCheckout(p.code,select);
        };
        card.append(name,cost,useCase,minutes,rate);
        if(usage)card.append(usage);
        if(extra)card.append(extra);
        card.append(select);grid.append(card);
      }
      status.hidden=true;
      watchVisiblePlans(grid);
    }catch(_){
      const heroPrice=el("rd-hero-price");if(heroPrice)heroPrice.hidden=true;
      conversion("catalog_unavailable");
      status.textContent="Não conseguimos carregar os preços agora. Tente novamente antes de comprar.";
      retry.hidden=false;
    }
  }
  const minuteLabel=value=>typeof value==="number"&&Number.isFinite(value)?value.toLocaleString("pt-BR",{maximumFractionDigits:2})+" min":"—";
  const dateStr=x=>{if(!x)return"—";const d=new Date(x);return Number.isNaN(d.valueOf())?"—":d.toLocaleDateString("pt-BR")};

  const ONEOFF_PATH="/api/checkout/infinitepay/avulso";
  const ONEOFF_REF=/^rabbit-infinite-oneoff-[a-f0-9]{32}$/;
  const ONEOFF_ATTEMPT=/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
  const ONEOFF_ID=/^[A-Za-z0-9_-]{3,160}$/;
  const ONEOFF_REQUEST={headers:{"Content-Type":"application/json"},method:"POST"};
  function readOneoffReturn(){
    const q=new URLSearchParams(location.search);
    if(q.getAll("infinitepay_return").length!==1||q.get("infinitepay_return")!=="1")return null;
    const fields={};
    for(const name of ["order_nsu","transaction_nsu","slug"]){
      const values=q.getAll(name), re=name==="order_nsu"?ONEOFF_REF:ONEOFF_ID;
      if(values.length===1&&re.test(values[0]))fields[name]=values[0];
    }
    history.replaceState({}, "", "/dashboard");
    return fields;
  }
  async function loadOneoffHistory(account){
    const root=el("oneoff-history"), list=el("oneoff-history-list");
    const update=el("oneoff-history-refresh"), note=el("oneoff-history-status");
    if(!root||!list||!update||!note)return;
    const epoch=authEpoch;
    if(update.disabled)return;
    update.disabled=true;
    update.onclick=async()=>{await loadOneoffHistory(account);if(epoch===authEpoch)await refreshPaidBalance();};
    try{
      const data=await request(ONEOFF_PATH+"/pedidos",{cache:"no-store",redirect:"error"},false);
      if(epoch!==authEpoch)return;
      if(!Array.isArray(data.orders))throw Error();
      const nodes=[];
      const states={confirmed:"Pagamento confirmado",pending:"Aguardando confirmação",
        expired_link:"Link expirado. Pagamento não confirmado no Rabbit.",checking:"Em conferência"};
      for(const order of data.orders.slice(0,20)){
        const ref=order?.order_ref;
        if(!ONEOFF_REF.test(ref||"")||!allowedPackage(order?.offer)||
          !Object.hasOwn(states,order?.state)||!Number.isSafeInteger(order?.amount_cents)||
          !Number.isSafeInteger(order?.minutes))continue;
        const row=document.createElement("li"), detail=document.createElement("div");
        const heading=document.createElement("strong"), status=document.createElement("p");
        const action=document.createElement("button");
        row.className="work-project-row";
        heading.textContent=packageLabels[order.offer]+" · "+formatBRL(order.amount_cents);
        status.textContent=states[order.state]+" · "+dateStr(order.created_at);
        action.className="work-btn secondary";
        action.type="button";
        action.textContent="Ver pedido";
        action.onclick=()=>{
          const target=el("oneoff-return-state");
          if(!target||epoch!==authEpoch)return;
          if(el("postpay-coupon")?.open)return;
          if(el("postpay-coupon-open"))el("postpay-coupon-open").hidden=true;
          showOneoffReturn(account,{order_nsu:ref},order.state==="confirmed");
          target.textContent=states[order.state];
          target.tabIndex=-1;target.focus();
          if(order.state==="confirmed"){void refreshPaidBalance();void loadPostpayCoupon(ref,false);}
        };
        detail.append(heading,status);row.append(detail,action);
        if(order.state==="pending"){
          const resume=document.createElement("button");
          resume.className="work-btn secondary";
          resume.type="button";
          resume.textContent="Continuar na InfinitePay";
          resume.onclick=async()=>{
            if(epoch!==authEpoch||resume.disabled)return;
            resume.disabled=true;
            try{
              const result=await request(ONEOFF_PATH+"/pedidos/"+ref+"/retomar",{cache:"no-store",redirect:"error"},false);
              if(epoch!==authEpoch)return;
              if(result.state==="pending"){
                const url=checkedCheckoutURL(result.checkout_url);
                location.assign(url.href);
                return;
              }
              note.textContent=result.state==="confirmed"?"Pagamento confirmado. Atualize os pedidos para ver o saldo."
                :result.state==="expired_link"?"O link expirou. Se já pagou, fale com o suporte com a referência do pedido."
                :"Pagamento em conferência. Se já pagou, não pague de novo.";
              resume.hidden=true;
              if(result.state==="confirmed")void refreshPaidBalance();
            }catch(_){
              if(epoch===authEpoch)note.textContent="Não foi possível reabrir o link. Consulte o pedido antes de tentar de novo.";
            }finally{resume.disabled=false;}
          };
          row.append(resume);
        }
        nodes.push(row);
      }
      list.replaceChildren(...nodes);
      note.textContent=nodes.length?"Se já pagou, consulte o pedido antes de tentar de novo.":"Você ainda não tem pedidos avulsos.";
      root.hidden=false;
    }catch(err){
      if(epoch!==authEpoch||err.status===404)return;
      root.hidden=false;note.textContent="Não foi possível consultar os pedidos agora.";
    }finally{update.disabled=false;}
  }
  function showOneoffReturn(user, proof, confirmed){
    const root=el("oneoff-return"), state=el("oneoff-return-state"), copy=el("oneoff-summary");
    if(!root||!state||!copy)return;
    const key="rabbit_oneoff_order_"+user;
    let ref=proof?.order_nsu;
    try{
      if(ref)sessionStorage.setItem(key,ref);
      else ref=sessionStorage.getItem(key);
    }catch(_){}
    if(!proof&&!ref)return null;
    root.hidden=false;
    root.dataset.orderRef=ref||"";
    if(el("oneoff-return-reference"))el("oneoff-return-reference").textContent=ONEOFF_REF.test(ref||"")?"Referência para atendimento: "+ref:"";
    state.textContent=confirmed?"Pagamento confirmado. Os minutos desta compra foram adicionados.":proof?"Aguardando confirmação. Isso pode levar alguns instantes. Não pague novamente pelo mesmo pedido.":"Abra o resumo para conferir o último pedido.";
    if(ONEOFF_REF.test(ref||"")){
      copy.hidden=false;
      copy.onclick=async()=>{
        copy.disabled=true;
        try{
          if(!token?.access_token)throw Error();
          const response=await fetch(ONEOFF_PATH+"/pedidos/"+ref+"/resumo.txt",{
            headers:{Authorization:"Bearer "+token.access_token},cache:"no-store"
          });
          if(!response.ok)throw Error();
          const url=URL.createObjectURL(await response.blob());
          const a=document.createElement("a");
          a.href=url;a.download="rabbit-resumo-avulso.txt";a.click();
          setTimeout(()=>URL.revokeObjectURL(url),1000);
        }catch(_){state.textContent="Não foi possível baixar o resumo agora. Atualize o painel e tente de novo.";}
        finally{copy.disabled=false;}
      };
    }
    return ref;
  }
  function checkedCheckoutURL(value){
    if(typeof value!=="string"||!value||value.length>1000||/[\\\s]/.test(value))throw Error();
    const target=new URL(value);
    if(!["https://buy.infinitepay.io","https://checkout.infinitepay.io"].includes(target.origin)
      ||target.username||target.password||target.hash||target.pathname.length<2)throw Error();
    return target;
  }
  let quickCheckoutBusy=false;
  const quickAttempts=new Map();
  function savePurchaseIntent(code){
    try{sessionStorage.setItem(PACKAGE_KEY,JSON.stringify({code,at:Date.now(),approved:true}));}catch(_){}
  }
  async function quickCheckout(code, trigger){
    if(!allowedPackage(code)||quickCheckoutBusy)return false;
    if(!token?.access_token){conversion("buy_login");savePurchaseIntent(code);location.assign(ONEOFF_LOGIN);return false;}
    const message=el("quick-checkout-state");
    const say=text=>{if(message){message.hidden=false;message.textContent=text;}};
    if(trigger){trigger.disabled=true;trigger.setAttribute("aria-busy","true");}
    quickCheckoutBusy=true;
    const epoch=authEpoch;
    say("Abrindo a InfinitePay…");
    try{
      if(code==="starter"&&!(await readRedesignCatalog()).some(o=>o.code==="starter")){
        say("O Starter ainda não está disponível para compra. Confira os outros pacotes.");
        return false;
      }
      const attempt=quickAttempts.get(code)||crypto.randomUUID();
      quickAttempts.set(code,attempt);
      const result=await request(ONEOFF_PATH+"/rapido",{...ONEOFF_REQUEST,cache:"no-store",redirect:"error",
        body:JSON.stringify({offer:code,terms_version:"rabbit-avulso-pj-v1",accepted:true,attempt})});
      if(result.status!=="pending"){
        conversion("checkout_error");
        if(["expired","settled","terms_unavailable"].includes(result.status))quickAttempts.delete(code);
        say(result.status==="verification_required"
          ?"O link ainda está em conferência. Abra Meus pedidos antes de tentar pagar de novo."
          :"Não foi possível abrir o checkout. Se você já pagou, confira o pedido antes de tentar de novo.");
        return false;
      }
      if(epoch!==authEpoch||!ONEOFF_REF.test(result.order_ref))return false;
      const target=checkedCheckoutURL(result.checkout_url);
      try{
        const referral=savedCoupon();
        if(referral&&code!=="starter")sessionStorage.setItem("rabbit_coupon_for_"+result.order_ref,referral);
        const project=savedPurchaseProject();
        if(project)sessionStorage.setItem(PROJECT_INTENT+"_"+result.order_ref,JSON.stringify({id:project,at:Date.now()}));
        sessionStorage.removeItem(PACKAGE_KEY);
        sessionStorage.removeItem(PROJECT_INTENT);
      }catch(_){}
      quickAttempts.delete(code);
      location.assign(target.href);
      return true;
    }catch(error){
      if(error.status===401||!token?.access_token){savePurchaseIntent(code);location.assign(ONEOFF_LOGIN);return false;}
      conversion("checkout_error");
      say(error.status===503?error.message:"Não foi possível abrir a InfinitePay agora. Tente novamente.");
      return false;
    }finally{
      if(trigger){trigger.disabled=false;trigger.removeAttribute("aria-busy");}
      quickCheckoutBusy=false;
    }
  }
  async function showOneoffCheckout(codes,preferred){
    const root=el("oneoff-checkout"), message=el("oneoff-catalog-status"), retry=el("oneoff-catalog-retry");
    if(!root||!Array.isArray(codes)||!codes.length)return;
    root.hidden=false;
    const buttons=[...root.querySelectorAll("[data-buy-package]")];
    for(const btn of buttons)btn.hidden=true;
    if(message){message.hidden=false;message.textContent="Consultando preços…";}
    if(retry){retry.hidden=true;retry.onclick=()=>void showOneoffCheckout(codes,preferred);}
    try{
      for(const pkg of await readRedesignCatalog()){
        if(!codes.includes(pkg.code))continue;
        const button=buttons.find(b=>b.dataset.buyPackage===pkg.code);
        if(button){button.textContent=formatIncluded(pkg.minutes)+" min · "+formatBRL(pkg.amount_cents);
          button.hidden=false;button.onclick=()=>quickCheckout(pkg.code,button);
          if(preferred===pkg.code&&location.hash==="#oneoff-checkout")button.focus?.();}
      }
      if(message)message.hidden=true;
    }catch(_){
      if(message)message.textContent="Não foi possível confirmar os preços agora.";
      if(retry)retry.hidden=false;
    }
  }
  async function refreshPaidBalance(){
    try{
      const me=await request("/api/me",{cache:"no-store"});
      if(el("account-balance"))el("account-balance").textContent=me.unlimited_minutes?"Ilimitados":minuteLabel(me.available_minutes);
      if(el("studio-entry")?.hidden&&me.studio_access===true){
        el("studio-entry").hidden=false;
        if(el("account-plan"))el("account-plan").textContent=(packageLabels[allowedPackage(me.plan)]||PLANS.find(p=>p.code===me.plan)?.display_name||me.plan)+" avulso";
        if(el("account-expiry"))el("account-expiry").textContent=me.period_end?dateStr(me.period_end):"Sem vencimento";
        if(el("account-status")){
          el("account-status").className="status success";
          el("account-status").textContent="Créditos avulsos ativos. Sem renovação.";
        }
        if(el("upload-state"))el("upload-state").textContent=me.editing_engine_online?"O editor está disponível.":"Seu acesso está ativo. O editor está temporariamente indisponível.";
        void loadDashboardProjects(true);
      }
    }catch(_){}
  }
  async function loadPostpayCoupon(ref, autoOpen){
    const dialog=el("postpay-coupon"), opener=el("postpay-coupon-open"), input=el("postpay-coupon-code");
    const form=el("postpay-coupon-form"), feedback=el("postpay-coupon-feedback"), apply=el("postpay-coupon-apply");
    const close=el("postpay-coupon-close"), state=el("oneoff-return-state");
    if(!dialog||!opener||!ONEOFF_REF.test(ref||""))return;
    const path=ONEOFF_PATH+"/pedidos/"+ref+"/cupom";
    const epoch=authEpoch;
    const sameSelection=()=>{const panel=el("oneoff-return");return !panel?.dataset?.orderRef||panel.dataset.orderRef===ref;};
    const localKey="rabbit_coupon_for_"+ref;
    const showBonus=minutes=>{
      if(minutes>0)state.textContent="Pagamento confirmado. Cupom aplicado: +"+minutes+" minutos.";
    };
    let order;
    // A webhook can land just after the redirect. Poll only this signed-in order.
    for(const delay of (autoOpen?[0,1200,2400,4800,9600]:[0])){
      if(delay)await new Promise(resolve=>setTimeout(resolve,delay));
      if(epoch!==authEpoch||!sameSelection())return;
      try{order=await request(path,{cache:"no-store",redirect:"error"});}
      catch(_){return;}
      if(order.status==="paid")break;
    }
    if(order?.status!=="paid"||epoch!==authEpoch||!sameSelection())return;
    state.textContent="Pagamento confirmado. Os minutos desta compra foram adicionados.";
    showBonus(order.bonus_minutes);
    if(autoOpen)await refreshPaidBalance();
    if(!order.eligible||!sameSelection())return;
    opener.hidden=false;
    let busy=false;
    opener.onclick=()=>{
      if(dialog.open)return;
      try{input.value=normalizeCoupon(sessionStorage.getItem(localKey));}catch(_){}
      feedback.textContent="";
      dialog.showModal();
      input.focus();
    };
    close.onclick=()=>{if(!busy)dialog.close();};
    dialog.oncancel=event=>{if(busy)event.preventDefault();};
    form.onsubmit=async event=>{
      event.preventDefault();
      const coupon=normalizeCoupon(input.value);
      if(busy)return;
      if(!coupon){feedback.textContent="Digite um cupom válido.";return;}
      busy=true;apply.disabled=true;close.disabled=true;
      feedback.textContent="Aplicando…";
      try{
        const result=await request(path,{...ONEOFF_REQUEST,cache:"no-store",redirect:"error",body:JSON.stringify({coupon})});
        if(result.status==="applied"){
          showBonus(result.bonus_minutes);
          if(!result.bonus_minutes)state.textContent="Pagamento confirmado. Cupom registrado.";
          opener.hidden=true;dialog.close();
          state.tabIndex=-1;state.focus();
          try{sessionStorage.removeItem(localKey);}catch(_){}
          await refreshPaidBalance();
        }else feedback.textContent=({invalid:"Cupom inválido ou indisponível.",pending:"O pagamento ainda não foi confirmado.",already_used:"Este pedido já tem um cupom.",unavailable:"Este pedido não aceita cupom."})[result.status]||"Não foi possível aplicar agora.";
      }catch(_){feedback.textContent="Não foi possível aplicar agora. Tente de novo.";}
      finally{busy=false;apply.disabled=false;close.disabled=false;}
    };
    if(autoOpen)opener.onclick();
  }

  function showAsaasPilot(offer){
    const box=el("asaas-pilot"), button=el("asaas-pilot-open"), status=el("asaas-pilot-status");
    if(!box||!button||!status)return;
    box.hidden=true;
    if(!offer||offer.code!=="essencial"||offer.amount_cents!==10000)return;
    if(el("asaas-pilot-kicker"))el("asaas-pilot-kicker").textContent="CHECKOUT PRIVADO";
    if(el("asaas-pilot-title"))el("asaas-pilot-title").textContent="Teste privado do checkout";
    if(el("asaas-pilot-help"))el("asaas-pilot-help").textContent="O link não faz cobrança. O Asaas confirma o pagamento e a renovação no cartão. Não pague de novo se o painel ainda estiver atualizando.";
    button.textContent="Abrir checkout privado no Asaas";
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
      const continuation=el("continue-project"), start=el("studio-entry");
      if(continuation&&start){
        const active=projects.find(x=>["uploaded","queued","claimed","processing","awaiting_review"].includes(x?.status));
        if(active?.id&&typeof RabbitWorkspace!=="undefined"){
          continuation.href=RabbitWorkspace.selectProject(active.id);
          continuation.className="work-btn solid";continuation.hidden=false;
          start.className="work-btn secondary";
        }
      }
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
        row.append(icon,details,state);
        if(project?.id&&typeof RabbitWorkspace!=="undefined"){
          const action=document.createElement("a");
          action.href=RabbitWorkspace.selectProject(project.id);action.className="work-btn quiet rabbit-project-action";
          action.textContent=({completed:"Revisar e baixar",partial:"Revisar e baixar",failed:"Ver motivo"})[project.status]||"Acompanhar";
          action.setAttribute("aria-label",action.textContent+" · "+title.textContent);row.append(action);
        }
        list.append(row);
      }
      root.replaceChildren(list);
    }catch{
      setNote("Não foi possível carregar seus projetos. Atualize o painel ou abra o estúdio.");
    }
  }
  async function initDashboard(){
    const directSelection=capturePackage();
    const preferred=directSelection||(location.hash==="#oneoff-checkout"?savedPackage():"");
    const approved=Boolean(!directSelection&&preferred&&preferred===savedPackage(true));
    const referral=captureCoupon();
    let oneoffProof=readOneoffReturn();
    try{
      if(oneoffProof?.order_nsu)sessionStorage.setItem(QUICK_RETURN_KEY,JSON.stringify({proof:oneoffProof,at:Date.now()}));
      else{
        const stored=JSON.parse(sessionStorage.getItem(QUICK_RETURN_KEY)||"null");
        if(stored&&Date.now()-stored.at>=0&&Date.now()-stored.at<60*60*1000&&ONEOFF_REF.test(stored.proof?.order_nsu||""))oneoffProof=stored.proof;
      }
    }catch(_){}
    const returned=rememberPaymentReturn()||storedPaymentReturn();
    const login=()=>location.replace(location.hash==="#oneoff-checkout"||referral?ONEOFF_LOGIN:(returned||oneoffProof)?"/?auth=login":"/");
    token=getSaved();
    if(!token?.access_token){login();return}
    if(returned&&el("dashboard-plan-link"))el("dashboard-plan-link").hidden=true;
    const logout=el("logout");if(logout)logout.onclick=signOut;
    const refresh=el("refresh-dashboard");if(refresh)refresh.onclick=()=>location.reload();
    try{
      await initConfig();
      if(approved&&!oneoffProof){
        try{sessionStorage.removeItem(PACKAGE_KEY);}catch(_){}
        const box=el("oneoff-checkout");if(box)box.hidden=false;
        if(await quickCheckout(preferred))return;
      }
      let confirmed=false;
      if(oneoffProof&&Object.keys(oneoffProof).length===3){
        try{
          const result=await request(ONEOFF_PATH+"/verify",{...ONEOFF_REQUEST,body:JSON.stringify(oneoffProof)},false);
          confirmed=result?.status==="credited";
        }catch(_){/* Provider notice remains authoritative; never retry checkout here. */}
      }
      const me=await request("/api/me",{cache:"no-store"});
      if(confirmed){
        try{
          const refKey="rabbit_oneoff_attempt_for_"+oneoffProof.order_nsu;
          const saved=JSON.parse(sessionStorage.getItem(refKey)||"null");
          if(saved?.key?.startsWith("rabbit_oneoff_attempt_"+me.id+"_")
            && ONEOFF_ATTEMPT.test(saved.attempt||"") && sessionStorage.getItem(saved.key)===saved.attempt)
            sessionStorage.removeItem(saved.key);
          sessionStorage.removeItem(refKey);
        }catch(_){}
      }
      const couponRef=showOneoffReturn(me.id,oneoffProof,confirmed);
      const projectReturn=el("oneoff-project-return");
      if(projectReturn){
        projectReturn.hidden=true;
        if(confirmed&&ONEOFF_REF.test(couponRef||""))try{
          const saved=JSON.parse(sessionStorage.getItem(PROJECT_INTENT+"_"+couponRef)||"null");
          const age=Date.now()-saved?.at;
          if(age>=0&&age<=24*60*60*1000&&PROJECT_UUID.test(saved?.id||"")){
            projectReturn.href="/studio#studio-projects:"+encodeURIComponent(saved.id);
            projectReturn.hidden=false;
          }
        }catch(_){}
      }
      const autoCoupon=Boolean(oneoffProof?.order_nsu);
      try{sessionStorage.removeItem(QUICK_RETURN_KEY);}catch(_){}
      void loadPostpayCoupon(couponRef,autoCoupon);
      if(config?.oneoff_order_history===true)void loadOneoffHistory(me.id);
      void showOneoffCheckout(me.oneoff_offers,!approved&&!oneoffProof?preferred:"");
      const referralClosed=el("oneoff-referral-closed");
      if(referralClosed&&(preferred||savedCoupon())&&!me.oneoff_offers?.length)referralClosed.hidden=false;
      const studioAccess=me.studio_access??me.subscription_active;
      showAsaasPilot(!returned&&!studioAccess?me.asaas_pilot:null);
      const notice=el("payment-return");
      if(returned&&notice){
        notice.hidden=false;
        notice.textContent=paymentReturnMessage(returned,me.subscription_active===true);
      }
      if(el("account-email"))el("account-email").textContent=me.email||"Conta conectada";
      const renewal=el("account-renewal");
      if(renewal&&me.subscription_active===true&&me.owner_preview!==true){
        renewal.hidden=false;renewal.textContent="Para confirmar o valor da renovação ou gerenciar a assinatura, consulte o comprovante da contratação ou fale com o suporte.";
      }
      if(el("account-plan")){const name=(me.plan==="welcome"?"Teste grátis":null)||packageLabels[allowedPackage(me.plan)]||PLANS.find(p=>p.code===me.plan)?.display_name||me.plan||"Sem plano";el("account-plan").textContent=me.owner_preview===true?"Cortesia":me.oneoff_active?name+" avulso":name;}
      if(el("admin-navigation"))el("admin-navigation").hidden=me.admin_access!==true;
      if(el("account-balance"))el("account-balance").textContent=me.unlimited_minutes?"Ilimitados":minuteLabel(me.available_minutes);
      const welcome=el("welcome-credit-summary");
      if(welcome&&Number.isFinite(me.welcome_minutes_remaining)){
        const left=me.welcome_minutes_remaining;
        welcome.hidden=false;
        welcome.textContent=left>0
          ? "Saldo de boas-vindas: "+minuteLabel(left)+" para editar. Concedido uma vez, no primeiro login."
          : "Seus 10 minutos de boas-vindas foram usados ou estão reservados em projetos.";
      }
      if(el("account-expiry"))el("account-expiry").textContent=(me.oneoff_active||me.plan==="welcome")&&!me.period_end?"Sem vencimento":dateStr(me.period_end);
      if(el("account-status")){
        el("account-status").className="status "+(studioAccess?"success":"danger");
        el("account-status").textContent=me.oneoff_active?"Créditos avulsos ativos. Sem renovação.":me.subscription_active?(me.owner_preview===true?"Acesso de cortesia. Sem cobrança ou renovação.":"Assinatura confirmada."):me.plan==="welcome"?"Teste grátis. Sem cobrança.":"O acesso ao editor ainda não está ativo.";
      }
      if(el("studio-entry"))el("studio-entry").hidden=!studioAccess;
      const uploadState=el("upload-state");
      if(uploadState){
        uploadState.textContent=!studioAccess
          ?"O estúdio é liberado quando seu plano estiver ativo."
          :me.editing_engine_online===true
          ?"O editor está disponível. Abra o estúdio para enviar um MP4 e gerar cortes."
          :"Seu plano está ativo, mas o editor está temporariamente indisponível. Tente novamente mais tarde.";
      }
      void loadDashboardProjects(studioAccess===true);
    }catch(err){if((returned||oneoffProof)&&(err.status===401||!token?.access_token)){save(null);login();return}if(el("account-status")){el("account-status").className="status danger";el("account-status").textContent="Não foi possível validar sua sessão: "+err.message}if(el("dashboard-projects"))el("dashboard-projects").textContent="Atualize o painel para consultar os seus projetos.";if(el("upload-state"))el("upload-state").textContent="Atualize o painel para verificar o acesso ao editor."}
  }

  async function initStudio(){
    token=getSaved();if(!token?.access_token){location.replace(location.hash==="#project-form"?UPLOAD_LOGIN:"/");return}
    const status=el("studio-status");
    let account=null;
    if(el("logout"))el("logout").onclick=signOut;
    try{
      await initConfig();
      const me=await request("/api/me");
      if(el("account-email"))el("account-email").textContent=me.email||"Conta conectada";
      if(el("admin-navigation"))el("admin-navigation").hidden=me.admin_access!==true;
      if(typeof RabbitPrimeiroCorte!=="undefined")RabbitPrimeiroCorte.studio(me);
      if(!(me.studio_access??me.subscription_active)){status.className="status danger";status.textContent="Seu acesso ao Estúdio não está ativo. Confira o saldo ou a confirmação do pagamento antes de enviar vídeos.";el("upload-btn").disabled=true;if(typeof ClipSocial!=="undefined")ClipSocial.allowRevoke();return}
      const data=await request("/api/projects");
      readUploadLimits(data.upload_limits);
      const fileLabel=document.querySelector('label[for="project-file"]');
      if(fileLabel)fileLabel.textContent="Vídeo original (MP4, até "+maxUploadLabel()+" por arquivo)";
      status.className="status "+(data.worker_online?"success":"");
      status.textContent=data.worker_online?"Estúdio disponível para gerar cortes.":"Armazenamento privado disponível. A edição está temporariamente indisponível.";
      studioFunnelAllowed=!me.admin_access;
      await refreshStudio();
      account=me;
      if(!me.admin_access)conversion("studio_ready");
    }catch(err){status.className="status danger";status.textContent=err.message;el("upload-btn").disabled=true;return}
    if(typeof ClipStudio!=="undefined")ClipStudio.setup();
    if(typeof ClipSocial!=="undefined"){
      ClipSocial.setup();
      if(el("social-unavailable"))el("social-unavailable").hidden=true;
    }
    const form=el("project-form");
    const layout=el("project-layout");
    const lowerInput=el("lower-file");
    let draft=null;
    const wizard=typeof RabbitWorkspace!=="undefined"?RabbitWorkspace.setupWizard({checkSourceFile,account}):null;
    studioWizard=wizard;
    if(!wizard)el("upload-btn").disabled=false;
    function runQueue(projectId,settings){
      return request("/api/projects/"+projectId+"/queue",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({
        requested_clips:settings?.requested_clips||Number(el("clip-count").value),clip_duration_target:settings?.clip_duration_target||80
      })});
    }
    async function uploadPart(url,file,label){
      const local=/^\/api\/projects\/[0-9a-f-]+\/private-media\/[a-z0-9.-]+\/(whole|part-\d+)$/.test(url);
      const response=await fetch(url,{method:"POST",headers:local?{Authorization:"Bearer "+token.access_token,"Content-Type":file.type}:{apikey:config.supabase_publishable_key,Authorization:"Bearer "+token.access_token,"Content-Type":file.type,"x-upsert":"false"},body:file});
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
    async function directFingerprint(file){
      const chunk=6*1024*1024,digests=new Uint8Array(Math.ceil(file.size/chunk)*32);
      for(let i=0;i<digests.length/32;i++){
        const end=Math.min(file.size,(i+1)*chunk),bytes=await file.slice(i*chunk,end).arrayBuffer();
        digests.set(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),i*32);
        feedback("upload-message","Identificando arquivo para retomar · "+Math.floor(100*end/file.size)+"%");
      }
      return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",digests)),b=>b.toString(16).padStart(2,"0")).join("");
    }
    async function railwaySend(project,file){
      const base="/api/projects/"+project.id+"/multipart";
      const endpoint=new URL(project.resumable.endpoint);
      if(endpoint.protocol!=="https:"||!endpoint.hostname.endsWith(".storageapi.dev")||endpoint.username||endpoint.password
         ||endpoint.port||endpoint.pathname!=="/"||endpoint.search||endpoint.hash)
        throw Error("Bucket privado inválido.");
      const opts=(body)=>({method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
      // A completed object can remain when the final response was interrupted.
      const finishing=()=>request(base+"/finish",opts({}),false);
      let first;
      try{first=await request(base,opts({fingerprint:project.resumable.fingerprint}),false);}
      catch(error){
        try{const item=await finishing();if(item.assembled===true)return;}catch(_){}
        throw error;
      }
      const partBytes=32000000,total=Math.ceil(file.size/partBytes);
      if(first.part_bytes!==partBytes||!Array.isArray(first.received)||first.received.some(n=>!Number.isInteger(n)||n<1||n>total))
        throw Error("O servidor não confirmou as partes já recebidas.");
      const seen=new Set(first.received);
      for(let n=1;n<=total;n++){
        if(seen.has(n))continue;
        const from=(n-1)*partBytes,to=Math.min(from+partBytes,file.size);
        feedback("upload-message",`Enviando vídeo · parte ${n} de ${total}`);
        const signed=await request(base+"/sign",opts({part:n}),false);
        const target=new URL(signed.url);
        if(target.origin!==endpoint.origin||target.pathname!=="/"+project.resumable.key||
           signed.part!==n||signed.bytes!==to-from||target.username||target.password||target.hash)
          throw Error("A parte não está vinculada ao projeto.");
        const sent=await fetch(target,{method:"PUT",credentials:"omit",redirect:"error",referrerPolicy:"no-referrer",body:file.slice(from,to)});
        if(!sent.ok)throw Error("Parte não confirmada. Tente novamente com o mesmo arquivo.");
      }
      const result=await finishing();
      if(result.assembled!==true)throw Error("A montagem do vídeo ainda não foi confirmada.");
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
      if(el("fixed-camera-note")){
        const fixed=el("fixed-camera");
        fixed.disabled=layout.value!=="solo";
        el("fixed-camera-note").hidden=!fixed.disabled;
      }
      el("layout-hint").textContent=broll?"A mídia aparece em tela cheia por até quatro segundos durante o corte, mantendo o áudio original.":split
        ?"O vídeo principal ocupa os 45% superiores. A mídia escolhida preenche a parte de baixo."
        :layout.value==="duo"?"Use uma gravação horizontal fixa com uma pessoa de cada lado. A metade esquerda fica em cima e a direita embaixo. Se a fonte for vertical ou quadrada, a imagem ficará inteira."
        :layout.value==="gameplay"?"A webcam ocupa a parte superior e o jogo fica embaixo. Se a detecção automática for incerta, o editor preserva a tela inteira.": "O corte preenche a tela vertical em 9:16 e acompanha o rosto. Sem um rosto detectado, o enquadramento volta ao centro.";
    }
    if(layout){layout.onchange=syncLayout;syncLayout();}
    const discardLarge=el("discard-large-draft");
    let blockedDraft=null;
    function showDiscard(id){
      blockedDraft=id;
      if(discardLarge)discardLarge.hidden=!id;
    }
    if(discardLarge)discardLarge.onclick=async()=>{
      const id=blockedDraft;
      if(!id||discardLarge.disabled||el("upload-btn").disabled)return;
      if(!window.confirm("Descartar o envio anterior? O vídeo ainda não entrou na fila e nenhum minuto será usado."))return;
      discardLarge.disabled=true;
      el("upload-btn").disabled=true;
      try{
        await request("/api/projects/"+encodeURIComponent(id)+"/multipart/cancel",{method:"POST"});
        if(draft?.project?.id===id)draft=null;
        showDiscard(null);
        feedback("upload-message","Envio anterior descartado. Clique no botão para enviar o vídeo escolhido.","good");
      }catch(err){
        feedback("upload-message","Não foi possível confirmar o descarte: "+err.message,"error");
      }finally{
        discardLarge.disabled=false;
        if(wizard)wizard.setBusy(false);else el("upload-btn").disabled=false;
      }
    };
    form.onsubmit=async(e)=>{
      showDiscard(null);
      e.preventDefault();
      const button=el("upload-btn");
      if(button.disabled)return;
      button.disabled=true;wizard?.setBusy(true);
      const file=el("project-file").files[0];
      if(!account?.admin_access)conversion("upload_attempt");
      try{
        checkSourceFile(file);
        const needsMedia=["split","broll"].includes(layout?.value);
        const lower=needsMedia?lowerInput.files[0]:null;
        const lowerTypes={"video/mp4":"mp4","image/jpeg":"jpg","image/png":"png","image/webp":"webp"};
        if(needsMedia && (!lower || !lowerTypes[lower.type] || lower.size<1 || lower.size>PREVIEW_UPLOAD_LIMITS.max_bytes)){
          throw Error("Selecione uma imagem JPG, PNG ou WebP ou um vídeo MP4 de até 200 MB.");
        }
        feedback("upload-message","Criando projeto protegido...");
        const title=el("project-title").value.trim();
        const settings=typeof ClipStudio==="undefined"?null:ClipStudio.readSettings();
        const music=el("music")?.files[0];
        if(music && (!/\.mp3$/i.test(music.name)||music.size<1||music.size>32000000))throw Error("Escolha uma trilha MP3 de até 32 MB.");
        const large=uploadLimits.resumable_large&&file.size>uploadLimits.large_after;
        if(large&&(lower||music))throw Error("No piloto acima de 200 MB, envie apenas o vídeo original, sem mídia ou trilha extra.");
        const settingsKey=JSON.stringify(settings);
        if(!draft || draft.source!==file || draft.lower!==lower || draft.title!==title || draft.music!==music || draft.settingsKey!==settingsKey){
          const source_fingerprint=large?await directFingerprint(file):undefined;
          const project=await request("/api/projects",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({title,studio_settings:settings,music_bytes:music?.size,source_size_bytes:file.size,lower_media_ext:lower?lowerTypes[lower.type]:null,lower_size_bytes:lower?.size,source_fingerprint})});
          draft={project,source:file,lower,title,music,settingsKey,sourceUploaded:false,lowerUploaded:false,sourceProgress:{index:0,offset:0},lowerProgress:{index:0,offset:0}};
        }
        const project=draft.project;
        readUploadLimits(project);
        checkSourceFile(file);
        if(!draft.sourceUploaded&&project.status!=="uploaded"){
          feedback("upload-message","Enviando arquivo para a pasta privada...");
          if(project.resumable?.mode==="railway-direct-v3")await railwaySend(project,file);
          else await uploadFile(project.storage_url,project.source_parts,file,"O vídeo original",draft.sourceProgress);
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
        if(settings?.review_first&&typeof RabbitReviewTools!=="undefined")RabbitReviewTools.remember(project.id,file);
        if(!account?.admin_access)conversion("upload_complete");
        draft=null;
        if(wizard&&project.resumable){
          feedback("studio-project-message","Vídeo recebido. Clique em Gerar cortes com IA no projeto para iniciar a edição.","good");
          wizard.projects(project.id);
        }else if(wizard){
          try{
            await runQueue(project.id,settings);
            feedback("studio-project-message","Projeto salvo e enviado para a fila.","good");
          }catch(err){
            feedback("studio-project-message","O vídeo foi salvo. Não foi possível confirmar a fila: "+err.message+" Atualize Projetos antes de tentar novamente.","error");
          }
          wizard.projects(project.id);
        }else feedback("upload-message","Projeto salvo. Use Gerar cortes com IA na lista de projetos.","good");
        form.reset();if(layout)syncLayout();
        try{await refreshStudio();}catch(_){if(wizard)feedback("studio-project-message","O vídeo foi salvo. Atualize Projetos para consultar o estado do trabalho.");}
      }catch(err){if(err.blockedDraft)showDiscard(err.blockedDraft);if(!account?.admin_access)conversion("upload_error");feedback("upload-message",err.message,"error")}finally{
        if(wizard)wizard.setBusy(false);else button.disabled=false;
      }
    };
    if(el("refresh-studio"))el("refresh-studio").onclick=()=>refreshStudio().catch(err=>feedback("studio-project-message",err.message,"error"));
    if(typeof window!=="undefined" && typeof window.setInterval==="function"){
      const timer=window.setInterval(()=>{if(!document.hidden && studioBusy)refreshStudio().catch(()=>{});},12000);
      window.addEventListener("pagehide",()=>clearInterval(timer),{once:true});
    }
    if(el("logout"))el("logout").onclick=signOut;
  }
  let studioFunnelAllowed=false, studioBusy=false, studioRefresh=0, studioWizard=null, studioPaint=null, studioHashBound=false;
  async function refreshStudio(){
    const turn=++studioRefresh;
    const p=await request("/api/projects");
    const jobs=await request("/api/jobs");
    const outputs=await request("/api/outputs");
    if(turn!==studioRefresh)return;
    studioBusy=jobs.jobs.some(j=>["queued","processing","claimed","awaiting_review"].includes(j.status));
    const root=el("studio-projects");
    const select=el("studio-project-filter");
    const tasksById=new Map(), outputsById=new Map(), projectsById=new Map();
    const pageHasUI=typeof RabbitWorkspace!=="undefined";
    for(const project of p.projects)projectsById.set(project.id,project);
    for(const row of jobs.jobs){
      if(!tasksById.has(row.project_id))tasksById.set(row.project_id,[]);
      tasksById.get(row.project_id).push(row);
    }
    for(const row of outputs.outputs){
      if(!outputsById.has(row.project_id))outputsById.set(row.project_id,[]);
      outputsById.get(row.project_id).push(row);
    }
    // A previously exported output may outlive its row in the recent-project list.
    for(const row of [...jobs.jobs,...outputs.outputs])if(!projectsById.has(row.project_id)){
      projectsById.set(row.project_id,{id:row.project_id,title:"Projeto anterior",status:outputsById.has(row.project_id)?"completed":row.status,created_at:row.created_at});
    }
    const make=(tag,value="",cls="")=>{
      const child=document.createElement(tag);child.textContent=value;if(cls)child.className=cls;return child;
    };
    const states=typeof ClipStudio==="undefined"?{}:ClipStudio.states;
    const stateText=value=>states[value]||"Salvo";
    const durationText=value=>Number.isFinite(value)?Math.round(value)+" s":"Duração não disponível";
    const action=(title,project)=>{
      const link=make("a",title,"btn ghost sm");
      link.href=RabbitWorkspace.selectProject(project.id);return link;
    };
    function queueProject(project,cfg){
      const button=ClipStudio.button("Gerar cortes",async()=>{
        button.disabled=true;
        try{
          await request("/api/projects/"+project.id+"/queue",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({
            requested_clips:cfg?.requested_clips||Number(el("clip-count").value),clip_duration_target:cfg?.clip_duration_target||80})});
          feedback("studio-project-message","Trabalho enviado à fila.","good");await refreshStudio();
        }catch(err){feedback("studio-project-message",err.message,"error");}finally{button.disabled=false;}
      });
      return button;
    }
    function paint(){
      const selected=pageHasUI?RabbitWorkspace.selectedProject():"";
      const visible=selected&&projectsById.has(selected)?[projectsById.get(selected)]:Array.from(projectsById.values()).filter(project=>
        !pageHasUI||RabbitWorkspace.projectFilter(select?.value||"all",project.status));
      const review=el("review-panel");
      if(review&&!review.hidden&&review.dataset.project!==selected){
        if(typeof RabbitReviewTools!=="undefined")RabbitReviewTools.stop();
        review.hidden=true;review.removeAttribute("data-project");
      }
      root.replaceChildren();
      if(!visible.length){
        const message=make("p",projectsById.size?"Nenhum projeto nesse filtro.":"Nenhum projeto ainda. Abra o Estúdio para enviar seu primeiro vídeo.","work-empty");
        root.append(message);return;
      }
      if(selected&&projectsById.has(selected)){
        const previous=make("a","← Todos os projetos","work-inline");previous.href=RabbitWorkspace.selectProject("");root.append(previous);
      }
      const openReview=(type,item,project)=>{
        review.dataset.project=project.id;
        if(type==="plan")return ClipStudio.openPlan(item,request,refreshStudio,project);
        return ClipStudio.openOutput(item,request,()=>{if(studioFunnelAllowed)conversion("download_click");});
      };
      for(const project of visible){
        const jobsForProject=tasksById.get(project.id)||[], clips=outputsById.get(project.id)||[];
        const cfg=project.studio_settings;
        const isSelected=selected===project.id;
        const card=make("article","","rabbit-project-card");
        const heading=make("h3",project.title||"Vídeo sem título");
        const headingRow=make("div","","rabbit-project-card-heading");
        const meta=make("p",dateStr(project.created_at)+(cfg&&ClipStudio.layouts[cfg.layout]?" · "+ClipStudio.layouts[cfg.layout]:""),"rabbit-task-note");
        const listLabel=make("div");listLabel.append(heading,meta);
        headingRow.append(make("span","▷","work-project-icon"),listLabel,make("span",stateText(project.status),"work-project-state"));
        card.append(headingRow);
        const buttons=make("div","","rabbit-task-actions");
        if(project.status==="uploaded"&&p.worker_online)buttons.append(queueProject(project,cfg));
        if(cfg&&isSelected)buttons.append(ClipStudio.button("Reutilizar ajustes",()=>{studioWizard?.edit();ClipStudio.useSettings(cfg);}));
        if(!isSelected&&pageHasUI)buttons.append(action(
          clips.length?"Revisar e baixar":project.status==="failed"?"Ver motivo":"Acompanhar",project));
        if(buttons.childElementCount)card.append(buttons);
        if(isSelected){
          if(jobsForProject.length){
            const jobsSection=make("section");
            jobsSection.append(make("h4","Trabalhos de edição"));
            for(const item of jobsForProject){
              const row=make("div","","list-item");
              row.append(make("strong",stateText(item.status)));
              if(["queued","claimed","processing"].includes(item.status)&&typeof item.progress==="number"&&Number.isFinite(item.progress)){
                const pct=Math.max(0,Math.min(100,item.progress));
                const progress=make("progress");progress.value=pct;progress.max=100;progress.setAttribute("aria-label","Progresso da edição");
                row.append(progress,make("span",pct+"%"));
              }
              if(item.error_message)row.append(make("p",item.error_message));
              if(item.status==="awaiting_review")row.append(ClipStudio.button("Revisar trechos",()=>openReview("plan",item,project)));
              jobsSection.append(row);
            }
            card.append(jobsSection);
          }
          if(clips.length){
            const outputSection=make("section");outputSection.append(make("h4","Cortes produzidos"));
            clips.forEach((output,index)=>{
              const row=make("div","","list-item rabbit-output-row");
              row.append(make("strong","Corte "+(index+1)+" · "+durationText(output.duration_seconds)),
                ClipStudio.button("Revisar e baixar",()=>openReview("output",output,project)));outputSection.append(row);
            });
            card.append(outputSection);
          }else if(!jobsForProject.length){
            card.append(make("p",project.status==="draft"?"O envio ainda não foi concluído. Se não estiver na aba original, abra um novo projeto.":"Os cortes aparecerão aqui após a edição.","work-empty"));
          }
        }
        root.append(card);
      }
    }
    if(!studioHashBound&&typeof window!=="undefined"&&typeof window.addEventListener==="function"){
      studioHashBound=true;
      window.addEventListener("hashchange",()=>studioPaint?.());
    }
    studioPaint=paint;
    if(select)select.onchange=()=>{
      if(pageHasUI&&RabbitWorkspace.selectedProject())history.replaceState(null,"","/studio#studio-projects");
      paint();
    };
    paint();
  }
  async function initAdmin(){
    const status=el("admin-status"), overview=el("admin-overview"), login=el("admin-login");
    const refresh=el("admin-refresh"), logout=el("logout");
    const states=["queued","processing","completed","failed","partial","cancelled"];
    const probeButton=el("admin-asaas-probe"), probeResult=el("admin-asaas-probe-result");
    let generation=0, probeRunning=false;
    const companySection=el("cadastro-empresa"), companyForm=el("company-form");
    const companyStatus=el("company-status"), companySubmit=el("company-submit"), companyDelete=el("company-delete");
    let companyBusy=false;
    function showCompany(state){
      companySection.hidden=false;
      companyForm.hidden=typeof state?.saved!=="boolean";
      companyDelete.hidden=state?.saved!==true;
      companyStatus.textContent=state?.saved===true?"Rascunho privado salvo. Nada foi publicado."
        :state?.saved===false?"Nenhum rascunho salvo.":"Não consegui consultar o rascunho. Atualize o painel.";
      if(window.location?.hash==="#cadastro-empresa"||window.location?.hash==="#dados-vendedor")companySection.scrollIntoView({block:"start"});
    }
    async function companyAction(method,body){
      if(!companyForm||overview.hidden||companyBusy)return;
      const turn=generation;
      companyBusy=true;
      companySubmit.disabled=companyDelete.disabled=true;
      try{
        const state=await request("/api/admin/seller-company-draft",{method,cache:"no-store",credentials:"omit",redirect:"error",
          ...(body?{headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}:{})});
        if(turn!==generation||overview.hidden)return;
        companyForm.reset();
        showCompany(state);
      }catch(err){
        if(turn!==generation||overview.hidden)return;
        if(method==="GET")showCompany(null);
        else companyStatus.textContent=err.status===422?"Confira a razão social e os dígitos do CNPJ."
          :"Não consegui confirmar a alteração. Atualize o painel antes de tentar novamente.";
      }finally{
        companyBusy=false;
        companySubmit.disabled=companyDelete.disabled=false;
        if(turn!==generation&&!overview.hidden)void companyAction("GET");
      }
    }
    if(companyForm){
      companyForm.onsubmit=e=>{
        e.preventDefault();
        if(companyForm.hidden)return;
        return companyAction("POST",{legal_name:el("company-name").value,cnpj:el("company-cnpj").value});
      };
      companyDelete.onclick=()=>{
        if(!companyDelete.hidden&&!companyBusy&&confirm("Excluir o rascunho privado da empresa?"))return companyAction("DELETE");
      };
    }
    function clearOverview(){
      overview.hidden=true;
      if(companyForm){companyForm.reset();companyForm.hidden=true;companySection.hidden=true;companyDelete.hidden=true;}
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
        void companyAction("GET");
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

  async function initPartners(){
    const status=el("partner-status"), panel=el("partner-panel"), login=el("partner-login");
    const admin=new URLSearchParams(location.search).get("admin")==="1";
    const path=admin?"/api/admin/partners":"/api/partners/dashboard";
    const button=el("partner-refresh"), form=el("partner-form");
    login.href=partnersLoginPath();
    let generation=0;
    const money=n=>new Intl.NumberFormat("pt-BR",{style:"currency",currency:"BRL"}).format(n/100);
    const node=(tag,label)=>{const x=document.createElement(tag);x.textContent=label;return x;};
    function clear(){
      generation++;panel.hidden=true;form.hidden=true;
      for(const id of ["partner-coupons","partner-purchases"])el(id).replaceChildren();
    }
    async function mutate(payload){
      return request(path,{method:"POST",headers:{"Content-Type":"application/json"},
        body:JSON.stringify(payload),cache:"no-store"},false);
    }
    function paint(data){
      const codes=el("partner-coupons"), orders=el("partner-purchases");
      codes.replaceChildren();orders.replaceChildren();
      const sums=data.coupons.reduce((sum,c)=>[sum[0]+c.buyers,sum[1]+c.paid,sum[2]+c.pending,sum[3]+c.gross_cents],[0,0,0,0]);
      ["partner-buyers","partner-paid","partner-pending","partner-gross"].forEach((id,i)=>{el(id).textContent=i===3?money(sums[i]):sums[i].toLocaleString("pt-BR");});
      for(const c of data.coupons){
        const card=node("article","");card.className="partner-coupon";
        const url=new URL("/",location.origin);
        url.searchParams.set("cupom",c.code);url.hash="planos";
        card.append(node("h3",c.code),node("p",(c.active?"Ativo":"Pausado")+" · "+c.buyers+
          " compradores · "+c.paid+" pagos · "+c.pending+" pendentes · "+money(c.gross_cents)+" brutos"));
        if(c.active){
          const field=node("input","");field.value=url.href;field.readOnly=true;
          field.setAttribute("aria-label","Link do cupom "+c.code);
          const copy=node("button","Copiar link");copy.type="button";copy.className="work-btn secondary";
          copy.onclick=async()=>{try{await navigator.clipboard.writeText(field.value);copy.textContent="Link copiado";}catch(_){field.focus();field.select();}};
          card.append(field,copy);
        }
        if(admin){
          const toggle=node("button",c.active?"Pausar cupom":"Reativar cupom");
          toggle.type="button";toggle.className="work-btn secondary";
          toggle.onclick=async()=>{toggle.disabled=true;try{await mutate({code:c.code,active:!c.active});await load();}catch(e){status.textContent=e.message;toggle.disabled=false;}};
          card.append(toggle);
        }
        codes.append(card);
      }
      if(!data.coupons.length)codes.append(node("p","Nenhum cupom cadastrado."));
      for(const o of data.purchases){
        const row=node("li","");
        const packageName=packageLabels[allowedPackage(o.package)]||"Pacote avulso";
        row.append(node("strong",packageName+" · "+o.code),node("span",o.day.split("-").reverse().join("/")+
          " · "+money(o.amount_cents)+" · "+(o.state==="settled"?"Pago":"Aguardando pagamento")));
        orders.append(row);
      }
      if(!data.purchases.length)orders.append(node("li","Ainda não há compras atribuídas a esses cupons."));
    }
    async function load(){
      const turn=++generation;button.disabled=true;
      status.textContent="Consultando cupons…";login.hidden=true;
      try{
        await initConfig();
        if(turn!==generation)return;
        const data=await request(path,{cache:"no-store",redirect:"error"});
        if(turn!==generation)return;
        if(!Array.isArray(data?.coupons)||!Array.isArray(data?.purchases))throw Error("Resposta indisponível.");
        paint(data);panel.hidden=false;form.hidden=!admin;
        status.textContent="Dados atualizados.";
      }catch(e){
        if(turn!==generation)return;
        clear();button.disabled=false;
        login.hidden=e.status!==401&&e.status!==403;
        status.textContent=e.status===403?e.message:"Não foi possível carregar o painel. Confira sua sessão ou tente atualizar.";
      }finally{if(turn===generation)button.disabled=false;}
    }
    token=getSaved();
    if(!token?.access_token){location.replace(partnersLoginPath());return;}
    el("partner-title").textContent=admin?"Cupons de influenciadores":"Área do influenciador";
    el("partner-logout").onclick=()=>{clear();return signOut();};
    button.onclick=load;
    form.onsubmit=async event=>{
      event.preventDefault();
      if(!admin||form.hidden)return;
      const code=el("partner-code"), email=el("partner-email"), submit=el("partner-add");
      submit.disabled=true;
      try{await mutate({code:code.value,email:email.value});form.reset();await load();}
      catch(e){status.textContent=e.message;}
      finally{submit.disabled=false;}
    };
    window.addEventListener("pagehide",clear);
    window.addEventListener("pageshow",event=>{if(event.persisted)void load();});
    await load();
  }
  return {initLanding,initDashboard,initStudio,initAdmin,initPartners,finishGoogleOAuth,save,request,initConfig,refreshStudio,trackDemo:()=>conversion("demo_play"),trackFunnel:conversion};
})();
document.addEventListener("DOMContentLoaded",()=>{
  const page=document.body.dataset.page;
  if(page==="home")Rabbit.initLanding();
  if(page==="dashboard")Rabbit.initDashboard();
  if(page==="admin")Rabbit.initAdmin();
  if(page==="partners")Rabbit.initPartners();
  if(page==="studio")Rabbit.initStudio();
  if(page==="auth-callback")Rabbit.finishGoogleOAuth().catch(err=>{const target=document.getElementById("callback-status");if(target){target.className="status danger";target.textContent=err.message+" Volte à página inicial e tente novamente."}});
});
