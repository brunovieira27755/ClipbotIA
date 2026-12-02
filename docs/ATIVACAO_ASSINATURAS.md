# Rabbit Design — como liberar acesso após pagamento REAL

**Estado atual:** três checkouts fixos e login Supabase Auth. Pagamento **não é confirmado automaticamente** nesses links. Nunca ative assinatura a partir de uma simples referência digitada pelo comprador.

## Conferência manual temporária

1. Abra o histórico de vendas da InfinitePay e confirme **valor, status pago, cliente e ID único da transação**. Verifique estornos/cancelamentos.
2. Abra Supabase > Authentication > Users e identifique a conta correta pelo e-mail **confirmado** do comprador.
3. No SQL Editor do Supabase, execute a operação abaixo **somente após verificar o pagamento**. Substitua os placeholders:
   - \`USUARIO_UUID_AQUI\` pelo UUID real do usuário.
   - \`TRANSACAO_UNICA_AQUI\` pelo identificador único verificado na InfinitePay.
   - \`essencial\` por \`creator\` ou \`studio\` se for o caso.

\`\`\`sql
with inserted as (
  insert into public.subscriptions
    (user_id,provider,provider_subscription_id,plan_code,status,period_end)
  values
    ('USUARIO_UUID_AQUI'::uuid,'infinitepay','TRANSACAO_UNICA_AQUI',
     'essencial','active',now()+interval '30 days')
  on conflict(provider_subscription_id) do nothing
  returning user_id,plan_code
), wallet as (
  insert into public.credit_wallets (user_id,available_minutes)
  select inserted.user_id, plan_catalog.included_minutes
  from inserted join public.plan_catalog on plan_catalog.code=inserted.plan_code
  on conflict(user_id) do update set
    available_minutes=public.credit_wallets.available_minutes + excluded.available_minutes,
    updated_at=now()
  returning user_id
)
insert into public.credit_ledger(user_id,delta_minutes,reason)
select inserted.user_id,plan_catalog.included_minutes,
       'Pagamento InfinitePay confirmado: TRANSACAO_UNICA_AQUI'
from inserted join public.plan_catalog on plan_catalog.code=inserted.plan_code
join wallet on wallet.user_id=inserted.user_id;
\`\`\`

Esta operação evita **créditos duplicados ao repetir o mesmo ID** de transação devido ao índice único em \`subscriptions.provider_subscription_id\`. Ela só representa um período de 30 dias; isso **não cria uma cobrança recorrente** na InfinitePay.

4. Atualize o painel Rabbit Design usando o botão **Atualizar status**.

## Automação real a implementar

1. O cliente já autenticado solicita o plano pela API Rabbit Design.
2. O backend cria \`checkout_orders\` com \`user_id\`, \`plan_code\`, \`order_nsu\` único e valor em centavos.
3. O backend cria **novo checkout por cliente** em \`POST https://api.checkout.infinitepay.io/links\`, incluindo \`order_nsu\`, \`webhook_url\` e \`redirect_url\`.
4. O webhook **não tem assinatura**: confirme cada transação em \`POST https://api.checkout.infinitepay.io/payment_check\` usando order_nsu, transaction_nsu e slug e confira \`paid:true\` e o valor esperado.
5. Aplique assinatura, crédito e evento de cobrança numa transação idempotente. Processar reenvios, reembolsos e vencimentos.
6. A API Checkout Integrado cria compras **avulsas**, não renova mensalmente por si só. Avalie Planos e Recorrências da InfinitePay ou outro serviço com eventos de renovação verificáveis.

As chaves do comerciante e de serviço Supabase devem existir somente nas variáveis privadas da Railway, jamais neste repositório ou no navegador.

Documentação oficial: https://www.infinitepay.io/checkout-documentacao
