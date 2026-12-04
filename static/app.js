
"use strict";
const Rabbit = (() => {
  const CHECKOUTS = Object.freeze({
    essencial:"https://invoice.infinitepay.io/plans/bruno-vieira-wma/ImWzD0Zmd7",
    creator:"https://invoice.infinitepay.io/plans/bruno-vieira-wma/aLO26pbmzy",
    studio:"https://invoice.infinitepay.io/plans/bruno-vieira-wma/61imJVYbL2"
  });
  const PLANS = [
    {code:"essencial",display_name:"Essencial",price_brl:100,included_minutes:120},
    {code:"creator",display_name:"Creator",price_brl:150,included_minutes:230},
    {code:"studio",display_name:"Studio",price_brl:250,included_minutes:480}
  ];
  const el=id=>document.getElementById(id);
  const PREVIEW_UPLOAD_LIMITS=Object.freeze({min_bytes:1024,max_bytes:50000000});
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
  let config=null, token=null,mode="login";
  let authTrigger=null, authPending=false;
  function getSaved(){try{return JSON.parse(sessionStorage.getItem("rabbit_session")||"null")}catch{return null}}
  function save(x){token=x;x?sessionStorage.setItem("rabbit_session",JSON.stringify(x)):sessionStorage.removeItem("rabbit_session")}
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
  async function gotoCheckout(code, trigger){
    if(!CHECKOUTS[code])return;
    if(!config){try{await initConfig()}catch(err){alert(err.message);return}}
    const sandbox=config.billing_mode==="abacatepay_sandbox" && new URLSearchParams(location.search).get("abacate_test")==="1";
    const asaasSandbox=config.asaas_sandbox_enabled===true && new URLSearchParams(location.search).get("asaas_test")==="1";
    if(!config.sales_enabled && !sandbox && !asaasSandbox){alert("As assinaturas ainda não estão disponíveis: o editor online está em validação. Nenhuma cobrança foi iniciada.");return}
    if(!token?.access_token){
      showAuth("login",trigger);
      const hint=el("plan-hint");
      hint.textContent="Entre ou crie sua conta para contratar o plano "+PLANS.find(plan=>plan.code===code).display_name+".";
      hint.hidden=false;
      return;
    }
    if(asaasSandbox){
      try{
        const result=await request("/api/asaas/sandbox/checkout",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({plan_code:code})});
        const target=new URL(result.checkout_url);
        if(result.sandbox!==true||target.origin!=="https://sandbox.asaas.com"||!/^\/000\/checkoutSession\/show\/[A-Za-z0-9_-]{8,120}$/.test(target.pathname)||target.search||target.hash||target.username||target.password)throw Error("Destino de checkout de teste inválido");
        location.assign(target.href);
      }catch(err){alert(err.message)}
      return;
    }
    if(config.billing_mode==="abacatepay_subscription"||sandbox){
      try{
        const result=await request("/api/abacatepay/checkout",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({plan_code:code})});
        const target=new URL(result.checkout_url);
        if(target.origin!=="https://app.abacatepay.com"||!target.pathname.startsWith("/pay/bill_"))throw Error("Destino de checkout inválido");
        location.assign(target.href);
      }catch(err){alert(err.message)}
      return;
    }
    // These are InfinitePay Recorrência links, NOT Checkout Integrado orders.
    // They do not provide a verified customer payment event to this application.
    window.open(CHECKOUTS[code],"_blank","noopener,noreferrer");
  }
  async function initConfig(){const response=await fetch("/api/config",{cache:"no-store"});if(!response.ok)throw Error("Configuração do login indisponível");config=await response.json();if(!config.supabase_url||!config.supabase_publishable_key)throw Error("Supabase não está configurado")}
  async function renew(){
    if(!token?.refresh_token||!config)throw Error("Faça login novamente.");
    const r=await fetch(config.supabase_url+"/auth/v1/token?grant_type=refresh_token",{method:"POST",headers:{apikey:config.supabase_publishable_key,"Content-Type":"application/json"},body:JSON.stringify({refresh_token:token.refresh_token})});
    if(!r.ok){save(null);throw Error("Sua sessão expirou. Entre novamente.")}
    const refreshed=await r.json();if(!refreshed.expires_at && refreshed.expires_in)refreshed.expires_at=Math.floor(Date.now()/1000)+refreshed.expires_in;
    save(refreshed);
  }
  async function request(path,opts={},retry=true){
    if(!token?.access_token)throw Error("Faça login para continuar");
    if(token.expires_at && token.expires_at-Date.now()/1000 < 45)await renew();
    let res=await fetch(path,{...opts,headers:{...(opts.headers||{}),Authorization:"Bearer "+token.access_token}});
    if(res.status===401&&retry&&token.refresh_token){await renew();return request(path,opts,false)}
    const data=await res.json().catch(()=>({}));
    if(!res.ok)throw Error(typeof data.detail==="string"?data.detail:"Falha na solicitação");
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
    if(config&&token?.access_token){
      try{await fetch(config.supabase_url+"/auth/v1/logout",{method:"POST",headers:{apikey:config.supabase_publishable_key,Authorization:"Bearer "+token.access_token}})}catch(_){}
    }
    save(null);location.href="/";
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
      if(!CHECKOUTS[p.code])continue;
      const card=document.createElement("article");
      card.className="card"+(p.code==="creator"?" featured":"");
      if(p.code==="creator"){const ribbon=document.createElement("span");ribbon.className="ribbon";ribbon.textContent="MAIS ESCOLHIDO";card.append(ribbon)}
      const heading=document.createElement("h3");heading.className="card-label";heading.textContent=p.display_name;
      const price=document.createElement("div");price.className="price";price.textContent="R$ "+Number(p.price_brl).toLocaleString("pt-BR");
      const per=document.createElement("small");per.textContent=" /mês";price.append(per);
      const minutes=document.createElement("div");minutes.className="minutes";minutes.textContent=p.included_minutes+" minutos de vídeos originais";
      const listEl=document.createElement("ul");listEl.className="features-list";
      for(const line of ["Painel com histórico e saldo","Créditos por período contratado","Acompanhamento da assinatura","Prévia: MP4 de até "+maxUploadLabel()+" por arquivo"]){const li=document.createElement("li");li.textContent=line;listEl.append(li)}
      const cta=document.createElement("button");
      cta.type="button";
      cta.className="btn "+(p.code==="creator"?"primary":"ghost")+" full";
      cta.textContent=(["abacate_test","asaas_test"].some(k=>new URLSearchParams(location.search).get(k)==="1")?"Testar ":"Assinar ")+p.display_name;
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
      initConfig().then(()=>{const note=el("sales-note");if(note)note.hidden=config.sales_enabled===true;}).catch(()=>{}),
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
    if(q.get("abacate_return")==="1"){
      history.replaceState({},"",location.pathname);
      const notice=el("payment-return");
      if(notice){notice.hidden=false;notice.textContent="O checkout foi encerrado. Os minutos aparecem após a confirmação do pagamento pela AbacatePay. Atualize seu painel para conferir."}
      return;
    }
    const order_nsu=q.get("order_nsu"),transaction_nsu=q.get("transaction_nsu"),slug=q.get("slug");
    if(!order_nsu||!transaction_nsu||!slug)return;
    history.replaceState({},"",location.pathname);
    try{
      const result=await request("/api/checkout/verify",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({order_nsu,transaction_nsu,slug})});
      if(el("payment-return")){el("payment-return").hidden=false;el("payment-return").textContent=result.status==="paid"?"Pagamento verificado pela InfinitePay. Atualize seu saldo.":"Pagamento ainda não confirmado. Nenhum crédito liberado."}
    }catch(err){if(el("payment-return")){el("payment-return").hidden=false;el("payment-return").textContent="Pagamento não confirmado: "+err.message}}
  }
  async function initDashboard(){
    token=getSaved();
    if(!token?.access_token){location.replace("/");return}
    let accountLoaded=false;
    function showEditorStatus(title,detail){
      const heading=el("editor-access-title"), copy=el("upload-state");
      if(heading)heading.textContent=title;
      if(copy)copy.textContent=detail;
    }
    try{await initConfig();await verifyReturnFromCheckout();const me=await request("/api/me");
      if(el("account-email"))el("account-email").textContent=me.email||"Conta conectada";
      if(el("account-plan"))el("account-plan").textContent=me.plan||"Sem assinatura";
      if(el("account-balance"))el("account-balance").textContent=String(me.available_minutes||0);
      if(el("account-expiry"))el("account-expiry").textContent=dateStr(me.period_end);
      if(el("account-status")){
        el("account-status").className="status "+(me.subscription_active?"success":"");
        el("account-status").textContent=me.subscription_active?"Acesso ativo.":"Sua conta está conectada, mas o envio de vídeos não está liberado.";
      }
      if(!me.subscription_active)showEditorStatus("Estúdio em modo de visualização","Você pode abrir o estúdio. Para enviar um vídeo e gerar cortes, é preciso ter acesso ativo.");
      else if(me.editing_engine_online===true)showEditorStatus("Editor disponível","Abra o estúdio para enviar um MP4 e gerar cortes.");
      else showEditorStatus("Processamento temporariamente indisponível","Seu acesso está ativo. Você ainda pode abrir o estúdio e consultar seus projetos.");
      accountLoaded=true;
      const claims=await request("/api/payment-claims");
      const root=el("claim-list");if(root){root.replaceChildren();if(!claims.claims?.length)root.textContent="Nenhuma solicitação enviada.";else for(const c of claims.claims){const line=document.createElement("div");line.className="list-item";line.textContent=c.plan_code.toUpperCase()+" · "+(c.status==="pending"?"Em conferência":c.status==="approved"?"Aprovado":"Rejeitado")+" · "+dateStr(c.created_at);root.append(line)}}
    }catch(err){
      if(!accountLoaded){
        showEditorStatus("Não foi possível consultar o editor","Atualize o painel para checar seu acesso e a disponibilidade.");
        if(el("account-status")){el("account-status").className="status danger";el("account-status").textContent="Não foi possível validar sua sessão: "+err.message}
      }else if(el("claim-list"))el("claim-list").textContent="Não foi possível consultar o histórico agora.";
    }
    const form=el("claim-form");
    if(form)form.onsubmit=async(e)=>{
      e.preventDefault();const b=el("claim-submit");b.disabled=true;
      try{
        const result=await request("/api/payment-claims",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({plan_code:el("claim-plan").value,reference:el("claim-ref").value.trim()})});
        feedback("claim-message",result.message,"good");el("claim-ref").value="";setTimeout(()=>location.reload(),900);
      }catch(err){feedback("claim-message",err.message,"error")}finally{b.disabled=false}
    };
    const logout=el("logout");if(logout)logout.onclick=signOut;
    const refresh=el("refresh-dashboard");if(refresh)refresh.onclick=()=>location.reload();
  }

  const TUS_PATH="/storage/v1/upload/resumable";
  const TUS_CHUNK_BYTES=6*1024*1024; // Required by Supabase, except the final chunk.
  const TUS_VERSION="1.0.0";
  const TUS_RETRY_MS=[200,650,1500];
  const isTusTransient=response=>!response||[408,409,423,429].includes(response.status)||response.status>=500;
  const waitForUploadRetry=delay=>new Promise(resolve=>setTimeout(resolve,delay));

  function tusEndpoint(project){
    const projectRef=/^https:\/\/([a-z0-9]{20})\.supabase\.co\/?$/.exec(config.supabase_url)?.[1];
    const expected=projectRef&&"https://"+projectRef+".storage.supabase.co"+TUS_PATH;
    const offered=project.resumable_upload;
    const source=/^([a-f0-9-]{36})\/([a-f0-9-]{36})\/source\.mp4$/.exec(project.source_path||"");
    if(!expected||offered?.endpoint!==expected||offered?.chunk_bytes!==TUS_CHUNK_BYTES||source?.[2]!==project.id){
      throw Error("Destino de envio resumível indisponível.");
    }
    return expected;
  }

  function tusLocation(header,endpoint){
    if(!header||header.length>1024)throw Error("O armazenamento não confirmou a sessão de envio.");
    const resource=new URL(header,endpoint);
    if(resource.origin!==new URL(endpoint).origin||resource.search||resource.hash||resource.username||resource.password||
       !resource.pathname.startsWith(TUS_PATH+"/")||!/^[-_a-zA-Z0-9]{8,512}$/.test(resource.pathname.slice(TUS_PATH.length+1))){
      throw Error("O armazenamento devolveu um destino de envio inválido.");
    }
    return resource.href;
  }

  async function tusFetch(url,method,headers={},body){
    if(!token?.access_token)throw Error("Faça login para continuar.");
    if(token.expires_at && token.expires_at-Date.now()/1000 < 45)await renew();
    const send=()=>{
      const signal=typeof AbortSignal!=="undefined"&&AbortSignal.timeout?AbortSignal.timeout(180000):undefined;
      return fetch(url,{method,headers:{...headers,"Tus-Resumable":TUS_VERSION,Authorization:"Bearer "+token.access_token},
        body,signal,redirect:"error",credentials:"omit",cache:"no-store"});
    };
    let result=await send();
    if(result.status===401&&token.refresh_token){await renew();result=await send()}
    return result;
  }

  function tusByteHeader(response,name){
    const raw=response.headers.get(name);
    if(!/^\d{1,15}$/.test(raw||""))throw Error("Não foi possível confirmar o progresso do arquivo.");
    return Number(raw);
  }

  async function tusRemoteOffset(state,size){
    let result;
    try{result=await tusFetch(state.resource,"HEAD")}catch(_){return null}
    if(result.status===404||result.status===410){
      state.expired=true;
      throw Error("A sessão de envio expirou. Clique em enviar para iniciar outra.");
    }
    if(isTusTransient(result))return null;
    if(!result.ok)throw Error("O armazenamento não autorizou a retomada deste arquivo.");
    const offset=tusByteHeader(result,"Upload-Offset");
    if(tusByteHeader(result,"Upload-Length")!==size||offset<state.confirmed||offset>state.attemptEnd){
      throw Error("O progresso informado pelo armazenamento não corresponde ao arquivo.");
    }
    return offset;
  }

  async function uploadResumable(state,file){
    const endpoint=tusEndpoint(state.project);
    if(!state.resource){
      const metadata={bucketName:"videos-originais",objectName:state.project.source_path,contentType:"video/mp4"};
      const header=Object.entries(metadata).map(([key,value])=>key+" "+btoa(value)).join(",");
      const response=await tusFetch(endpoint,"POST",{"Upload-Length":String(file.size),"Upload-Metadata":header});
      if(response.status!==201)throw Error("Não foi possível iniciar o envio resumível.");
      state.resource=tusLocation(response.headers.get("Location"),endpoint);
    }else if(state.confirmed<file.size){
      const offset=await tusRemoteOffset(state,file.size);
      if(offset===null)throw Error("Conexão instável. Mantenha esta aba aberta e clique em enviar para retomar.");
      state.confirmed=offset;
    }
    let retries=0;
    while(state.confirmed<file.size){
      const start=state.confirmed,end=Math.min(start+TUS_CHUNK_BYTES,file.size);
      state.attemptEnd=end;
      let response;
      try{
        response=await tusFetch(state.resource,"PATCH",{
          "Content-Type":"application/offset+octet-stream","Upload-Offset":String(start)
        },file.slice(start,end));
      }catch(_){}
      if(response?.status===204){
        if(tusByteHeader(response,"Upload-Offset")!==end)throw Error("Não foi possível confirmar este trecho do arquivo.");
        state.confirmed=end;
        retries=0;
      }else if(isTusTransient(response)){
        let offset=null;
        while(retries<TUS_RETRY_MS.length&&offset===null){
          await waitForUploadRetry(TUS_RETRY_MS[retries++]);
          offset=await tusRemoteOffset(state,file.size);
        }
        if(offset===null)throw Error("Envio pausado. Mantenha esta aba aberta e clique em enviar para retomar.");
        if(offset>start)retries=0;
        state.confirmed=offset;
      }else if(response.status===404||response.status===410){
        state.expired=true;
        throw Error("A sessão de envio expirou. Clique em enviar para iniciar outra.");
      }else{
        throw Error("O armazenamento recusou este trecho. Confira a conexão ou o tamanho do arquivo.");
      }
      feedback("upload-message","Enviando MP4: "+Math.floor(state.confirmed*100/file.size)+"%...");
    }
  }

  async function initStudio(){
    token=getSaved();if(!token?.access_token){location.replace("/");return}
    const status=el("studio-status"),list=el("studio-projects");
    try{
      await initConfig();
      const me=await request("/api/me");
      if(!me.subscription_active){status.className="status danger";status.textContent="Você está no modo de visualização. O envio de vídeos exige acesso ativo na sua conta.";el("upload-btn").disabled=true;return}
      const data=await request("/api/projects");
      readUploadLimits(data.upload_limits);
      const fileLabel=document.querySelector('label[for="project-file"]');
      if(fileLabel)fileLabel.textContent="Vídeo original (MP4, até "+maxUploadLabel()+" por arquivo)";
      status.className="status "+(data.worker_online?"success":"");
      status.textContent=data.worker_online?"Seu armazenamento está ativo e um worker está configurado.":"Armazenamento privado disponível. O worker de edição ainda não está habilitado.";
      await refreshStudio();
    }catch(err){status.className="status danger";status.textContent=err.message;el("upload-btn").disabled=true}
    const form=el("project-form");
    let pendingUpload=null; // Never persist credentials or the upload resource URL.
    form.onsubmit=async(e)=>{
      e.preventDefault();
      const button=el("upload-btn");if(button.disabled)return;button.disabled=true;
      const file=el("project-file").files[0];
      try{
        checkSourceFile(file);
        if(pendingUpload?.file!==file||pendingUpload?.expired)pendingUpload=null;
        let project=pendingUpload?.project;
        if(!project){
          feedback("upload-message","Criando projeto protegido...");
          project=await request("/api/projects",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({title:el("project-title").value.trim(),source_size_bytes:file.size})});
        }
        readUploadLimits(project);
        checkSourceFile(file);
        feedback("upload-message","Enviando arquivo para a pasta privada...");
        if(project.resumable_upload){
          pendingUpload=pendingUpload||{file,project,resource:null,confirmed:0,attemptEnd:0};
          await uploadResumable(pendingUpload,file);
        }else{
          const response=await fetch(project.storage_url,{method:"POST",headers:{"apikey":config.supabase_publishable_key,"Authorization":"Bearer "+token.access_token,"Content-Type":"video/mp4","x-upsert":"false"},body:file});
          if(!response.ok){
            const failure=await response.json().catch(()=>({}));
            if(response.status===413||failure?.statusCode==="413"||failure?.statusCode===413)throw Error("O armazenamento recusou o tamanho deste arquivo. Escolha um MP4 menor que "+maxUploadLabel()+".");
            throw Error("Não foi possível enviar o vídeo. Confira a conexão e tente de novo.");
          }
        }
        await request("/api/projects/"+project.id+"/upload-complete",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({source_size_bytes:file.size})});
        pendingUpload=null;
        feedback("upload-message","MP4 armazenado. O processamento ainda depende da disponibilidade do worker.","good");
        form.reset();await refreshStudio();
      }catch(err){feedback("upload-message",err.message,"error")}finally{button.disabled=false}
    };
    if(el("refresh-studio"))el("refresh-studio").onclick=refreshStudio;
    if(el("logout"))el("logout").onclick=signOut;
  }
  async function refreshStudio(){
    const p=await request("/api/projects");
    const root=el("studio-projects");root.replaceChildren();
    if(!p.projects.length)root.textContent="Nenhum projeto criado.";
    for(const project of p.projects){
      const line=document.createElement("div");line.className="list-item";
      const label=document.createElement("strong");label.textContent=project.title+" · "+project.status;
      line.append(label);
      if(project.status==="uploaded"&&p.worker_online){
        const button=document.createElement("button");button.className="btn ghost sm";button.textContent="Gerar cortes com IA";
        button.onclick=async()=>{
          button.disabled=true;
          try{
            const result=await request("/api/projects/"+project.id+"/queue",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({requested_clips:Number(el("clip-count").value),clip_duration_target:80})});
            feedback("upload-message","Trabalho criado: "+result.job_id,"good");await refreshStudio();
          }catch(err){feedback("upload-message",err.message,"error")}finally{button.disabled=false}
        };line.append(button);
      }
      root.append(line)
    }
    const jobs=await request("/api/jobs");const j=el("studio-jobs");j.replaceChildren();
    if(!jobs.jobs.length)j.textContent="Nenhum trabalho solicitado.";
    for(const item of jobs.jobs){const line=document.createElement("div");line.className="list-item";line.textContent=item.id.slice(0,8)+" · "+item.status+" · "+item.progress+"%"+(item.error_message?" · "+item.error_message:"");j.append(line)}
    const outputs=await request("/api/outputs");const o=el("studio-outputs");o.replaceChildren();
    if(!outputs.outputs.length)o.textContent="Nenhum corte disponível.";
    for(const item of outputs.outputs){
      const button=document.createElement("button");button.className="btn ghost sm";button.textContent="Baixar MP4";
      button.onclick=async()=>{try{const result=await request("/api/outputs/"+item.id+"/download");window.open(result.url,"_blank","noopener,noreferrer")}catch(err){feedback("upload-message",err.message,"error")}};
      const line=document.createElement("div");line.className="list-item";line.append("Corte "+item.id.slice(0,8)+" · ",button);o.append(line)
    }
  }
  async function initAdmin(){
    token=getSaved();if(!token?.access_token){location.replace("/");return}
    try{await initConfig();const r=await request("/api/admin/overview");
      el("admin-status").className="status success";el("admin-status").textContent="Acesso administrativo autorizado.";
      el("admin-count").textContent=String(r.pending_claims||0);
      const container=el("admin-list");container.replaceChildren();for(const c of (r.claims||[])){const row=document.createElement("div");row.className="list-item";row.textContent=c.plan_code+" · "+c.user_id+" · "+c.reference+" · "+c.created_at;container.append(row)}
    }catch(err){el("admin-status").textContent="Área administrativa indisponível: "+err.message}
    const approveForm=el("admin-approval-form");
    if(approveForm)approveForm.onsubmit=async(e)=>{
      e.preventDefault();
      const button=el("review-submit");button.disabled=true;
      try{
        if(!el("review-confirm").checked)throw Error("Confirme a verificação independente do pagamento");
        const result=await request("/api/admin/approve-recurring-payment",{
          method:"POST",headers:{"Content-Type":"application/json"},
          body:JSON.stringify({
            claim_id:el("review-claim").value.trim(),
            provider_payment_id:el("review-transaction").value.trim(),
            amount_cents:Number(el("review-amount").value),
            confirmed_email:el("review-email").value.trim()
          })
        });
        feedback("admin-feedback","Mensalidade registrada e créditos liberados: "+result.minutes+" minutos.","good");
        approveForm.reset();
      }catch(err){feedback("admin-feedback","Não foi possível aprovar: "+err.message,"error")}
      finally{button.disabled=false}
    };
    if(el("logout"))el("logout").onclick=signOut;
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
