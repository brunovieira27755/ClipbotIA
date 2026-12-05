# Rabbit Design Cloud

Base inicial segura do futuro SaaS de edição de vídeos da Rabbit Design.

> **Estado:** API web e catálogo público de planos. **Não** é ainda um editor online com upload, assinaturas ou renderização. O motor legado do ClipbotIA precisa ser migrado com autenticação, storage privado e worker separado antes de ir a produção.

## Executar localmente

Requer Python 3.11 ou superior:

```bash
python -m venv .venv
# Windows: .venv\Scripts\python.exe -m pip install -r requirements.txt
# Linux:
.venv/bin/pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Visite http://127.0.0.1:8000. Verifique `/api/health` e `/api/plans`.

## Deploy na Railway

1. Conecte este repositório ao serviço Railway.
2. A Railway deve detectar o `Dockerfile`; ele utiliza `$PORT`.
3. Opcionalmente configure `SUPABASE_URL` e `SUPABASE_PUBLISHABLE_KEY` (somente a chave **publicável**).
4. Gere um domínio temporário após o deploy passar em `/api/health`.

**Não use chaves `service_role` no frontend.** Não habilite endpoints de upload antes da autenticação, RLS e isolamento por usuário.

## Integração existente

O projeto Supabase **ClipbotIA Cloud** tem planos Essencial (R$100/320 min), Creator (R$150/430 min), Pro (R$250/minutos ilimitados) e buckets privados. A API deste repositório só consulta o catálogo de planos publicável. Pagamentos e créditos ainda exigem backend validado e webhooks.

## Próximos módulos

- Supabase Auth e sessões verificadas no backend
- Upload privado com links assinados
- Jobs persistentes e workers independentes com FFmpeg
- GPT Editorial Engine via OpenAI Responses API
- Consumo atômico de minutos após validação por ffprobe
- Webhooks de pagamento, notificações e observabilidade

O código desktop/legado não foi incluído nesta base pública porque seu backend anterior não possuía controles multiusuário necessários para hospedagem aberta.


## Rabbit Design: cadastro, planos e liberação de acesso

### Já implementado no backend e no frontend
- Cadastro e login por e-mail/senha via Supabase Auth.
- Checkout Essencial R$ 100 (320 min), Creator R$ 150 (430 min), Pro R$ 250 (minutos ilimitados).
- Botões com os três links informados da InfinitePay.
- Painel de conta com plano, expiração, minutos e acesso ativo/pendente.
- Endpoint GET /api/me valida Bearer token na Supabase Auth antes de consultar assinaturas e créditos via RLS.
- Endpoint GET /api/editor/access retorna 403 para usuários sem assinatura ativa ou expirada; não libera a edição online, que ainda precisa de worker privado.
- Endpoint POST /api/payment-claims armazena referência de pagamento como **pending**; não altera assinatura nem saldo.
- A tabela payment_claims tem RLS: leitura/inserção de pedidos pendentes somente pelo próprio usuário; sem UPDATE/DELETE pelo navegador.

### Deploy Railway
1. Conecte a branch main e faça Redeploy para aplicar os novos commits.
2. Configure opcionalmente as variáveis de ambiente:
   - SUPABASE_URL = https://cyijeviwqusrgpoqbugx.supabase.co
   - SUPABASE_PUBLISHABLE_KEY = chave publicável do projeto (sb_publishable_...)
3. NÃO configure SUPABASE_SERVICE_ROLE_KEY no frontend e não a envie ao GitHub.
4. Teste /api/health, /api/config e /api/plans.
5. Teste cadastro, confirmação de e-mail, login, usuário sem assinatura, expiração, e uma referência de pagamento pendente.
6. Em Supabase > Authentication > URL Configuration, defina Site URL como https://rabbit-design-cloud-production.up.railway.app (posteriormente app.rabbitdesign.com.br), e URLs de retorno exatas para seu domínio.
7. Antes de divulgar a novos clientes, configure um provedor SMTP para e-mails de confirmação e recuperação de senha.

### ATENÇÃO: links fixos NÃO fazem assinatura automática
Os 3 links de checkout informados são links fixos; não levam um pedido próprio order_nsu por usuário, nem fazem confirmação automática no SaaS. Portanto, nenhuma compra nesses links ativa acesso sem revisão e confirmação no painel da InfinitePay.

Para liberação automática:
- Habilite Checkout Integrado no painel InfinitePay e obtenha uma API Key (guarde apenas nas variáveis privadas do backend).
- Um usuário autenticado inicia a compra e o servidor cria um registro de pedido associado ao user_id.
- Crie um link personalizado com POST /links e order_nsu exclusivo, webhook_url e redirect_url.
- No webhook, confirme com POST /payment_check e verifique paid:true, order_nsu, transaction_nsu, slug e valor correto, nunca confie somente no retorno do navegador ou no webhook sem validação.
- Atualize subscriptions + credit_wallets + credit_ledger com uma transação atômica e chave única do pagamento para evitar créditos duplicados em retentativas.
- Trate estornos e vencimento, removendo acesso quando a assinatura expirar.
- A API de Checkout Integrado da InfinitePay faz pagamentos avulsos, não cobrança recorrente automática. Para recorrência use um produto de assinaturas compatível e verifique como consumir eventos confiáveis.

Referência: https://www.infinitepay.io/checkout-documentacao

### Liberação manual temporária
1. Na InfinitePay, confirme a venda realmente compensada, com valor e identidade do pagador.
2. Confira o Supabase Auth user_id do cliente e o código do plano.
3. **Somente por SQL administrativo/serviço seguro**, registre a cobrança identificada de forma única e atribua assinatura e minutos, sempre de maneira idempotente.
4. Nunca aceite o simples ID informado pelo comprador como prova automática de pagamento.

### Limitações atuais
Login/checagem de assinaturas estão implementados, mas ainda não há edição de vídeos acessível na web, processamento multiusuário, renovação automática, nem webhook de confirmação ativo. O sistema foi projetado para falhar de forma fechada quando não há assinatura validada.


## Nova identidade visual (Dezembro 2026)

Os arquivos já estão na branch \`main\`:

- \`/\`: home premium com login/cadastro diretamente no hero e checkouts da InfinitePay.
- \`/dashboard\`: área autenticada, plano, minutos, expiração e referência de pagamento.
- \`/admin\`: painel de conferências pendentes, **somente leitura**, acessível apenas ao UUID administrativo autorizado pelo backend.
- \`/static/styles.css\` e \`/static/app.js\`: visual e experiência compartilhados.

### Ações para publicar na Railway

1. Em Railway > Rabbit Design Cloud > Deployments, faça o deploy do último commit da \`main\`. Se o auto deploy estiver indisponível, efetue redeploy manual. Verifique os logs.
2. Visite \`https://rabbit-design-cloud-production.up.railway.app/api/health\`.
3. Visite \`/\` e teste cadastro, confirmação de e-mail e login. Em Supabase Authentication > URL Configuration, ajuste o Site URL e os Redirect URLs de produção.
4. Configure SMTP próprio antes de convidar clientes (o e-mail padrão do Supabase é limitado).
5. Teste uma conta **sem** assinatura: \`/api/editor/access\` deve responder 403.
6. Teste \`/dashboard\` com sessão válida e um envio de referência pendente; confirme que o saldo permanece zero.
7. O site \`rabbitdesign.com.br\` da Hostinger é **independente** desta implantação; publique a mesma interface por um deploy específico ou redirecione o domínio para a plataforma após configurar DNS, sem sobrescrever o site comercial por engano.

### Painel administrativo

1. Crie sua própria conta de usuário e confirme o e-mail no Supabase.
2. No Supabase > Authentication > Users, copie o UUID da sua conta.
3. Em Railway > Variables, configure \`RABBIT_ADMIN_USER_IDS\` com esse UUID (ou UUIDs separados por vírgula).
4. Configure \`SUPABASE_SERVICE_ROLE_KEY\` como **variável privada da Railway**; nunca a cole em arquivo do GitHub, HTML ou chat.
5. Faça redeploy e abra \`/admin\` com sua conta autenticada. A tela é SOMENTE leitura; confirmação de transações e liberação de créditos permanecem sob procedimento administrativo verificado.
6. Não distribua \`/admin\` como painel público ou conceda acesso por e-mail informado pelo navegador.

### Limitações

- O editor online com FFmpeg/GPT ainda não foi conectado ao worker SaaS.
- Os checkouts fixos da InfinitePay não identificam a compra por UUID do usuário. Pagamentos não podem ativar automaticamente planos sem verificação no servidor.
- O catálogo \`plan_catalog\`, RLS e tabelas existentes do Supabase foram preservados.
- A senha nunca é armazenada no banco Rabbit: a autenticação ocorre diretamente no Supabase Auth.
