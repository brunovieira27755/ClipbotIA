# Asaas: homologação e entrada em produção

**Estado:** homologação técnica concluída para o fluxo testado; cobrança comercial bloqueada. Não ativar vendas, gerar cobrança real ou reutilizar credenciais de teste para produção.

## O que foi verificado

- A homologação de 4 de dezembro de 2026 abriu os três checkouts mensais no Sandbox. No Essencial, o primeiro pagamento foi confirmado. A mensalidade seguinte foi simulada manualmente, confirmada e estornada; o encerramento da assinatura removeu a parcela ainda pendente. A notificação repetida não duplicou o recibo de checkout no Supabase. O saldo e a assinatura comercial da conta QA ficaram inalterados. Isso não demonstra que o cartão será cobrado automaticamente no próximo vencimento em produção.
- O Asaas é o fluxo de homologação, não o provedor ativo em produção. O código publica somente rotas Asaas `/api/asaas/sandbox/*`. O checkout exige conta QA permitida, chave Sandbox e token do webhook; confirmações escrevem apenas nas tabelas `asaas_qa_*` por funções de teste. Não existe caminho Asaas que libere minutos comerciais no código atual.
- AbacatePay e InfinitePay são caminhos distintos. O Sandbox do AbacatePay não ativa vendas públicas. Não basta olhar o rótulo público de provedor: a criação do checkout integrado InfinitePay e a conferência manual têm gates próprios. Não ligar `RABBIT_SALES_ENABLED` ou `RABBIT_MANUAL_BILLING_ENABLED` para fazer testes. Não publicar links alternativos junto com o provedor final.
- O único uso dos links de retorno é navegação. Página de sucesso, número informado pelo cliente e criação de checkout não provam pagamento.
- Os testes novos exercitam as rotas FastAPI em processo, com Supabase e provedores simulados e acessos externos não previstos bloqueados. Não testam credencial real, mudanças no Postgres, cartão real nem entrega de webhook em produção. Testes SQL de idempotência, condições de corrida e isolamento precisam rodar em banco descartável antes do lançamento.

## Política comercial proposta, pendente de validação

| Plano | Mensalidade | Minutos de vídeo original por ciclo |
| --- | ---: | ---: |
| Essencial | R$ 100,00 | 120 |
| Creator | R$ 150,00 | 230 |
| Studio | R$ 250,00 | 480 |

1. **Franquia:** cada ciclo efetivamente pago cria uma franquia própria; minutos não acumulam no ciclo seguinte por padrão. Validade, fuso e limite efetivo de upload devem aparecer antes da contratação. Cobrar minutos pelo tempo da fonte processada, não pela duração somada dos cortes. Reserva, consumo e devolução do trabalho devem usar a mesma identificação de execução.
2. **Renovação e mudança de plano:** manter acesso até o fim do ciclo já pago; nova franquia só com pagamento confirmado do novo ciclo. Agendar mudança para o ciclo seguinte e não aplicar prorrata ou dupla franquia até haver regra validada. Cobrança recusada ou atrasada não gera minutos; não remover antecipadamente uma franquia já paga.
3. **Cancelamento:** encerra renovação futura; não equivale a estorno nem gera minutos. Exibir data efetiva de término e deixar acessíveis os comprovantes e arquivos conforme a política de retenção.
4. **Estorno ou contestação:** rastrear por cobrança/ciclo. Estorno total confirmado ajusta só a franquia afetada; nunca desconta minutos de ciclo posterior ou deixa o saldo negativo. Se já houver consumo ou houver estorno parcial/contestação, registrar auditoria e encaminhar à revisão antes de qualquer ajuste irreversível. Não implementar débito financeiro ou portabilidade automática sem regra aprovada.

A política acima é uma proposta de produto e não é parecer jurídico. Textos, prazos e tratamento de situações excepcionais devem passar por revisão antes de publicar.

## Requisitos de liberação

- [ ] Confirmar situação da conta Asaas de produção, concluir documentos pelo painel e aprovar o provedor final. Chaves e webhook de produção ficam somente no servidor, separados dos de Sandbox; não solicitar segredos pelo chat.
- [ ] Usar catálogo do servidor: identificar usuário, checkout, assinatura, cobrança, valor, moeda e ciclo. Conferir o pagamento na API oficial de produção com URL fixa e credenciais correspondentes; rejeitar qualquer vínculo entre ambientes. A rara ausência de evento deve permitir reconciliação posterior autorizada.
- [ ] Registrar o evento e aplicar pagamento, assinatura e créditos em uma transação. Usar chave única `(ambiente, provedor, id_pagamento)` para recebimento e chave única para o efeito da cobrança no ciclo; identificador do webhook, sozinho, não é suficiente. Proteger acesso e créditos com RLS apropriada e funções privilegiadas restritas ao servidor. Pedidos, checkout, créditos e histórico não devem ser mutáveis pelo navegador. Não migrar retroativamente carteiras existentes sem reconciliar a origem dos saldos.
- [ ] Testar em banco descartável: duas entregas simultâneas; confirmação e liquidação com eventos distintos da mesma cobrança; estorno repetido; estorno antigo depois de renovação paga; cancelamento, inadimplência, troca de plano, consulta do provedor indisponível e eventos fora de ordem. Em cada cenário, verificar crédito, assinatura, histórico e ausência de escrita parcial.
- [ ] Validar identidade e valor pelo aplicativo de teste autorizado. Usar procedimento separado antes de qualquer cobrança real: escopo e autorização explícitos, conta de teste aprovada, valor acordado e confirmação do recebimento, reversão e comunicação. Não concluir homologação de produção com os registros de QA.
- [ ] Verificar HTTPS e retornos por `app.rabbitdesign.com.br`; manter autenticação e retenção de dados consistentes. Acompanhar falhas de webhook e reconciliação sem registrar segredo ou dados de cartão.
- [ ] Confirmar editor com arquivo representativo, autenticação e upload funcionando, assinar critérios de liberação e prever como voltar a desativar vendas sem abandonar o processamento de pagamentos válidos já recebidos.

Referências oficiais: [checkout com assinatura](https://docs.asaas.com/docs/checkout-with-subscription-recurring), [eventos de pagamentos](https://docs.asaas.com/docs/payment-events) e [procedimento para documentos da conta](https://central.ajuda.asaas.com/hc/pt-br/articles/53178786707867-Como-enviar-ou-acompanhar-a-an%C3%A1lise-dos-meus-documentos).
