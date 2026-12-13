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

## Aceite no Estúdio: conta comum, sem assinatura

Rodar em ambiente descartável, começando pelo site no celular. Usar uma
conta comum e pagamento confirmado por resposta simulada, sem cortesia, sem
assinatura e sem carteira legada. O crédito deve aparecer como avulso. Para a
mídia estrutural de teste, usar `build_fixture(path)` em
`tests/test_infinitepay_studio_fixture.py` (50,5 MB, MP4 com vídeo e áudio).
O arquivo tem barras animadas e tom, não conversa: para avaliar seleção de
cortes/legendas, troque o tom por fala sintética com texto conhecido ou use
transcrição determinística e marque a etapa substituída.

1. Abra o Estúdio pela conta comum e envie o arquivo pela rota multipart
   normal: 32.000.000 e 18.500.000 bytes. Confira a declaração e os dois
   objetos privados. Uma segunda conta deve continuar sem acesso a partes,
   plano de revisão e aos resultados pertencentes à primeira.
2. Faça um projeto com revisão antes de renderizar. Confira a primeira
   reserva de 1,37 min (fonte de 82s), aprove a revisão, e valide o MP4
   e o SRT. O saldo deve cair uma vez e apenas no lote do pedido. Não criar
   assinatura, débito na carteira legada nem publicação social.
3. Rode a mesma jornada com assinatura normal; ela deve continuar usando
   a regra anterior. Simule notificação de pagamento duplicada, erro de
   render e recuperação de reserva, verificando a conta, o lote e o job.
   Nunca restaurar para o saldo mensal nem liberar saldo expirado/estornado.
4. Teste enfileiramento sem reserva antes do vencimento (não debita depois)
   separado de uma revisão que já reservou e cruza o vencimento. Para a
   última, aplique apenas a política de conclusão/download acordada e
   publicada, sem confundir vencimento com estorno.

Ainda pendente ponta a ponta: sessão do cliente, API Projects, política de
inserção das partes, reserva do worker, aprovação/retomada e exportações
têm barreiras distintas. O teste local do arquivo valida reconstituição
byte a byte, áudio/vídeo decodificável no fim e recusa de parte truncada;
não valida Storage hospedado, cobrança, compra ou permissão avulsa.

O diagnóstico reproduzível `tests/infinitepay_studio_baseline.mjs` usa as
definições do repositório em PGlite com um lote avulso simulado. Hoje o lote
sozinho **não** passa na inserção multipart, na reserva ou na retomada; a
assinatura de controle passa e não altera o lote. Isso é linha de base,
não teste de aceite. Substituir esses resultados esperados por casos
positivos quando a integração de acesso for implementada.

## Conferência de um pagamento único (sem renovação)

