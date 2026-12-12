"use strict";
(() => {
  // The provider may append implicit-session tokens. This handoff neither
  // consumes nor persists them; make a normal password sign-in instead.
  const error = new URLSearchParams(location.hash.slice(1)).has("error")
    || new URLSearchParams(location.search).has("error");
  history.replaceState(null,"","/auth/confirmed");
  if(error)document.addEventListener("DOMContentLoaded",()=>{
    document.getElementById("confirm-status").textContent=
      "Não deu para confirmar por este link. Se você já confirmou antes, entre normalmente com o mesmo e-mail.";
  },{once:true});
})();
