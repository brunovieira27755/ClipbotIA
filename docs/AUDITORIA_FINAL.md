# Rabbit Design Cloud: auditoria de lançamento

**Veredito inicial: NÃO ABRIR VENDAS.** Atualização de 04/12/2026.
Base observada: `5e5f467cbe880efa244076810d57de703f7d9580`, em ambos os serviços Railway. Este documento distingue configuração observada, teste automatizado, teste externo e requisitos pendentes. Uma etapa não substitui a outra.

## Evidência existente

- FastAPI e worker em serviços Railway separados; a API respondeu `/api/health`. O worker anterior processou um vídeo em português e entregou um MP4 vertical reproduzível de 80 s com áudio. Foi uma conta de QA já provisionada; não houve prova de cadastro por novo cliente.
- O Supabase tem os buckets de originais e resultados privados. A inspeção de catálogos verificou filtros RLS por dono e RPCs de fila restritos ao servidor. Não é ainda um teste de isolamento com duas contas reais de QA.
- Os três valores do Asaas Sandbox são R$ 100, R$ 150 e R$ 250. Um pagamento inicial fictício, uma segunda mensalidade simulada manualmente, um estorno e o cancelamento chegaram ao Supabase. A repetição não duplicou recibos, e não concedeu créditos comerciais.
- A configuração pública aponta para a AbacatePay Sandbox como fluxo padrão, habilita Asaas só em teste e mantém vendas desligadas. **Não há provedor comercial comprovado no aplicativo.** Não recriar checkouts de teste para validar o que já foi demonstrado.
- A landing page Hostinger já está no ar. Não há entrada DNS para o subdomínio planejado do editor, nem domínio customizado associado ao serviço Railway. O Google ainda não está habilitado no Supabase.

## P0 · Antes de abrir vendas

| Área | Causa observada | Correção e teste de aceite | Estado |
|---|---|---|---|
| Domínio e identidade | `app.rabbitdesign.com.br` não aponta para o editor; Google desativado; entrega SMTP externo não demonstrada. | Subdomínio no serviço API na porta efetiva 8080, CNAME/TXT exatos no Hostinger, HTTPS e allowlist de redirects Supabase. Cliente OAuth Google servindo o callback do Supabase; segredo só no provedor. Confirmar cadastro, reset, retorno OAuth, refresh, logout e isolamento com duas contas controladas. | Pendente; acesso aos painéis e remetente transacional precisam ser verificados. |
| Checkout comercial | Asaas apenas em Sandbox, integração sem concessão real. Não confundir recibo de QA com pagamento comercial. | Verificar aprovação da conta de produção e escolher um único provedor. Aplicar crédito e histórico no mesmo commit por pagamento verificado. Testar concorrência, confirmação repetida, eventos fora de ordem, renovação, cancelamento, falha e estorno de ciclo anterior antes de um teste controlado autorizado. | Sandbox testado; produção bloqueada. |
| Tamanho de arquivo | A cadeia atual trabalha com cerca de 50 MB e upload em um pedido. Isso não representa podcast ou live de 20–30 min. | Informar o limite antes do cadastro. Testar upload privado resumível, retomada, mídia inválida, dois envios e binário de saída. Antes de aumentar, medir custos de armazenamento e tráfego e uso de recursos. | Fluxo pequeno observado; longos e retomada não comprovados. |
| Fila e saldo | O worker fazia múltiplas atualizações independentes para falha e reembolso; uma interrupção poderia deixar reserva pendente. Sem lease com token de tentativa, requeue verificado ou publicação atômica de todas as saídas. | Exercitar falha antes e depois de debitar, lease expirado, reprocessamento sem saída duplicada, rejeição de tentativa antiga e publicação completa ou nenhuma. Nunca simular queda no serviço usado por usuários enquanto houver trabalhos ativos. | Pendente de aceite integrado. |
| Banco reproduzível | Fila, políticas de Storage e base existem ao vivo, mas o repositório não contém todas as migrações de base. | Capturar baseline somente de esquema, com grants/RLS e funções, validar restauração em ambiente isolado e rodar o contrato de catálogo. Testar acesso cruzado de leitura, gravação e download com duas contas QA. | Catálogo auditado; restauração não comprovada. |
| MP4 utilizável | Uma execução real pequena foi bem-sucedida, não uma matriz de mídia. A implementação original valida apenas parte do formato da saída. | Processar narrativa em PT-BR de 20–30 min; medir tempos, memória, bytes e débito único. Inspecionar 1080×1920, MP4/H.264/AAC, duração, decodificação, sincronismo e armazenamento. Atestar arquivos curtos, sem áudio, inválidos e limitação de crédito sem saldo negativo. | Um teste pequeno aprovado; matriz e processamento longo pendentes. |
| Operação e segurança | Liveness da API não indica worker saudável; configurações de health check e limites de recursos no painel precisam de teste. Não há evidência de alerta ou restauração. | Separar vida do HTTP de prontidão do worker. Medir uptime, uso, eventos de fila, falhas de login/pagamento e correlação sem conteúdo privado. Testar recovery e rollback em ambiente isolado, revisão estática/dependências, retenção, backups e alertas. | Liveness observada; preparação operacional pendente. |
| Políticas e atendimento | Não foram verificados textos finais ou canal publicado. | Confirmar titular, contato, identidade do controlador, prazos, fluxo de atendimento e política comercial. Revisar juridicamente antes de publicar. | Rascunhos separados; publicação bloqueada. |

