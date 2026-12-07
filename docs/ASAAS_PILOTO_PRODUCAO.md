# Asaas produção: piloto privado, vendas públicas fechadas

Este rascunho **não configura a conta no Asaas por si só**. Não há link de compra pública, mudança da integração de teste nem reuso de credenciais do Sandbox. Implementação/SQL precisam de revisão e publicação coordenada antes de acessar uma cobrança real.

## Antes de qualquer cobrança

1. Confirmar situação cadastral, documentação e dados comerciais aprovados no painel real. Validação de e-mail, envio de identidade ou aprovação em Sandbox não comprovam o estado geral. O código verifica o estado na API oficial antes de abrir o checkout.
2. Criar chave dedicada de produção com permissões mínimas compatíveis e token diferente para o webhook. Inserir apenas no gerenciador de segredos do serviço API, sem colocar chave no código, nos logs ou no chat. Produção usa `ASAAS_PRODUCTION_API_KEY` ($aact_prod_) e `ASAAS_PRODUCTION_WEBHOOK_TOKEN`. Não remover configurações de Sandbox ou de clientes antigos.
3. Aplicar `sql/asaas_live_pilot.sql` após revisão, verificar RLS e assinaturas dos RPCs, e publicar a API com ambos os gates desligados. Conferir `/api/config` e estado do acesso. O endpoint de produção é `/api/asaas/production/webhook`; configurar URL HTTPS e autenticação no Asaas real só depois de aprovado o passo de produção. Eventos de pagamento para o receptor: `PAYMENT_CONFIRMED`, `PAYMENT_RECEIVED`, `PAYMENT_OVERDUE`, `PAYMENT_DELETED`, estorno total/parcial e contestação. Habilitar apenas o recebimento com `RABBIT_ASAAS_LIVE_RECONCILE=1` quando token e endpoint estiverem corretos.
4. Se Bruno aprovar um piloto específico, escolher **uma** conta comum sem assinatura ativa, **um** produto com preço exato e uma janela de até 24 h. Guardar `RABBIT_ASAAS_LIVE_PILOT_USER_ID`, `RABBIT_ASAAS_LIVE_PILOT_PLAN` e `RABBIT_ASAAS_LIVE_PILOT_UNTIL` (ISO 8601 com fuso) e só então ligar `RABBIT_ASAAS_LIVE_PILOT=1`. Manter `RABBIT_SALES_ENABLED=0`; o piloto é recusado se vendas estiverem abertas. Especificar em separado quem fará o pagamento, o valor e o tratamento escolhido para estorno. Não gerar link em produção para testar roteamento quando não se pretende efetuar esse piloto.

| Plano | Mensalidade | Franquia no período efetivamente pago |
| --- | ---: | --- |
| Essencial | R$ 100 | 320 min |
| Creator | R$ 150 | 430 min |
| Pro | R$ 250 | ilimitada, sem crédito fictício no saldo |

O piloto permite cartão e assinatura mensal, com checkout hospedado autenticamente pelo Asaas. O app não recebe número de cartão, documento, nem senha no checkout. Retorno ao painel não libera nada. O caminho privado `POST /api/asaas/production/piloto/checkout` exige a sessão do comprador designado e o plano aprovado. Um pedido inicial por comprador é deliberado. Nova tentativa reaproveita apenas um link conhecido e ainda válido, e pedido de resultado indeterminado exige conciliação antes de outro envio.

## O que os testes representam e o que falta

Usamos PGlite e FastAPI offline com contas, eventos e cobranças inventadas: seleção de conta/ambiente, confirmação de valor e identidade pela consulta canônica, primeiro período, próximo período, idempotência, compra Pro sem aumento da carteira, permissões, revisão de reembolso. Nenhuma prova de saldo, publicação, entrega de webhook, pagamento ou aprovação em produção. O webhook autenticado consulta cobrança e assinatura diretamente na API oficial; a atualização de recibo, ciclo, assinatura e crédito usa uma transação.

- Valide em produção aceite da conta e do checkout, data inicial/ciclo, eventos efetivos, renovação automática, recusas, cancelamento e estorno, com autorização para o piloto. Observe a criação da assinatura e vínculo da primeira cobrança à sessão, mais o intervalo efetivo da renovação. A API pode entregar eventos fora de ordem. Nunca trate um retorno vazio ou HTTP 404 inespecífico como confirmação para recriar um pedido.
- O rascunho ainda não tem botão público, nem cancelamento no perfil. Registrar e exercer cancelamento no Asaas, confirmar que cessa a renovação sem apagar um período pago e definir os textos/regras do cliente antes de abrir.
- Estorno total ajusta somente o acesso correspondente quando não existe período pago mais novo. Uma contestação/estorno parcial entra em revisão e não concede nova franquia. **Nenhum dinheiro é estornado pelo webhook. A carteira compartilhada não sofre débito automático**: pode conter saldo reservado, já usado ou de outra origem. É necessária regra comercial validada, revisão operacional e verificação do estorno antes do lançamento. Nenhuma política nova de acúmulo foi publicada.
- Em rollback, feche o piloto sem parar as notificações válidas de cobranças que já existirem. Não apagar pedidos, não ligar vendas para testar e não reaproveitar o link depois de expirado.

[Asaas: conta](https://docs.asaas.com/reference/consultar-situacao-cadastral-da-conta) · [Assinatura no checkout](https://docs.asaas.com/docs/checkout-com-assinatura-recorrente) · [Chaves da API](https://docs.asaas.com/docs/chaves-de-api) · [Webhooks](https://docs.asaas.com/docs/receba-eventos-do-asaas-no-seu-endpoint-de-webhook)

### Pagamento sem vínculo ou com revisão

O piloto pode verificar o primeiro pagamento sem checkout no retorno individual
com a [listagem oficial filtrada](https://docs.asaas.com/reference/listar-cobrancas).
É exigido um único pedido pendente candidato e correspondência de ID, assinatura,
cliente, cartão e valor; nunca atribua por valor/e-mail, callback ou retorno do navegador.
Sem vínculo verificável ou com concessão bloqueada, o webhook só confirma depois de
gravar a fila privada `asaas_live_review_queue` (sem payload ou dados de cartão).
Falhas no registro retornam erro para repetição pelo provedor.

Antes do piloto, designar um operador para acompanhar a fila e as retenções
`asaas_live_holds`. Em caso de pendência, verificar a cobrança e sessão no painel
Asaas e reprocessar o evento original pelo Asaas, sem reconstruir dados ou conceder
créditos à mão. A fila indica resolução quando a cobrança é conciliada ou retida
com registro específico; a retenção permanece auditável. Se a associação não
puder ser comprovada, manter sem acesso e tratar com o pagador/Asaas por canal
aprovado. Não liberar disputa parcial/ativa por evento genérico: exigir resolução
comprovada no Asaas e decisão operacional explícita antes de qualquer ajuste.
Um reembolso integral de cobrança antiga não invalida período posterior pago nem
impede a próxima renovação legítima, salvo outra retenção aberta.
