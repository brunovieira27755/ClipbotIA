# Starter avulso: R$ 30,00 por 60 minutos de vídeo original

Preparado para homologação. Não cria checkout real nem altera preços, condições
ou minutos de pedidos anteriores. Use o fluxo integrado, nunca um link avulso
desvinculado da conta: o pedido pertence à conta que autenticou e seus minutos
só são creditados após confirmação do provedor no servidor.

- Antes de habilitar, aplique `sql/rabbit_starter_checkout.sql` em um banco de
  homologação que já tenha as migrações de compras independentes e de cupom
  pós-pagamento (`rabbit_independent_topup_checkout.sql` e
  `rabbit_fast_postpay_coupon.sql`). Não mude registros existentes.
- A chave `RABBIT_INFINITEPAY_STARTER_ENABLED=1` só publica o SKU no catálogo
  quando a migração está reconhecida e o perfil de cobrança é PJ, com condições
  `rabbit-avulso-pj-v1`; os controles existentes de venda avulsa seguem válidos.
  Sem isso, as outras ofertas permanecem e nenhuma cobrança Starter é iniciada.
- Use o provedor simulado nos testes. Não coloque credenciais de produção no
  ambiente de homologação. O Starter não aceita cupons, inclusive CABRAL30,
  e não cria cadastro de cupom pós-pagamento.
- Para interromper novas compras, desligue apenas
  `RABBIT_INFINITEPAY_STARTER_ENABLED`. Conserve as condições, histórico, rotas
  de confirmação e o esquema que aceita Starter; links já emitidos ainda
  precisam ser conciliados. Não faça rollback do banco ou do suporte à
  confirmação após emitir um link real.
- Testes locais: `python -m unittest tests.test_infinitepay_starter tests.test_conversion`;
  execute também `tests/rabbit_repeat_topups.mjs` com PGlite
  (`RABBIT_PGLITE_MODULE`), sem acesso a banco externo.
