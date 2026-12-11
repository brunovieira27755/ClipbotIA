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
