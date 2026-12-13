# Validação piloto do Essencial avulso

Decisão comercial: R$100 por 820 minutos, compra única; Creator R$150 por
1.630 minutos. O saldo dos dois pacotes não vence. A validade separada de 40
minutos limita somente o link de pagamento, que aceita um pagamento. Pro e
cobranças recorrentes não fazem parte desta abertura.

1. Validar fora da produção: banco e Storage limpos, conta comum sem
   assinatura/cortesia, API e worker da mesma revisão. Passar pelo painel,
   resumo, aceite, pagamento **simulado**, saldo, upload MP4, revisão,
   exportação real e download privado. Conferir um crédito e um débito, e
   falha com devolução ao saldo original. Não usar chaves reais nesse teste.
2. Antes de cadastrar a versão definitiva das condições, conferir a
   identificação do vendedor no perfil que recebe, limite de upload,
   atendimento, reembolso e retenção de arquivos. Saldo sem vencimento não
   significa armazenamento permanente. Não cadastrar versões fictícias.
3. Ligar o piloto somente após a validação. Para o backend: o valor
   `RABBIT_INFINITEPAY_ONEOFF_SALES=pilot` expõe somente Essencial e somente à
   conta normal listada em `RABBIT_INFINITEPAY_PILOT_USERS` por UUID de Auth
   verificado. Também requer os switches de Studio (API e worker), resumos e
   confirmações, a versão de condições vigente em `RABBIT_INFINITEPAY_TERMS_VERSION`
   e a habilitação das políticas de Studio no banco. A configuração PF/PJ
   define o emissor dos pedidos novos, não os pedidos já emitidos. A chave
   da InfinitePay é exclusiva do backend, nunca no chat, no código ou no
   navegador do comprador. Não use `RABBIT_INFINITEPAY_ONEOFF_SALES=public`
   para substituir o piloto; ele só deve ser considerado após o teste real.
4. O sócio paga pessoalmente de uma conta comum. Conferir o pagamento no
   provedor, saldo 820, edição, débito proporcional e download. Em resultado
   incerto, não crie outro link para o mesmo pedido.
5. Para suspender novas vendas, desligar `RABBIT_INFINITEPAY_ONEOFF_SALES`.
   Isso não cancela links já emitidos; manter ativos verificação, replay,
   acesso e resumos para atender os pedidos anteriores. Chaves antigas
   permanecem até a reconciliação dos pedidos vinculados.
