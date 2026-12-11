# Stripe: teste isolado do checkout do Rabbit

Não altera o checkout do site, o cadastro Asaas, assinaturas ou saldo. O script não é uma integração de produção e não libera o Studio. Roda com Python padrão, sem dependências externas.

1. No Stripe Dashboard, confirme que está no ambiente de teste. Use chave de **teste** com as permissões mínimas de Checkout necessárias. Injete-a como `RABBIT_STRIPE_TEST_KEY` via gerenciador de segredos; não mande a chave por chat, nem a coloque no Git. O script recusa chaves live e nunca usa dados de cartão.
2. Execute `python scripts/stripe_sandbox_checkout.py create essencial rodada-001` (ou `creator`/`pro`). O link retornado é exclusivamente para o Checkout de teste. Reuse a referência após uma interrupção para não gerar outra sessão de teste por engano.
3. Conclua somente com um método da [lista oficial de teste](https://docs.stripe.com/testing). Rode `python scripts/stripe_sandbox_checkout.py inspect essencial cs_test_...` para conferir BRL, valor mensal e status pago simulado. Não faça isso num link público de produção.
4. Antes de uma eventual troca, confirmar PJ no Dashboard e a disponibilidade de cobranças e repasses; validar associação de cada pagamento ao usuário certo, primeiro ciclo e renovação por evento verificado, deduplicação, falhas, estorno/cancelamento e acesso ao Studio. Aprovação da conta e teste isolado não comprovam integração do Rabbit com a Stripe.

Referência: [Stripe Checkout Sessions](https://docs.stripe.com/api/checkout/sessions), [chaves](https://docs.stripe.com/keys), [ativação da conta](https://docs.stripe.com/get-started/account/activate).
