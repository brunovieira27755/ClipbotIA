# Assinaturas recorrentes — InfinitePay (03/12/2026)

Os três links de **Planos e Recorrências**, informados pelo proprietário, foram vinculados aos botões da home:

| Plano | Valor mensal | Minutos mensais | URL |
|---|---:|---:|---|
| Essencial | R$ 100 | 120 | https://invoice.infinitepay.io/plans/bruno-vieira-wma/ImWzD0Zmd7 |
| Creator | R$ 150 | 230 | https://invoice.infinitepay.io/plans/bruno-vieira-wma/aLO26pbmzy |
| Studio | R$ 250 | 480 | https://invoice.infinitepay.io/plans/bruno-vieira-wma/61imJVYbL2 |

**Atenção:** o terceiro link foi interpretado com o hífen final de "- 250" como separador de texto, não como parte da URL. Confirme o link diretamente na InfinitePay antes do lançamento.

## O que funciona / o que NÃO funciona

- A InfinitePay **Planos e Recorrências** gerencia cobranças do plano; pode renovar automaticamente cobranças de cartão.
- Esses links de inscrição **não geram** `order_nsu` específico do cliente no aplicativo Rabbit Design.
- O endpoint `/api/checkout/create` foi desenvolvido para a API **Checkout Integrado**, que gera pagamentos avulsos, não para esses links recorrentes. Não usá-lo para recorrência.
- O endpoint `/api/checkout/webhook` não recebe comprovadamente eventos de Planos e Recorrências. Portanto, **não libera** automaticamente assinatura nem créditos a partir desses links.
- O código do site só abre links de recorrência quando `RABBIT_SALES_ENABLED=1`. **Mantenha em 0** até que exista reconciliação confiável, e o motor de edição esteja operacional.
- `/api/payment-claims` aceita solicitação de revisão, mas essa informação é **não confiável** e nunca ativa créditos por si só.

## Próximo caminho (recomendado: conciliação inicial manual)

1. Cliente entra na Rabbit Design com e-mail autenticado e adere ao plano recorrente da InfinitePay.
2. No painel InfinitePay > Planos e Recorrências, administrador verifica a primeira mensalidade **paga**, valor, cliente e identificador de cobrança.
3. No Supabase Auth > Users, identifica o UUID do usuário correspondente. Confirma e-mail/nome sem confiar apenas em texto enviado pelo comprador.
4. Usa o procedimento administrativo seguro para ativar 30 dias de acesso e adicionar minutos. Aplique identificação **única por cobrança/mês** para evitar contabilizar duas vezes.
5. Na renovação mensal, confirme a nova cobrança antes de acrescentar minutos; na inadimplência ou cancelamento, expire o acesso ao final do período pago, conforme política comercial.
6. Implemente, se a InfinitePay disponibilizar a esta conta, integração oficial de eventos de Planos e Recorrências com identificação forte do usuário. Se não houver API/eventos apropriados, permaneça com conciliação manual ou migre para provedor com webhooks confiáveis para assinaturas.

## Verificações antes de ativar vendas

- Confirmar no painel da InfinitePay que todos os planos têm valores R$100/R$150/R$250, frequência **mensal** e URLs corretas.
- Testar um pagamento real controlado e a conciliação no Supabase.
- Confirmar se cada cobrança é renovada automaticamente pelo meio de pagamento selecionado.
- Testar usuários ativos, inadimplentes e cancelados.
- Confirmar que o worker de edição está funcional e com capacidade. Não cobrar clientes pela edição se o motor ainda não estiver pronto.

Referência: https://ajuda.infinitepay.io/pt-BR/articles/9232324-como-automatizar-cobrancas-com-o-planos-e-recorrencias
Referência: https://www.infinitepay.io/checkout-documentacao
