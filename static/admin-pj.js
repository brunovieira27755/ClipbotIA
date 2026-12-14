"use strict";
(() => {
 const get=id=>document.getElementById(id), overview=get("admin-overview");
 const section=get("checkout-cnpj"),form=get("pj-checkout-form"),status=get("pj-checkout-status");
 const consent=get("pj-consent"),submit=get("pj-submit");
 if(!overview||!section||!form||!status||!consent||!submit||typeof Rabbit==="undefined")return;
 const endpoint="/api/admin/seller-company-public", opts={cache:"no-store",credentials:"omit",redirect:"error"};
 let epoch=0,busy=false;
 const refreshButton=()=>{submit.disabled=overview.hidden||form.hidden||busy||!consent.checked;};
 async function sync(){
  const seq=++epoch;form.reset();form.hidden=true;section.hidden=overview.hidden;refreshButton();
  if(overview.hidden)return;
  if(location.hash==="#checkout-cnpj")section.scrollIntoView({block:"start"});
  status.textContent="Consultando…";
  try {
   const data=await Rabbit.request(endpoint,opts);
   if(seq!==epoch||overview.hidden)return;
   if(typeof data?.saved!=="boolean"||typeof data?.active!=="boolean")throw Error();
   form.hidden=data.active;
   status.textContent=data.active
    ?(data.merchant_matches?"Identificação vinculada ao perfil CNPJ.":"A identificação não corresponde ao perfil CNPJ configurado.")
    :data.saved?"Dados salvos. A ativação do checkout não foi feita por esta tela.":"Confira os dados do perfil CNPJ antes de salvar.";
   refreshButton();
  }catch(_){if(seq===epoch&&!overview.hidden)status.textContent="Não foi possível consultar o cadastro.";}
 }
 consent.addEventListener("change",refreshButton);
 form.addEventListener("submit",async e=>{
  e.preventDefault();if(submit.disabled||!form.reportValidity())return;
  const seq=epoch;
  const body=JSON.stringify({legal_name:get("pj-name").value,cnpj:get("pj-cnpj").value,public_address:get("pj-address").value,merchant_handle:get("pj-handle").value,consent_to_publication:consent.checked});
  busy=true;form.reset();refreshButton();
  try{
   const result=await Rabbit.request(endpoint,{...opts,method:"POST",headers:{"Content-Type":"application/json"},body},false);
   if(seq!==epoch||overview.hidden)return;
   if(result?.saved!==true)throw Error();
   status.textContent="Dados salvos. O checkout CNPJ ainda não foi ativado.";
  }catch(e){if(seq===epoch&&!overview.hidden)status.textContent=e.status===422?"Confira o CNPJ, o endereço, a InfiniteTag e a autorização.":"Cadastro não confirmado. Atualize antes de reenviar.";}
  finally{busy=false;refreshButton();}
 });
 new MutationObserver(sync).observe(overview,{attributes:true,attributeFilter:["hidden"]});void sync();
})();
