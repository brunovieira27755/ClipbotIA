(() => {
  "use strict";
  const context = document.modelContext || navigator.modelContext;
  if (typeof context?.registerTool !== "function") return;
  try {
    Promise.resolve(context.registerTool({
      name: "rabbit_public_info",
      description: "Consulta como o Rabbit Design funciona, preços avulsos, limite de upload e contato público. Não acessa contas nem inicia compras.",
      inputSchema: { type: "object", properties: {}, additionalProperties: false },
      annotations: { readOnlyHint: true },
      execute: async (_input, options) => {
        const response = await fetch("/agent-info.json", {
          credentials: "omit", signal: options?.signal,
        });
        if (!response.ok) throw new Error("Informações públicas indisponíveis.");
        return { content: [{ type: "text", text: JSON.stringify(await response.json()) }] };
      },
    })).catch(() => { /* An unsupported implementation must not break the landing. */ });
  } catch (_) { /* The landing remains usable without WebMCP. */ }
})();
