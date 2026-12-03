"use strict";
(async () => {
  if (document.body.dataset.page !== "auth-reset") return;
  const msg=document.getElementById("reset-status");
  const form=document.getElementById("reset-form");
  const params=new URLSearchParams(location.hash.slice(1));
  const access=params.get("access_token"),kind=params.get("type");
  history.replaceState(null,"","/auth/reset");
  if(!access || kind!=="recovery") {
    msg.textContent="Link inválido ou expirado. Solicite uma nova recuperação na página de login.";
    msg.className="status danger";
    return;
  }
  msg.textContent="Sua identidade foi verificada. Escolha uma nova senha.";
  form.hidden=false;
  form.onsubmit=async e=>{
    e.preventDefault();
    const submit=document.getElementById("reset-submit");
    const password=document.getElementById("reset-password").value;
    const confirmation=document.getElementById("reset-confirm").value;
    if(password.length<8||password!==confirmation){
      msg.textContent="Use pelo menos 8 caracteres e confirme a mesma senha.";
      msg.className="status danger";return;
    }
    submit.disabled=true;
    try{
      const config=await (await fetch("/api/config",{cache:"no-store"})).json();
      const result=await fetch(config.supabase_url+"/auth/v1/user",{
        method:"PUT",headers:{"apikey":config.supabase_publishable_key,
         "Authorization":"Bearer "+access,"Content-Type":"application/json"},
        body:JSON.stringify({password})
      });
      if(!result.ok)throw Error("Não foi possível atualizar sua senha. Solicite outro link.");
      msg.className="status success";msg.textContent="Senha redefinida. Entre com sua nova senha.";
      form.hidden=true;
    }catch(err){msg.className="status danger";msg.textContent=err.message}
    finally{submit.disabled=false}
  };
})();
