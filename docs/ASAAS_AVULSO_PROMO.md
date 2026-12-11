# Rabbit: promoção avulsa Asaas, sem recorrência
- Essencial: R$ 100,00 · 820 min (equivalente a **6 podcasts de 2h + 100 min**; até **60 cortes** nos episódios completos).
- Creator: R$ 150,00 · 1.630 min (equivalente a **13 podcasts de 2h + 70 min**; até **130 cortes** nos episódios completos).
- 20 compradores no total, não 20 por pacote. Uma vaga por conta verificada. Pro não elegível.
- Não alterar as assinaturas existentes nem o catálogo recorrente. Validade dos créditos deve aparecer antes da compra. A equivalência usa a duração de
120 minutos do original e não garante que qualquer arquivo de 2h caiba no limite
de upload. O Studio pode gerar até 10 cortes por podcast quando o conteúdo
comporta trechos distintos. O limite não garante o total nem a duração de cada corte.

A reserva de vagas desta proposta é isolada e não emite cobranças ou habilita vendas.
Integrar pelo checkout Asaas `DETACHED` para cada conta autenticada, com referência e ID
do checkout no pedido interno. Não enviar links genéricos, nem vincular a conta pelo e-mail
que o pagador digitou. Nunca liberar crédito pelo redirecionamento de volta.
Exigir prova canônica da mesma conta Asaas, pedido, checkout, pagamento único e valor.
Crédito, recibo idempotente e acesso temporário ao Studio devem ser registrados na
mesma transação; não somar minutos promocionais a saldos futuros se o lote expirou.
Receber cancelamento, estorno e contestação sem duplicar nem remover créditos de outros
pedidos. Vaga com resultado incerto não pode ser reutilizada; prover um caminho para
cancelamento/expiração confirmados pelo provedor. Testar o 21º cliente, pagamentos repetidos
e notificações tardias, reembolsos e expiração antes de gerar qualquer link real.

A segunda migração vincula o checkout a um pedido, registra o comprovante e
o lote avulso na mesma transação, e suspende apenas esse lote se o provedor
confirmar estorno ou contestação. Reconciliador puro exige consulta autenticada
do pagamento e referência/checkout/valor exatos. A fixture testa duas contas.
Ainda não ligar ao webhook real nem expor o checkout: falta integrar a leitura e
o débito desse lote ao Studio (inclusive falha/reembolso de render), conferir o
contrato real DETACHED e confirmar validade/identificação do vendedor.