## P1/P2 · Qualidade e oferta verificável

- **Narrativa:** o motor local já tem Whisper, heurísticas e FFmpeg. Validar ganchos, contexto e desfecho em narrativas autorizadas em português. GPT só deve ser acionado com chave, consentimento e orçamento aprovados. O testador deve comparar a passagem escolhida, não apenas comparar ordem de exibição.
- **Smart Face, Gameplay e Split Screen:** lançar na vitrine somente após amostras com cena off-center, troca de falante, rosto perdido, HUD e câmera ausente. Não usar blur como preenchimento padrão. Portar as referências desktop mais novas sem substituir a base Linux.
- **Legendas e exportação:** checar palavras, pontuação, contraste, posição, áudio e reprodução em mobile. Não afirmar que existe estilo ou 60 fps enquanto não houver validação.
- **B-roll e trilha:** usar recursos autorizados, registrar fonte e licença por item e preservar a voz no mix.
- **Experiência premium:** mostrar estados reais do editor e do plano; fluxo “interpretar → revisar → confirmar → enviar job” sem decisões financeiras a partir de texto do modelo; histórico, exclusão, suporte, responsividade e navegação por teclado.
- **Capacidade:** antes da abertura, fazer uma matriz de jobs em staging e assumir no máximo a concorrência medida, com acompanhamento de custo, tamanho dos MP4 e egress.

## Sequência de aprovação

1. CI e teste local. Gate automação: falhar com contratos ausentes, credenciais indevidas ou regras financeiras que permitam emissão duplicada.
2. Banco isolado: aplicar restauração e migrações, executar testes de tenancy, concorrência e reembolso.
3. Preview protegida: duas contas QA controladas, OAuth/reset e mídia autorizada. Validar hostname, SSL e autenticação antes de colocar link na landing comercial.
4. Cobrança: Sandbox já dá a referência; validar credenciais de produção e transações comerciais somente mediante autorização explícita da operação e do valor.
5. Lançamento: vendas continuem desligadas até confirmar os quatro passos anteriores e a revisão de políticas. Aprovação de PR não é aprovação de go-live comercial.

## Fontes operacionais

- [Railway: domínios](https://docs.railway.com/networking/domains/working-with-domains)
- [Supabase: redirects](https://supabase.com/docs/guides/auth/redirect-urls), [Google](https://supabase.com/docs/guides/auth/social-sign-in/auth-google), [SMTP](https://supabase.com/docs/guides/auth/auth-smtp), [limites de arquivo](https://supabase.com/docs/guides/storage/uploads/file-limits) e [upload retomável](https://supabase.com/docs/guides/storage/uploads/resumable-uploads).
- [Asaas: checkout recorrente](https://docs.asaas.com/docs/checkout-com-assinatura-recorrente).
