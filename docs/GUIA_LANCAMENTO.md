# Rabbit Design — checklist de lançamento (atualizado em 2026-12-03)

## O que está preparado no código e Supabase
- Supabase Auth: cadastro, login, recuperação de senha
- Assinaturas: tabela, status, vencimento
- Créditos: transações atômicas de ativação, reserva e estorno
- InfinitePay: checkout individual com order_nsu + webhook sem confiança direta; confirmar no payment_check ANTES de ativar plano
- Projetos: API autenticada; upload MP4 via JWT e Storage privado; isolamento em pastas user_id/project_id
- Fila e downloads: registros com RLS e assinaturas
- Worker FFmpeg beta técnico de uma única instância (não é ClipbotIA GPT)
- Frontend: home, login, dashboard, /studio, /admin

## Variáveis do serviço API na Railway (NÃO coloque no GitHub)
- SUPABASE_URL = https://cyijeviwqusrgpoqbugx.supabase.co
- SUPABASE_PUBLISHABLE_KEY = chave publicável sb_publishable_... do Supabase
- SUPABASE_SERVICE_ROLE_KEY = chave PRIVADA do Supabase (só servidor)
- INFINITEPAY_HANDLE = InfiniteTag exata da sua conta, sem $
- INFINITEPAY_API_KEY = chave inchk_..., só nas variáveis privadas do servidor
- PUBLIC_APP_URL = https://rabbit-design-cloud-production.up.railway.app (ajustar se usar app.rabbitdesign.com.br)
- RABBIT_ADMIN_USER_IDS = UUID(s) da conta administradora do Supabase Auth
- RABBIT_WORKER_ENABLED = 0 (deixe desligado até o worker ser validado)
- RABBIT_SALES_ENABLED = 0 (deixe desligado até o produto ficar pronto)

## Variáveis do serviço WORKER, separado da API
- SUPABASE_URL = mesma URL
- SUPABASE_SERVICE_ROLE_KEY = mesma chave privada
- Dockerfile path: Dockerfile.worker
- Sem domínio público, somente 1 réplica

## Checklist necessário antes de liberar clientes
1. Railway: último deploy da branch main aprovado e verificado em /api/health e no navegador.
2. Supabase Authentication > URL Configuration: Site URL e redirects https do domínio em uso.
3. Configure SMTP do Supabase para verificação e recuperação de senha.
4. Faça teste da RLS com **dois usuários**, confirmando que um não pode listar, carregar ou baixar arquivos do outro.
5. Teste a liberação manual de uma conta com pagamento realmente verificado, sem disponibilizar dados sensíveis ao cliente.
6. Habilite Checkout Integrado na InfinitePay, configure chave privada e valide webhook + payment_check usando um pagamento real controlado (não há sandbox oficial). Verifique estorno e reenvio duplicado.
7. Teste upload MP4 com 2 usuários, arquivos inválidos, limites de 50 MB, gravação do status, projeto sem assinatura e conta expirada.
8. Implante e teste worker **somente com RAM e CPU adequados**, inicialmente 1 réplica. Verifique renderização, integridade MP4, consumo de minutos e reembolso automático na falha.
9. Crie rotina de recuperação de jobs travados quando o worker cair. Crie limites de fila, proteção de API, logs estruturados e alertas; sem isso, mantenha beta fechado.
10. Só após integração do motor ClipbotIA atual, transcrição, GPT, qualidade, legendas e B-roll poderão ser oferecidos comercialmente.
11. Configure política de retenção/exclusão, termos de serviço, privacidade LGPD e suporte.
12. Valide capacidade/custo de armazenamento e de transferência para vídeos grandes.
13. Teste checkout, cancelamentos, renovações (Checkout Integrado não fornece cobrança mensal recorrente), estornos, idempotência e conciliação.
14. Conecte domínio: site comercial em rabbitdesign.com.br na Hostinger; aplicação via CNAME app.rabbitdesign.com.br para Railway, seguindo valor exibido no painel Railway. Não invente registros DNS.
15. Somente então configurar RABBIT_WORKER_ENABLED=1 e RABBIT_SALES_ENABLED=1. Não ative antecipadamente.

## Informações/ações do proprietário
- Confirmar InfiniteTag exata da conta InfinitePay (a URL dos links não prova a handle).
- Inserir chaves privadas em Railway > Variables, sem compartilhá-las no chat ou GitHub.
- Confirmar plano de recursos e custo da Railway worker (trial 512MB provavelmente insuficiente).
- Enviar ou disponibilizar num repositório **privado** o motor ClipbotIA mais recente sem credenciais, para integrar os recursos profissionais.
- Revisar política comercial sobre minutos: duração de vídeo original, planos de 30 dias vs assinatura recorrente, créditos acumulam ou expiram.
- Testar pagamentos reais de valor controlado e autorizar cobranças reais somente quando pronto.

## Estado honesto
A API e o UI estão implementados no GitHub, com integrações privadas condicionadas às variáveis. As operações de banco e RLS foram preparadas e verificadas. Não há ainda teste de fluxo completo com credenciais reais de InfinitePay, assinante real, upload e worker funcionando na Railway. Não anuncie a funcionalidade de edição GPT como pronta.
