# Homologação · da landing ao checkout InfinitePay

**Estado:** desenvolvimento. Não publicado, não cria cobrança real e não ativa anúncios. O site oficial foi consultado só em leitura. Checkout avulso InfinitePay, Starter 30/60, Essencial 100/410, Creator 150/815; teste uma vez no primeiro login elegível; 200 MB por MP4 até confirmação do piloto separado.

| Etapas | Implementação e evidência | O que não está afirmado |
|---|---|---|
| 01–02 · Auditar e manter catálogo | Rotas públicas, regras de catálogo do servidor e termos por pedido. Preço e minutos inteiros consistentes; estados de erro não iniciam pedidos. | Conta do provedor e pagamento real não usados. |
| 03–04 · Oferta e login | Cadastro de teste direto; Google e e-mail no fluxo existente; package snapshot visível; aviso local de fonte maior que saldo; 3 pacotes com totais e comparação calculada. | Primeiro login e e-mail cobertos em simulação, não em contas reais. |
| 05–06 · Checkout e meios | Link único e vencimento mantidos; desativado pedido de endereço de entrega no payload digital; não altera taxas nem regras de parcelamento; opções na InfinitePay. Erro incerto mantém tentativa nessa página. | Pix/cartão específicos, parcelamento e repasse líquido da conta exigem conferência autorizada. |
| 07 · Confirmação | Rotas atuais verificam prova independente pelo valor original; SQL existente impede crédito duplicado. A prova do provedor e a sessão de comprador foram simuladas. | Nenhum pagamento confirmado em produção neste teste, nenhum estorno automático novo. |
| 08–09 · Cupom e histórico | Reuso do link do pedido próprio, pendente e válido. Aviso recebido, vencimento ou confirmação não expõem link; conciliação existente preservada. Cupom no pós-pagamento só em Essencial/Creator elegíveis. | Não cria nova cobrança por abandono, não envia mensagem ao cliente, não reconcilia estorno com base em retorno. |
| 10 · Ajuda | Orientação de compra única e pedidos primeiro; assinatura antiga separada; identificação do vendedor, termos, contato e reembolso preservados. | Não altera políticas ou contratos vigentes. |
| 11 · Medição | Eventos agregados existentes e guia de relatório; 12 códigos UTM apenas para organizar campanhas. | Sem pixel, identificação pessoal, compra deduzida do retorno, estorno estimado ou atribuição ao criativo. |
| 12 · Validação | Casos de API, SQL e navegador; prévia local separada; zero contatos externos durante teste. | Simulação não comprova liquidação comercial nem capacidades da credenciadora. |
| 13–14 · Entrada e demonstração | Âncoras de teste, comparação e planos; mostra a mesma voz sintética antes/depois, controles de som e transcrição. O motor local editou; texto cronometrado foi fornecido. | Não é depoimento, teste de reconhecimento de voz nem resultado de cliente. |

## Relatório interno mínimo

Use as mesmas janelas e coortes, em horário de Brasília. Separe eventos ocorridos no período dos pedidos criados no período; avise se ainda há tempo para confirmar pendentes. Não use os cliques como compradores únicos.

| Medida | Fonte | Denominador ou regra |
|---|---|---|
| Visitas/visualizações de planos | Eventos agregados de landing e planos | Ocorrências, não pessoas. |
| Seleções por pacote / login / falhas | Eventos agregados de compra, login e erro | Comparar com o mesmo período. |
| Links emitidos | Evento servidor depois de vincular URL | Um evento por emissão bem-sucedida. |
| Pedidos pagos / bruto dos pacotes | Pedidos verdadeiramente confirmados | Soma de amount_cents original; não usar taxas acrescidas pelo cartão como receita. |
| Pagamento tardio | Pedidos da mesma coorte que liquidaram fora da janela | Atualizar a coorte no próximo relatório. |
| Estornos, líquido e CAC | Conciliação autorizada do provedor, custos e gasto atribuível | Informe “sem dados” onde faltar fonte confiável. Não iguale zero a ausência de acesso. |
| UTM por criativo | Nomenclatura fixa a01a–a06b | Nesta versão não liga cliques a pedidos. |

O teto para CAC de cada pacote depende de preço menos taxas, tributos, comissão, custo de edição e reserva de reembolso. Use valores contábeis ou do painel, não um cenário apresentado como fato. Não assuma o custo de parcelar sem verificar condições reais.

## Publicação e reversão

1. Confirme o escopo e a publicação antes de mexer no branch principal ou na Railway. Compare o commit-base da entrega com a produção e não sobrescreva trabalhos mais recentes. Rode a CI; confira catálogo, CTA, pedido próprio, mídia local e compra simulada.
2. A prévia não valida chaves, métodos ou liquidação da conta. Para liberar a campanha, confirme a autorização do material e a configuração de pagamento; qualquer pagamento real precisa de decisão separada.
3. Para reversão, reverta apenas os commits desta entrega. A retomada é somente leitura, não há migração nova, e os pedidos, créditos, callbacks e configuração do Checkout permanecem.
