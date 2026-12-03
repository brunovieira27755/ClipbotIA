# Rabbit Design Cloud — operação e pendências de produção

Atualizado em 03/12/2026. Branch: main. Este é o estado do **código e schema**, não uma certificação de produção.

## Entregas

- Login Google com OAuth 2.0 PKCE, callback em /auth/callback, expiração e renovação da sessão.
- Recuperação de senha com página /auth/reset e troca via Supabase Auth.
- Rabbit Assistant com histórico de conversas e mensagens por usuário, exclusão, RLS, autenticação via JWT e GPT opcional.
- Worker editorial Linux: Whisper, seleção contextual de 70–90s, GPT opcional para ranking, legendas e saída MP4 vertical.
- Fila com RPCs atômicos: enqueue_editorial_job; claim_next_edit_job; reserve_job_minutes e fail_stale_edit_jobs.
- Worker heartbeat; API considera worker disponível apenas com último heartbeat há menos de 75s E RABBIT_WORKER_ENABLED=1.
- Pagamentos recorrentes: conferência administrativa manual e auditada, com prevenção de reutilização de provider_payment_id e verificação de plano, valor e e-mail. NÃO há webhook oficial integrado para Planos e Recorrências.
- Os saldos/assinaturas continuam protegidos contra inserção direta pelo cliente. As funções de créditos são exclusivas de service_role.

## Google OAuth — AÇÃO DO PROPRIETÁRIO

1. Google Cloud Console -> APIs e serviços -> Credenciais -> Criar ID do cliente OAuth -> Aplicativo web.
2. Em **Authorized redirect URIs**, cadastrar EXATAMENTE:
   https://cyijeviwqusrgpoqbugx.supabase.co/auth/v1/callback
3. No Supabase Dashboard -> Authentication -> Providers -> Google: habilitar e cadastrar Client ID e Client Secret usando o painel privado (NUNCA no GitHub).
4. No Supabase -> Authentication -> URL Configuration:
   - Site URL: domínio canônico do site Rabbit Design que está publicado;
   - Additional Redirect URLs:
     https://rabbit-design-cloud-production.up.railway.app/auth/callback
     https://rabbit-design-cloud-production.up.railway.app/auth/reset
     https://app.rabbitdesign.com.br/auth/callback
     https://app.rabbitdesign.com.br/auth/reset
   - Usar somente origens realmente configuradas e válidas; remover hosts não utilizados antes de produção.
5. Verificar login e logout, novo usuário Google, retorno /dashboard, token expirado, recuperação e isolamento das contas.
6. Se um domínio personalizado for usado, confirmar HTTPS/TLS na Railway e seu DNS no registrador.

Guia: https://supabase.com/docs/guides/auth/social-sign-in/auth-google
Guia: https://supabase.com/docs/guides/auth/redirect-urls

## Railway — duas aplicações separadas

### API
Source GitHub branch main; Dockerfile = Dockerfile; PORT atribuído pela Railway.
Variáveis PRIVADAS:
- SUPABASE_URL=https://cyijeviwqusrgpoqbugx.supabase.co
- SUPABASE_PUBLISHABLE_KEY (publicável; não use service_role)
- SUPABASE_SERVICE_ROLE_KEY
- PUBLIC_APP_URL (domínio público real)
- RABBIT_ADMIN_USER_IDS (UUIDs das contas de administradores reais; não e-mails)
- RABBIT_SALES_ENABLED=0
- RABBIT_WORKER_ENABLED=0
- RABBIT_MANUAL_BILLING_ENABLED=0
- RABBIT_ASSISTANT_ENABLED=0
- OPENAI_API_KEY (somente se a assistência textual for habilitada; chave de projeto restrita)

### Worker separado
Source GitHub branch main; Dockerfile = Dockerfile.worker; sem domínio público.
- SUPABASE_URL
- SUPABASE_SERVICE_ROLE_KEY
- RABBIT_WHISPER_MODEL=base
- RABBIT_GPT_ENABLED=0
- RABBIT_GPT_MODEL=gpt-4.1-mini (se GPT habilitado)
- OPENAI_API_KEY (apenas se GPT habilitado)
- RABBIT_WORKER_ID=unique-id-da-instancia

Se for usar múltiplos workers, cada um exige ID único. O banco faz claim atômico, mas ainda faltam cancelamento/checkpoint, job lease e robustez de falhas parciais. Começar com UMA instância.

### Ordem segura de ativação
1. API Railway implantada com /api/health respondendo 200.
2. Google OAuth e callbacks testados em HTTPS real.
3. Worker com heartbeat registrado na tabela worker_heartbeats.
4. Crédito de teste gratuito/administrativo devidamente auditado para conta de QA.
5. Teste fim a fim: login -> upload privado MP4 <=50MB -> fila -> transcrição -> MP4 -> QA humano -> download.
6. Habilitar RABBIT_WORKER_ENABLED=1 na API quando houver heartbeat.
7. Verificar comportamento sob arquivo inválido, timeout, falhas de FFmpeg e minutos estornados.
8. Habilitar RABBIT_ASSISTANT_ENABLED=1 com OPENAI_API_KEY somente depois de validar custos, modelo, proteção contra abuso e política de privacidade.
9. Revisar pagamentos e habilitar RABBIT_MANUAL_BILLING_ENABLED=1 apenas quando o administrador souber conciliar cobranças reais no painel InfinitePay.
10. Apenas após QA comercial, considerar RABBIT_SALES_ENABLED=1. NÃO abrir vendas agora.

## Endpoints novos

- GET /auth/callback — conclusão do login Google.
- GET /auth/reset — senha nova.
- GET /api/assistant/status — estado do assistente.
- GET/POST /api/assistant/conversations — histórico.
- GET/POST /api/assistant/conversations/{id}/messages — conversa isolada por usuário.
- DELETE /api/assistant/conversations/{id} — apagar conversa.
- POST /api/admin/approve-recurring-payment — ativação financeira revisada, protegida por UUID de administrador e flag privada.

## Limitações explícitas

- OAuth Google não funciona até o provedor ser ativado no Supabase e configurado no Google Cloud.
- Rabbit Assistant é assistente de TEXTO para direção editorial; não é modelo ChatGPT e não inspeciona o vídeo enviado.
- Smart Face/Smart Gameplay dinâmicos, timeline de edição, B-roll, efeitos e qualidade de vídeo precisam ser portados e validados.
- O Storage atual foi preparado com limite de arquivo 50MB, inadequado para vídeos longos.
- A fila não possui lease renovável ou checkpoints para crash/retries complexos. Recovery marca falha e estorna créditos após prazo de abandono.
- Sem conexão com o painel InfinitePay de recorrência para receber eventos assinados; não há concessão automática de créditos.
- Deploy, domínio e subdomínio não foram verificados pelo executor. GitHub Actions não é teste de produção.
- Google Cloud OAuth Client ID/Secret e chaves de IA/Supabase são segredos; nunca enviar no chat nem commitar.
