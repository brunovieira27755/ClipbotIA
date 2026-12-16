"use strict";
(() => {
  if (document.body.dataset.page !== "studio") return;
  const byId = id => document.getElementById(id);
  const state = { active: null, enabled: false, busy: false, threads: [] };
  const nodes = {
    threads: byId("chat-threads"), messages: byId("chat-messages"),
    input: byId("chat-input"), form: byId("chat-form"), send: byId("chat-send"),
    status: byId("chat-status"), newChat: byId("chat-new")
  };
  function setStatus(message, error = false) {
    nodes.status.textContent = message;
    nodes.status.classList.toggle("danger-text", error);
  }
  function setBusy(value) {
    state.busy = value;
    nodes.send.disabled = value || !state.enabled || !nodes.input.value.trim();
    nodes.input.disabled = value || !state.enabled;
    nodes.newChat.disabled = value;
    for(const button of document.querySelectorAll("[data-chat-prompt]"))button.disabled=value||!state.enabled;
  }
  function resetMessages() {
    nodes.messages.replaceChildren();
    const welcome = document.createElement("div");
    welcome.className = "rabbit-chat-welcome";
    const title = document.createElement("h2");
    title.textContent = "O que vamos criar hoje?";
    const desc = document.createElement("p");
    desc.textContent = "Peça um roteiro de cortes, ajuste de legendas, enquadramento ou plano de edição.";
    const note = document.createElement("p");
    note.className = "mini-caption";
    note.textContent = "Posso ajudar a planejar a edição. Para processar o vídeo, abra o Estúdio.";
    welcome.append(title, desc, note);
    nodes.messages.append(welcome);
  }
  function appendMessage(role, content) {
    const item = document.createElement("article");
    item.className = "rabbit-chat-bubble " + (role === "user" ? "mine" : "reply");
    const label = document.createElement("strong");
    label.textContent = role === "user" ? "Você" : "Rabbit Assistant";
    const body = document.createElement("p");
    body.textContent = content;
    item.append(label, body);
    if (nodes.messages.querySelector(".rabbit-chat-welcome")) nodes.messages.replaceChildren();
    nodes.messages.append(item);
    nodes.messages.scrollTop = nodes.messages.scrollHeight;
  }
  async function fetchThreads() {
    const data = await Rabbit.request("/api/assistant/conversations");
    state.threads = data.conversations || [];
    nodes.threads.replaceChildren();
    if (!state.threads.length) {
      const p = document.createElement("p"); p.className = "mini-caption";
      p.textContent = "Suas conversas aparecerão aqui.";
      nodes.threads.append(p);
    }
    for (const conversation of state.threads) {
      const row = document.createElement("div"); row.className = "rabbit-chat-thread-row";
      const btn = document.createElement("button"); btn.type = "button";
      btn.textContent = conversation.title;
      btn.title = conversation.title;
      btn.className = "rabbit-chat-thread" + (conversation.id === state.active ? " selected" : "");
      btn.onclick = () => openConversation(conversation.id);
      const remove = document.createElement("button");
      remove.type = "button"; remove.className = "rabbit-chat-remove";
      remove.title = "Apagar conversa"; remove.setAttribute("aria-label", "Apagar " + conversation.title);
      remove.textContent = "×";
      remove.onclick = async () => {
        if (!confirm("Excluir esta conversa e suas mensagens?")) return;
        try {
          await Rabbit.request("/api/assistant/conversations/" + conversation.id, { method: "DELETE" });
          if (state.active === conversation.id) { state.active = null; resetMessages(); }
          await fetchThreads();
        } catch (err) { setStatus(err.message, true); }
      };
      row.append(btn, remove); nodes.threads.append(row);
    }
  }
  async function openConversation(id) {
    state.active = id;
    setBusy(true);
    try {
      const result = await Rabbit.request("/api/assistant/conversations/" + id + "/messages");
      nodes.messages.replaceChildren();
      if (!result.messages.length) resetMessages();
      else for (const item of result.messages) appendMessage(item.role, item.content);
      await fetchThreads();
    } catch (err) { setStatus(err.message, true); }
    finally { setBusy(false); }
  }
  async function newConversation() {
    state.active = null;
    resetMessages();
    nodes.input.value = "";
    setBusy(false);
    nodes.input.focus();
    await fetchThreads();
  }
  async function handleSubmit(event) {
    event.preventDefault();
    const text = nodes.input.value.trim();
    if (!text || state.busy || !state.enabled) return;
    setBusy(true);
    try {
      if (!state.active) {
        const c = await Rabbit.request("/api/assistant/conversations", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ title: text.slice(0, 100) })
        });
        state.active = c.id;
      }
      appendMessage("user", text);
      nodes.input.value = "";
      setStatus("Pensando na melhor edição...");
      const result = await Rabbit.request("/api/assistant/conversations/" + state.active + "/messages", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ content: text })
      });
      appendMessage("assistant", result.message.content);
      setStatus("Pronto para a próxima instrução.");
      await fetchThreads();
    } catch (err) {
      appendMessage("assistant", "Não foi possível concluir esta solicitação. " + err.message);
      setStatus(err.message, true);
    } finally { setBusy(false); }
  }
  async function init() {
    if (!sessionStorage.getItem("rabbit_session")) return;
    try {
      await Rabbit.initConfig();
      const status = await Rabbit.request("/api/assistant/status");
      state.enabled = !!status.enabled;
      setStatus(state.enabled ?
        "IA editorial disponível · Até 30 perguntas por hora." :
        "IA editorial em preparação — nenhuma cobrança de API será feita.");
      await fetchThreads();
    } catch (err) { setStatus("Histórico indisponível: " + err.message, true); }
    setBusy(false);
  }
  nodes.input.addEventListener("input", () => setBusy(state.busy));
  nodes.input.addEventListener("keydown", e => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); nodes.form.requestSubmit(); }
  });
  nodes.newChat.addEventListener("click", () => newConversation().catch(e => setStatus(e.message, true)));
  nodes.form.addEventListener("submit", handleSubmit);
  init();
})();
