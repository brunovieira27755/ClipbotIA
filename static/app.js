
"use strict";
const Rabbit = (() => {
  const CHECKOUTS = Object.freeze({
    essencial:"https://checkout.infinitepay.io/bruno-vieira-wma/GQ4X8BMXfR",
    creator:"https://checkout.infinitepay.io/bruno-vieira-wma/EXurHsynVT",
    studio:"https://checkout.infinitepay.io/bruno-vieira-wma/WzTp4qdcf8"
  });
  const PLANS = [
    {code:"essencial",display_name:"Essencial",price_brl:100,included_minutes:120},
    {code:"creator",display_name:"Creator",price_brl:150,included_minutes:230},
    {code:"studio",display_name:"Studio",price_brl:250,included_minutes:480}
  ];
  const el=id=>document.getElementById(id);
  let config=null, token=null,mode="login";
  function getSaved(){try{return JSON.parse(sessionStorage.getItem("rabbit_session")||"null")}catch{return null}}
  function save(x){token=x;x?sessionStorage.setItem("rabbit_session",JSON.stringify(x)):sessionStorage.removeItem("rabbit_session")}
  function feedback(id,msg,kind=""){const v=el(id);if(!v)return;v.hidden=false;v.className="feedback "+kind;v.textContent=msg}
  function clear(id){const v=el(id);if(v){v.hidden=true;v.textContent=""}}
  function showAuth(){document.getElementById("login-card")?.scrollIntoView({behavior:"smooth",block:"center"})}
  async function gotoCheckout(code){
    if(!CHECKOUTS[code])return;
    if(!token?.access_token){sessionStorage.setItem("rabbit_selected_plan",code);showAuth();feedback("auth-message","Crie sua conta ou entre antes de pagar para identificar sua solicitação.","");return}
    const tab=window.open("about:blank","_blank");
    try{
      const order=await request("/api/checkout/create",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({plan_code:code})});
      if(tab)tab.location.href=order.checkout_url;else window.location.assign(order.checkout_url);
    }catch(err){if(tab)tab.close();alert("Checkout individual não disponível: "+err.message+". Nenhum acesso foi ativado. Contate o suporte antes de pagar pelos links antigos.");}
  }
  async function initConfig(){const response=await fetch("/api/config",{cache:"no-store"});if(!response.ok)throw Error("Configuração do login indisponível");config=await response.json();if(!config.supabase_url||!config.supabase_publishable_key)throw Error("Supabase não está configurado")}
  async function renew(){
    if(!token?.refresh_token||!config)throw Error("Faça login novamente.");
    const r=await fetch(config.supabase_url+"/auth/v1/token?grant_type=refresh_token",{method:"POST",headers:{apikey:config.supabase_publishable_key,"Content-Type":"application/json"},body:JSON.stringify({refresh_token:token.refresh_token})});
    if(!r.ok){save(null);throw Error("Sua sessão expirou. Entre novamente.")}
    save(await r.json());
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
  async function signIn(email,password,signup=false){
    if(!config)await initConfig();
    const path=signup?"/auth/v1/signup":"/auth/v1/token?grant_type=password";
    const response=await fetch(config.supabase_url+path,{method:"POST",headers:{apikey:config.supabase_publishable_key,"Content-Type":"application/json"},body:JSON.stringify({email,password})});
    const result=await response.json().catch(()=>({}));
    if(!response.ok)throw Error(result.msg||result.error_description||result.message||"Não foi possível autenticar");
    if(result.access_token){save(result);return true}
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
    const redirect=location.origin+"/";
    const url=config.supabase_url+"/auth/v1/recover?redirect_to="+encodeURIComponent(redirect);
    const response=await fetch(url,{method:"POST",headers:{apikey:config.supabase_publishable_key,"Content-Type":"application/json"},body:JSON.stringify({email})});
    if(!response.ok)throw Error("Não foi possível solicitar a recuperação");
  }
  function setMode(next){
    mode=next;
    for(const name of ["login","signup"]){const tab=el("tab-"+name);if(tab){tab.classList.toggle("active",next===name);tab.setAttribute("aria-selected",String(next===name))}}
    if(el("auth-submit"))el("auth-submit").textContent=next==="login"?"Entrar na conta":"Criar minha conta";
    if(el("auth-password"))el("auth-password").autocomplete=next==="login"?"current-password":"new-password";
    clear("auth-message");
  }
  function mountAuth(){
    const form=el("auth-form");if(!form)return;
    el("tab-login").onclick=()=>setMode("login");
    el("tab-signup").onclick=()=>setMode("signup");
    form.onsubmit=async(e)=>{
      e.preventDefault();
      const submit=el("auth-submit");submit.disabled=true;clear("auth-message");
      try{
        const done=await signIn(el("auth-email").value.trim(),el("auth-password").value,mode==="signup");
        if(done){location.assign("/dashboard")}else{feedback("auth-message","Cadastro criado. Confirme seu e-mail, depois faça login.","good");setMode("login");feedback("auth-message","Confira seu e-mail de confirmação e depois entre.","good")}
      }catch(err){feedback("auth-message",err.message,"error")}finally{submit.disabled=false}
    };
    const forgot=el("forgot-password");
    if(forgot)forgot.onclick=async()=>{
      const email=el("auth-email").value.trim();
      if(!email){feedback("auth-message","Informe seu e-mail para recuperar a senha");return}
      try{await recover(email);feedback("auth-message","Se este e-mail estiver cadastrado, enviaremos instruções de recuperação.","good")}catch(err){feedback("auth-message",err.message,"error")}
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
      for(const line of ["Painel com histórico e saldo","Créditos por período contratado","Acompanhamento da assinatura","Edição online em implementação"]){const li=document.createElement("li");li.textContent=line;listEl.append(li)}
      const cta=document.createElement("button");cta.type="button";cta.className="btn "+(p.code==="creator"?"primary":"ghost")+" full";cta.textContent="Escolher "+p.display_name;cta.onclick=()=>gotoCheckout(p.code);
      card.append(heading,price,minutes,listEl,cta);target.append(card);
    }
  }
  async function initLanding(){
    mountAuth();
    for(const id of ["header-login","hero-login"]){const button=el(id);if(button)button.onclick=showAuth}
    token=getSaved();
    if(token?.access_token){
      const nav=el("header-login");if(nav){nav.textContent="Meu painel";nav.onclick=()=>location.assign("/dashboard")}
    }
    renderPlans(PLANS);
    try{const r=await fetch("/api/plans");const p=await r.json();if(Array.isArray(p.plans)&&p.plans.length)renderPlans(p.plans)}catch(_){}
    const lastPlan=sessionStorage.getItem("rabbit_selected_plan");
    if(lastPlan&&el("plan-hint"))el("plan-hint").textContent="Plano selecionado: "+lastPlan+". Entre para continuar com o pagamento.";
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
  async function initDashboard(){
    token=getSaved();
    if(!token?.access_token){location.replace("/");return}
    try{await initConfig();await verifyReturnFromCheckout();const me=await request("/api/me");
      if(el("account-email"))el("account-email").textContent=me.email||"Conta conectada";
      if(el("account-plan"))el("account-plan").textContent=me.plan||"Sem assinatura";
      if(el("account-balance"))el("account-balance").textContent=String(me.available_minutes||0);
      if(el("account-expiry"))el("account-expiry").textContent=dateStr(me.period_end);
      if(el("account-status")){
        el("account-status").className="status "+(me.subscription_active?"success":"danger");
        el("account-status").textContent=me.subscription_active?"Assinatura confirmada.":"Assinatura não confirmada ou expirada. O editor permanece bloqueado.";
      }
      if(el("upload-state"))el("upload-state").textContent="O motor de edição online ainda não está implantado. O upload será habilitado apenas após sua integração segura.";
      const claims=await request("/api/payment-claims");
      const root=el("claim-list");if(root){root.replaceChildren();if(!claims.claims?.length)root.textContent="Nenhuma solicitação enviada.";else for(const c of claims.claims){const line=document.createElement("div");line.className="list-item";line.textContent=c.plan_code.toUpperCase()+" · "+(c.status==="pending"?"Em conferência":c.status==="approved"?"Aprovado":"Rejeitado")+" · "+dateStr(c.created_at);root.append(line)}}
    }catch(err){if(el("account-status")){el("account-status").className="status danger";el("account-status").textContent="Não foi possível validar sua sessão: "+err.message}}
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
  async function initAdmin(){
    token=getSaved();if(!token?.access_token){location.replace("/");return}
    try{await initConfig();const r=await request("/api/admin/overview");
      el("admin-status").className="status success";el("admin-status").textContent="Acesso administrativo autorizado.";
      el("admin-count").textContent=String(r.pending_claims||0);
      const container=el("admin-list");container.replaceChildren();for(const c of (r.claims||[])){const row=document.createElement("div");row.className="list-item";row.textContent=c.plan_code+" · "+c.user_id+" · "+c.reference+" · "+c.created_at;container.append(row)}
    }catch(err){el("admin-status").textContent="Área administrativa indisponível: "+err.message}
    if(el("logout"))el("logout").onclick=signOut;
  }
  return {initLanding,initDashboard,initAdmin,save};
})();
document.addEventListener("DOMContentLoaded",()=>{
  const page=document.body.dataset.page;
  if(page==="home")Rabbit.initLanding();
  if(page==="dashboard")Rabbit.initDashboard();
  if(page==="admin")Rabbit.initAdmin();
});
