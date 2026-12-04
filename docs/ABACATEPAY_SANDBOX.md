# Rabbit Design · AbacatePay v2

Ambiente padrão desligado. Não habilitar vendas até validar conta de produção, webhooks e reconciliação real em teste controlado. Não alterar assinaturas legadas da InfinitePay.

| Plano | Valor mensal | Franquia | Produto de sandbox |
|---|---:|---:|---|
| Essencial | R$ 100 | 120 min | prod_nEyrpLJx5uT0u4y5eucUsS2z |
| Creator | R$ 150 | 230 min | prod_GCtGRggedq4GN3Wc4N3wEwdW |
| Studio | R$ 250 | 480 min | prod_yNZs1jaP4Udz3t3ebfWZdsnM |

Fluxo: usuário autenticado → pedido com externalId único no Supabase → checkout hospedado por pedido → webhook autenticado → consulta de assinatura e checkout na API da AbacatePay → registro atômico. O link avulso criado no painel serve para ver a experiência no sandbox: ele não tem pedido no Rabbit e não pode liberar minutos.

## Implantação segura do sandbox
1. Aplicar `sql/abacatepay_v2.sql` após verificar as tabelas existentes. A migração é aditiva.
2. No serviço da API, manter `RABBIT_SALES_ENABLED=0`; configurar `RABBIT_ABACATEPAY_MODE=sandbox`, `RABBIT_ABACATEPAY_TEST_USER_IDS` (somente UUIDs de contas QA), `ABACATEPAY_API_KEY` (sandbox), `ABACATEPAY_WEBHOOK_SECRET` (aleatório, pelo menos 32 caracteres), e `ABACATEPAY_PRODUCT_ESSENCIAL`, `ABACATEPAY_PRODUCT_CREATOR` e `ABACATEPAY_PRODUCT_STUDIO`.
3. Configurar, **em sandbox**, webhook HTTPS `/api/abacatepay/webhook` com o mesmo secret e eventos `subscription.completed`, `subscription.renewed`, `subscription.payment_failed` e `subscription.cancelled`. O provedor inclui o secret na query: logs de acesso do Uvicorn ficam desabilitados; não registre URLs completas em proxies ou monitoramento.
4. Entrar com conta QA autorizada e abrir `/?abacate_test=1`. Escolher o plano, simular pagamento com a AbacatePay e verificar que a confirmação aparece uma vez em `abacate_receipts` e não muda `subscriptions` ou `credit_wallets`. Confirmar rejeição da conta comum, preço incorreto, evento sem assinatura e tentativa de misturar ambientes.
5. Repetir o mesmo evento, outro evento com o mesmo ID de pagamento e outro evento para o mesmo ciclo. Nenhum pode aumentar minutos, e não há liberação no retorno do checkout.

## Antes de vender
- Validar habilitação de assinaturas na loja e criar produtos e chaves separados de produção. O sandbox usa cartão; usar Pix Automático só depois de a loja confirmar que está disponível.
- Verificar payloads reais e disponibilidade de currentPeriodStart/currentPeriodEnd. Se o provedor não confirmar o ciclo, o backend recusa o crédito em vez de estimar a validade. Validar Pix/cartão, renovação, cancelamento imediato/fim do ciclo e ordem invertida de entrega.
- Definir práticas de reembolso e contestação e testar antes de habilitar vendas. O fluxo atual não automatiza devolução de dinheiro nem revogação por chargeback.
- Fazer reconciliação periódica de pedidos com falhas e definir operação de suporte. Não recriar um pedido automaticamente após timeout sem consultar seu externalId para evitar dois checkouts ativos.
- Atualizar textos comerciais, política de saldo e área de autoatendimento antes do lançamento. Em produção, só habilitar vendas depois do aceite do usuário.
- Segredos somente no painel privado e nunca nos arquivos ou GitHub.

Referências oficiais: [API de assinaturas](https://docs.abacatepay.com/pages/subscriptions/create), [eventos](https://docs.abacatepay.com/pages/webhooks/events/subscriptions) e [segurança de webhooks](https://docs.abacatepay.com/pages/notificacoes/seguranca).
