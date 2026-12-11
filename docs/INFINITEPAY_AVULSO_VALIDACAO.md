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

## Antes de liberar ao público

- O pré-teste de tamanho roda só no dispositivo. Busca o limite público atual
  e lê apenas File.size; não promete codec válido nem processamento. Os
  podcasts de duas horas são equivalência de saldo, não garantia de upload.
- A duração do saldo ainda não está aprovada. A tabela de versões nasce vazia:
  não é possível reservar nenhum pedido antes de definir e publicar os termos.
  A compra deve enviar a versão exibida. A liquidação só usa os dias gravados
  no pedido, a contar da primeira liberação do saldo, sem reiniciar por reenvio
  da confirmação. O vencimento do link de pagamento é separado.
- Antes de semear a versão, confirmar o prazo, o início da contagem e como baixar
  cortes já prontos após o vencimento. Exibir os termos no checkout, no recibo e
  no Estúdio e testar que o débito obedece ao vencimento. Não confundir o prazo
  de exemplo dos testes com condição comercial.
