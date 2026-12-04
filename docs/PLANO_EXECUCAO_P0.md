# Execução P0 e validação do release

Não ligar vendas. As correções são revisadas separadamente da publicação.

## Testes replicáveis

```bash
python -m pip install -r requirements.txt httpx==0.28.1
npm install --prefix /tmp/rabbit-sql --no-save --package-lock=false --ignore-scripts @electric-sql/pglite@0.4.3
export RABBIT_PGLITE_MODULE=/tmp/rabbit-sql/node_modules/@electric-sql/pglite/dist/index.js
python -m unittest discover -s tests -v
node tests/queue_failure_recovery_fixture.mjs
node --test tests/asaas_checkout_browser.test.cjs
```

O SQL reproduz a configuração mínima da fila em ambiente descartável e sem dados privados, testa rollback sob falha de escrita, estorno único, lotes limitados, permissões e conclusão conjunta dos registros de vídeos. `sql/verify_release_schema.sql` é um diagnóstico somente leitura; não recria o banco nem substitui um teste de isolamento com duas contas.

## Ordem de publicação e rollback

1. Guardar as versões de API e worker atualmente ativas. Conferir estado da fila, saldo de QA e capacidade. Não interromper trabalhos reais com uma simulação de queda.
2. Em ambiente isolado, aplicar `sql/queue_failure_recovery.sql` e executar o smoke de recuperação descrito abaixo. Em produção, essa migração aditiva precisa vir **antes** do código do worker. Não altera linhas de pagamento, saldo ou projetos na aplicação da migração. O worker atualizado passa a reparar, em lotes limitados, reservas antigas em jobs falhos.
3. Publicar somente com aprovação e CI verde. Confirmar liveness HTTP `/api/health`; se a revisão de prontidão estiver no ar, checar `/api/health/editor` e verificar vendas desligadas. Verificar os dois SHAs no Railway.
4. Usar duas contas de QA e mídia própria. Enviar MP4 dentro do limite, confirmar tamanho vindo do Storage, gerar MP4, verificar os streams e reproduzir o resultado. Confirmar um único débito e isolamento do download. Não usar a conta de cobrança de produção para conceder créditos de teste.
5. Em staging, simular interrupção após reservar e antes de concluir; validar estorno único e ausência de registros de saída parciais. Confirmar comportamento com worker indisponível e retorno normal. O worker ainda opera com uma réplica; não ativar paralelismo ou retentativa automática até existir lease por tentativa e limpeza de objetos órfãos.
6. Em caso de regressão, reverter primeiro a revisão do worker/API. Manter as funções SQL aditivas até não haver worker novo em execução. Não reverter saldo com script genérico; usar exclusivamente transações auditadas.

## Escopo de mídia comprovado

A execução sintética local usou 170 s de áudio/vídeo e legendas e gerou um MP4 de 80 s com 1080×1920, H.264 e AAC, aproximadamente 13,25 MB. Uma decodificação independente do arquivo inteiro terminou sem erro e a versão sem áudio foi rejeitada. A etapa GPT foi simulada. Isso não atesta um upload longo no Supabase, GPT real nem enquadramento automático de falante. O limite de 50 MB por arquivo permanece; a publicação de vídeos longos exige transporte retomável, capacidade medida e políticas privadas de retenção.

## Próximas verificações independentes

- DNS do editor e HTTPS; callback e reset pelo hostname definitivo; login novo com Google e confirmação por endereço externo.
- Reproduzir esquema completo em backup isolado e executar o contrato no ambiente recuperado.
- Usuários simultâneos, 20–30 minutos de material autorizado e pelo menos um cenário de falante fora do centro.
- Checkout comercial decidido e aprovado, correlação entre pagamento e saldo, auditoria dos ciclos e no-go se algum teste de produção controlada faltar.
