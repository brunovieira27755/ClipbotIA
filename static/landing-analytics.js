(() => {
  "use strict";
  const project = document.currentScript?.dataset.project;
  if (!/^[a-z0-9]{10}$/.test(project || "") || location.pathname !== "/") return;
  const root = document.documentElement, key = "rabbit_clarity_consent_v1";
  const panel = document.getElementById("cookie-analytics"), prefs = document.getElementById("cookie-preferences");
  const allow = document.getElementById("cookie-allow"), decline = document.getElementById("cookie-decline");
  if (!panel || !prefs || !allow || !decline) return;
  const days = 90 * 86400 * 1000;
  const safeHash = new Set(["", "#teste", "#planos", "#demonstracao", "#como-funciona", "#duvidas", "#publicacao", "#conteudo", "#cookie-preferences"]);
  const mayMeasure = () => {
    try {
      // No provider script can be present in a document holding a Rabbit session
      // or auth form. Unknown fragments may be credential-bearing auth returns.
      return safeHash.has(location.hash) && navigator.globalPrivacyControl !== true
        && !sessionStorage.getItem("rabbit_session")
        && !sessionStorage.getItem("rabbit_oauth_verifier")
        && !document.getElementById("login-card")?.open;
    } catch { return false; }
  };
  function stored() {
    try {
      const x = JSON.parse(localStorage.getItem(key));
      return x?.project === project && Date.now() >= x.at && Date.now()-x.at < days
        && ["granted", "denied"].includes(x.value) ? x.value : null;
    } catch { return null; }
  }
  function save(value) {
    try { localStorage.setItem(key, JSON.stringify({value, at:Date.now(), project}));return true; }
    catch { return false; }
  }
  function signal(value) {
    window.clarity("consentv2", {ad_Storage:"denied", analytics_Storage:value});
  }
  function start() {
    if (root.dataset.rabbitClarity === "active" || !mayMeasure() || stored() !== "granted") return;
    if (window.clarity) return;
    root.dataset.rabbitClarity = "active";
    window.clarity = function () { (window.clarity.q = window.clarity.q || []).push(arguments); };
    signal("granted");
    const script = document.createElement("script");
    script.async = true;
    script.referrerPolicy = "no-referrer";
    script.src = "https://www.clarity.ms/tag/" + project;
    document.head.append(script);
  }
  function stop() {
    if (root.dataset.rabbitClarity !== "active") return;
    if(typeof window.clarity === "function")signal("denied");
    // The vendor can continue cookieless tracking after ConsentV2 denied.
    // Reload into a document that never loads the vendor after revocation.
    location.reload();
  }
  function clearOwnCookies() {
    for (const name of ["_clck", "_clsk"]) {
      document.cookie = name + "=; Max-Age=0; Path=/; Secure; SameSite=Lax";
      if (location.hostname === "app.rabbitdesign.com.br" || location.hostname === "rabbitdesign.com.br")
        document.cookie = name + "=; Max-Age=0; Path=/; Domain=rabbitdesign.com.br; Secure; SameSite=Lax";
    }
  }

  prefs.hidden = false;
  prefs.onclick = () => { panel.hidden = !panel.hidden; if (!panel.hidden) decline.focus(); };
  allow.onclick = () => {
    if (navigator.globalPrivacyControl === true) return;
    if (save("granted")) start();
    panel.hidden = true; prefs.focus({preventScroll:true});
  };
  decline.onclick = () => {
    save("denied"); clearOwnCookies(); panel.hidden = true;
    prefs.focus({preventScroll:true}); stop();
  };
  function sync() {
    if (root.dataset.rabbitClarity === "active" && (!mayMeasure() || stored() !== "granted")) { stop();return; }
    if(location.hash === "#cookie-preferences")panel.hidden = false;
    if(stored() === "granted")start();
  }
  allow.disabled = navigator.globalPrivacyControl === true;
  const decision = stored();
  panel.hidden = !(location.hash === "#cookie-preferences" || (decision === null && mayMeasure()));
  if (decision === "granted") start();
  window.addEventListener("storage", e => { if(e.key === key || e.key === null)sync(); });
  window.addEventListener("pageshow", sync);
  window.addEventListener("hashchange", sync);
})();
