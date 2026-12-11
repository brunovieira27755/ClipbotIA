# Avulsos do Rabbit pela InfinitePay (preparação)
Essencial: R$ 100/820 min. Creator: R$ 150/1.630 min. Uma compra por conta
verificada na promoção de 20 clientes no total. Pro e mensalidades fechados.

- Confirme no app a conta PJ com CNPJ certo e habilite Checkout Integrado nela.
  Não reutilize automaticamente a InfiniteTag histórica da conta PF.
- Use pagamentos únicos, com uma chave da conta PJ apenas no servidor.
  Grave a tag, pedido, payload exato e vencimento absoluto antes da primeira
  chamada. Estado incerto não permite criar novo link nem liberar vaga sem
  confirmação. Não reutilize o fluxo legado de três planos.
- A [documentação oficial](https://www.infinitepay.io/checkout-documentacao)
  explica que não há sandbox: “Testar API” cria link real. Não pagar teste
  com a conta do titular. Não emitir uma cobrança real enquanto o Studio ainda
  não entregar crédito com prova, idempotência e um caminho de estorno.
- Este commit testa somente payload fechado e conferência canônica mockada
  por pedido/tag/transação/valor, além de rejeição de links fora do provedor.
  A migração em rascunho reserva uma vaga, trava a emissão em uma tentativa e
  registra um lote separado com prova de pagamento sem duplicar a concessão.
  Falta aplicar e validar a migração, ligar o webhook, o débito no Studio e o
  tratamento de estornos; ainda não há rota pública neste commit.
