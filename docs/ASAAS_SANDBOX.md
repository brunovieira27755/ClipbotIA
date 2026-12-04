# Rabbit Design — Sandbox Asaas
Não use para cobrar clientes. O módulo é exclusivamente de QA e não libera minutos nem assinaturas na conta Rabbit.
1. Aplicar `sql/asaas_sandbox.sql` (aditivo, tabelas privadas).
2. Manter `RABBIT_SALES_ENABLED=0`. Adicionar chave de Sandbox `ASAAS_SANDBOX_API_KEY`, segredo distinto de pelo menos 32 caracteres `ASAAS_SANDBOX_WEBHOOK_TOKEN`, `RABBIT_ASAAS_TEST_USER_IDS` (UUIDs de QA) e `RABBIT_ASAAS_SANDBOX=1`.
3. No Asaas Sandbox cadastrar `/api/asaas/sandbox/webhook` com o token anterior e os eventos `CHECKOUT_PAID`, `CHECKOUT_CANCELED` e `CHECKOUT_EXPIRED`.
4. Entrar com conta QA e abrir `/?asaas_test=1#planos`. Abrir um checkout, conferir link, preço e ambiente, pagar com os dados fictícios documentados pelo Asaas. Verificar pedido e recibo nas tabelas de QA, repetir entrega, confirmar que nenhuma assinatura e nenhum saldo mudou.
5. Aplicar sql/asaas_sandbox_cycles.sql e habilitar eventos de cobrança no webhook Sandbox. A primeira cobrança cria o vínculo pelo checkout confirmado pela API; cobranças futuras só podem reutilizar o vínculo da assinatura. Cada pagamento tem um registro privado com valor, vencimento e estado da API. Não envia e-mail, não concede minutos e não altera assinaturas do Rabbit. Para vendas reais, a política de créditos, cancelamentos e estornos ainda precisa ser integrada e homologada separadamente.
6. Se a criação falhar, não reutilize checkout desconhecido nem copie o link para clientes. As sessões de teste expiram em 30 minutos.
Referências: https://docs.asaas.com/docs/sandbox — https://docs.asaas.com/docs/checkout-com-assinatura-recorrente — https://docs.asaas.com/docs/eventos-para-checkout