- A opção `single_payment` limita o link a um pagamento bem-sucedido, não às
  parcelas do cartão. No [Checkout Integrado](https://www.infinitepay.io/checkout-documentacao),
  o cartão fica habilitado; o Pix é configurável. `assured_installments`
  trata de quem assume a taxa, não de quantas parcelas aparecem. Não prometer
  Pix exclusivo, 1x nem ausência de acréscimo sem evidência.
- Depois de verificar PJ e sem acionar “Testar API”, inspecionar as configurações
  de métodos e de taxas do lojista em modo leitura. No aceite autorizado,
  registrar separadamente: pacote/valor-base, método, parcelas, total que o
  comprador vê antes de concluir, taxa de cada parte, líquido e prazo para
  o vendedor. Se qualquer campo depender do cartão ou perfil, não inventar
  valor. Não dobrar a taxa no site nem registrar comprovantes com dados pessoais.
- Conferir o valor-base (`amount`) na confirmação e manter `paid_amount`
  separado quando incluir acréscimo. O caso simulado de R$ 100,00 versus
  R$ 105,25 serve para a integração; não é tarifa ou cotação do provedor.

## Capacidade de processamento e custo antes de abrir

O limite de vinte compradores não limita volume de processamento. Como
estresse de uso integral, todos Essencial somam 16.400 min/R$ 2.000 brutos;
dez de cada somam 24.500 min/R$ 2.500 brutos; todos Creator somam
32.600 min/R$ 3.000 brutos. Cada Creator acrescenta 810 min e R$ 50 brutos,
ou R$ 0,0617 por minuto incremental em uso integral, antes de taxas, tributos,
reembolso e suporte. É cenário matemático, não previsão ou proposta de preço.

No mesmo original de teste e na mesma configuração, comparar 1 e até 10 cortes,
incluindo review + retomada e uma repetição representativa. Guardar colunas:
minutos/bytes de entrada; cortes solicitados, elegíveis e exportados; tempo
em fila, transcrição, aprovação e renderização (separados); CPU-segundos,
GB-minutos e pico acima do ocioso; downloads da fonte, retomadas e retries;
bytes dos MP4/SRT retidos ou baixados; egress cacheado e não cacheado.
Incluir teste com mídia PT-BR de uso autorizado; transcrição simulada não
mede custo do ASR. Checar o cap de arquivo e a retenção sem apagar mídia.
Usar o plano e os consumos reais da infraestrutura; aplicar preços vigentes
([Railway](https://docs.railway.com/pricing/plans),
[Storage](https://supabase.com/docs/guides/storage/pricing) e
[egress](https://supabase.com/docs/guides/platform/manage-your-usage/egress))
só ao que estiver fora dos limites já incluídos. Não usar minutos de crédito
como minutos de worker nem transformar resultado local em SLA.

Sem esta medição, nenhum compromisso de velocidade, custo ou lotação. Testar
também o acesso ao episódio mais antigo após cinco projetos (ver rascunho #54).

### Linha de base local, não SLA

Mesmo MP4 sintético de 832 s e 55,40 MB, 24 fps; transcrição fornecida, layout
Tela inteira, legenda clássica. Seleção e renderização FFmpeg reais, em
revisão mais retomada do mesmo trabalho. Sem rede, Storage ou carteira reais.

| Cortes de 80 s | Tempo após aprovação | CPU acumulada | MP4s produzidos |
| --- | ---: | ---: | ---: |
| 1 | 15,1 s | 52,1 s | 18,55 MB |
| 10 | 148,2 s | 515,9 s | 190,14 MB |

Os dois casos leram a fonte duas vezes no fixture (110,80 MB) e chamaram
uma reserva e uma retomada sem segunda reserva. O caso de dez gerou
dez janelas distintas; este resultado mede renderização de uma entrada,
não cobertura editorial, ASR, pico de memória do serviço ou desempenho
em Railway. Repetir na infraestrutura do piloto e medir custos e limites
efetivos antes de escolher lotação.

## Vagas da promoção: compra confirmada não é reserva

- Sem 20 compras confirmadas, a campanha não deve dizer “Esgotado”. O caso
  `capacity_held` significa que as vagas restantes estão temporariamente
  ocupadas por pedidos ainda não liquidados; não autoriza emitir outro link.
- Uma reserva de 40 min expirada sem nenhuma tentativa de emissão pode ceder
  sua vaga. A tentativa antiga permanece como `expired_unissued`; novo
  pedido usa nova referência, inclusive para a mesma pessoa. A reserva e a
  tomada da emissão usam a mesma trava; um pedido antigo jamais pode emitir
  ou conceder crédito depois de ter cedido a vaga.
- Se a emissão foi tomada, o link pode existir mesmo sem resposta. Se está
  pendente, o comprador pode ter pago no prazo e a confirmação chegar tarde.
  Nenhum dos dois casos libera vaga só porque o relógio avançou. Antes da
  abertura ainda é necessário fechar o procedimento de reconciliação com o
  provedor (identidade, transação e fatura, quando disponíveis, e evidência
  de estado terminal); sem evidência, preserve a vaga e a trilha. Não tente
  corrigir a incerteza emitindo outro link ou estornando automaticamente.
- O teste local confirma vinte abandonos nunca emitidos, troca de tentativa
  para a mesma pessoa, dois solicitantes para a última vaga, confirmação
  atrasada sem duplicar crédito e esgotamento com vinte pagamentos. Repetir a
  corrida entre claim e expiração em duas sessões PostgreSQL na homologação;
  PGlite serializa operações de uma mesma conexão.

## Débito avulso separado (rascunho)

O SQL de `infinitepay_oneoff_studio_ledger.sql` guarda uma reserva por job
e usa apenas seu lote original, sem criar assinatura ou tocar na carteira
mensal. O teste isolado confirma repetição segura, bloqueio por saldo,
validade e suspensão, e devolução ao mesmo lote em caso de falha sem
renovar o prazo. Não está ligado ao Estúdio.

A primeira reserva avulsa fixa o lote e move o job a processing na mesma
transação, sob a trava já usada pela reserva da assinatura. Um trigger
recusa marcadores da assinatura se o job estiver vinculado a um lote
avulso, inclusive quando reclamado após a revisão. A carteira e o
lançamento mensal revertem juntos. O teste local instala a função mensal
do repositório e confirma as duas ordens com 320 minutos mensais e 820
avulsos, inclusive com rollback antes do commit, repetição após o commit
e bloqueio do caminho Pro. Nada foi aplicado a um banco compartilhado.

Antes de liberar: faça o dispatcher escolher a fonte uma vez por job sem
mudar a precedência para assinantes nem trocar a fonte após erro incerto.
O replay da reserva não é uma retomada de revisão. Ligue autenticação,
API, Storage, fila, revisão, worker,
finalização e recuperação em transações compatíveis. Não chame o débito
em uma execução de produção isolada: as rotas antigas ainda não conhecem
a reserva. Finalização e reparo precisam preservar os estados parciais,
créditos expirados/suspensos e evidência de reserva. Teste duas contas e
trabalhos concorrentes em homologação; PGlite é só o contrato local.

## Confirmação automática (rotas em rascunho; emissão continua fechada)

- Cada link integrado usa `webhook_url`, conforme a documentação oficial
  da InfinitePay. A confirmação independe da volta do comprador ao site.
  A notificação não é assinada: ela fornece referências, nunca aprovação,
  valor ou minutos. A API aceita só pedidos avulsos conhecidos, vinculados à
  loja PJ configurada, e consulta `/payment_check` via HTTPS sem redirecionar.
- A função de liquidação confere o valor original de R$100 ou R$150, não
  as taxas do cartão, e grava pedido e crédito de 820 ou 1.630 min na mesma
  transação. Respostas não confirmadas não são tratadas como sucesso;
  avisos repetidos e a reconciliação com a conta logada não creditam de novo.
  O webhook só responde HTTP 200 após o aviso mínimo estar gravado ou
  a repetição idêntica de um pagamento já confirmado. Um aviso gravado
  não é saldo confirmado: a fila recupera falhas sem exigir que o comprador volte.
- `RABBIT_INFINITEPAY_ONEOFF_CONFIRMATIONS` não tem valor permissivo por
  padrão; requer `RABBIT_INFINITEPAY_PJ_HANDLE` e
  `RABBIT_INFINITEPAY_PJ_KEY` do perfil PJ verificado. Não reutilizar a
  chave do perfil pessoal nem expor chave em navegador ou logs. Desativar
  a emissão não deve desativar a confirmação de pedidos já vinculados.
- O endpoint autenticado `/verify` serve para conferir pedido próprio se
  o aviso não chegar; não está conectado ao painel. Antes da produção:
  homologar com DB e provedor simulado juntos, definir como reconciliar
  estornos e pedidos incertos, medir atraso e repetição, validar os termos,
  configurar o perfil PJ, e ligar o lote à tela e ao Estúdio. Sem compra real.


### Reprocessamento sem nova cobrança

Aplicar, após o schema da campanha, `sql/infinitepay_oneoff_replay.sql`
na homologação. Se a flag de confirmações estiver ligada, o servidor retoma
a fila persistida ao iniciar; espera por novas tentativas com intervalos
crescentes e limites por pedido. Uma interrupção após a confirmação não
cria outro lote. A lista de exceções para o operador, restrita ao servidor,
mostra pedidos vinculados sem aviso após o prazo ou sem confirmação após
as tentativas; não cancela pedidos nem libera vagas.

Para uma exceção sem aviso e sem retorno, consultar **Suas vendas →
Checkout integrado** no perfil PJ. Conferir se a tela fornece a referência
do Rabbit, o identificador da transação e o slug exatos; ainda não verificado
na conta. Se algum faltar, encaminhar a conferência ao provedor pela
referência do pedido. Nunca conciliar só por valor ou pedir novo pagamento.
Medir separadamente aprovação, registro do crédito e primeiro uso no
Estúdio antes de prometer um prazo.

### Cópia do pedido

O schema de campanha agora retém o texto do termo e a regra de downloads
por versão, com proibição de edição e exclusão de versões existentes.
A mesma data registrada na confirmação calcula o vencimento inicial do
lote e da cópia. No teste local: V1 foi reservado, V2 ficou disponível a
outro comprador, e a confirmação atrasada preservou a cópia da V1. Os
prazos usados nos testes são fictícios.

A rota de download autenticada só abre se `RABBIT_INFINITEPAY_ONEOFF_SUMMARIES`
for ativada depois da migração. Não depende de emissão ativa, renovação ou
saldo para consultar o histórico. A integração com o painel e o aceite
pré-pagamento ainda não estão ligados. Use o [resumo interno
rascunhado](RABBIT_AVULSO_RESUMO_RASCUNHO.md) para revisar, sem semear ou
publicar condições não aprovadas. Não retirar a cópia de compradores
anteriores ao fechar novas vendas.

### Perfil pessoal temporário e transição posterior

A configuração em rascunho separa perfis PF e PJ. O seletor
`RABBIT_INFINITEPAY_ONEOFF_NEW_MERCHANT=PF|PJ` não abre vendas; apenas
seleciona a credencial que a integração de emissão poderá usar após os
demais testes. Cada par usa `RABBIT_INFINITEPAY_PF_HANDLE` e
`RABBIT_INFINITEPAY_PF_KEY` ou o par correspondente de PJ. Não reutilizar
a chave entre contas. A recuperação de um pedido usa o perfil gravado
no pedido, mesmo após trocar o seletor para PJ. Manter o processamento
de confirmações anteriores até reconciliar todos os pedidos já emitidos.

Antes de ativar PF: verificar titularidade e Checkout Integrado no
perfil pessoal, conferir a identidade do vendedor que será exibida,
aprovar validade e regra de download, e validar o saldo avulso utilizável
no Estúdio. Não ligar a chave de assinatura Asaas para vender avulso.
O caminho de emissão, o painel e o Estúdio não estão ligados por esta
alteração. Nenhuma chave ou cobrança real faz parte dos testes.

### Homologação do Estúdio para um comprador comum

A migração em rascunho `infinitepay_oneoff_studio_enable.sql` conecta
saldo, criação/autorização de projeto e Storage privado, reserva, retomada
e conclusão. Por padrão, o banco não autoriza upload avulso e API/worker
continuam no fluxo antigo. Para testar em homologação isolada, aplicar as
migrações na ordem campanha, ledger e integração, inserir a linha de
rollout habilitada apenas nesse banco e ligar
`RABBIT_INFINITEPAY_STUDIO_ENABLED=1` na API e no worker. Não ativar o
checkout por essa configuração. Os assinantes existentes mantêm
precedência e nenhuma publicação automática é concedida ao avulso.

O ensaio PGlite confirmou pagamento simulado, duas partes declaradas
(apenas o caminho autorizado), reserva de 1,37 min sem carteira ou
assinatura, retomada da revisão e registro da exportação uma vez. Falha
retorna ao lote original uma única vez. Em Chromium local, 390/1440 px,
com API simulada, o painel exibiu 820 minutos e permitiu entrar no Estúdio.
Esses ensaios não substituem uma passagem alojada com login comum,
Storage real, render e download efetivo. Não abrir a venda até esse teste,
a ligação da emissão, as condições aprovadas e a validação do perfil PF.
Saída depois da expiração e jobs parciais precisam de regra própria.
