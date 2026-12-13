"use strict";
(() => {
  const get=id=>document.getElementById(id);
  const overview=get("admin-overview"), section=get("cadastro-cpf");
  const form=get("seller-cpf-form"), status=get("seller-cpf-status");
  const consent=get("seller-cpf-consent"), submit=get("seller-cpf-submit");
  if(!overview||!section||!form||!status||!consent||!submit||typeof Rabbit==="undefined")return;
  const endpoint="/api/admin/seller-identity";
  const options={cache:"no-store",credentials:"omit",redirect:"error"};
  let epoch=0, saving=false;
  function toggleSubmit(){submit.disabled=overview.hidden||form.hidden||saving||!consent.checked;}
  function display(r){
    if(typeof r?.published!=="boolean"||typeof r?.address_ready!=="boolean")throw Error("status");
    form.hidden=r.published||!r.address_ready;
    status.textContent=r.published?"Identificação publicada. As vendas não são ligadas por esta tela."
      :r.address_ready?"O endereço já está configurado. Confira os dados antes de autorizar a publicação."
      :"O endereço público precisa estar configurado antes da publicação.";
    toggleSubmit();
  }
  async function sync(){
    const seq=++epoch;
    form.reset();form.hidden=true;section.hidden=overview.hidden;toggleSubmit();
    if(overview.hidden)return;
    status.textContent="Consultando publicação…";
    if(location.hash==="#cadastro-cpf")section.scrollIntoView({block:"start"});
    try{
      const r=await Rabbit.request(endpoint,options);
      if(seq===epoch&&!overview.hidden)display(r);
    }catch(_){if(seq===epoch&&!overview.hidden)status.textContent="Não foi possível conferir a publicação. Atualize o painel.";}
  }
  consent.addEventListener("change",toggleSubmit);
  form.addEventListener("submit",async e=>{
    e.preventDefault();
    if(submit.disabled||overview.hidden||form.hidden||!form.reportValidity())return;
    const seq=epoch;
    saving=true;toggleSubmit();
    const body=JSON.stringify({full_name:get("seller-cpf-name").value,cpf:get("seller-cpf-number").value,consent_to_publication:consent.checked});
    // Never persist or echo personal fields. A new attempt requires a fresh consent.
    form.reset();
    try{
      const r=await Rabbit.request(endpoint,{...options,method:"POST",headers:{"Content-Type":"application/json"},body},false);
      if(seq!==epoch||overview.hidden)return;
      if(r?.published!==true)throw Error("not confirmed");
      display({published:true,address_ready:true});
    }catch(err){if(seq===epoch&&!overview.hidden)status.textContent=err.status===422
        ?"Confira nome e CPF. Nada foi confirmado."
        :"Não consegui confirmar a publicação. Atualize para verificar antes de reenviar.";}
    finally{saving=false;toggleSubmit();}
  });
  new MutationObserver(sync).observe(overview,{attributes:true,attributeFilter:["hidden"]});
  void sync();
})();
