# Rabbit Design: estado das 30 obrigações

Atualizado em 04/12/2026. **Prévia pública com HTTPS não é lançamento comercial.** Não ativar vendas nem cobrar durante estes testes. Os números abaixo seguem a lista de Bruno.

| # | Estado | Evidência ou próximo teste |
|---|---|---|
| 01 | Implementada, não aplicada | Auditoria com gravidade e critérios no PR #6. Testar schema e dependências na publicação. |
| 02 | Parcial | API e worker separados, deploy do GitHub comprovado; prontidão no PR #6. Reinício sob carga precisa de ambiente isolado. |
| 03 | Concluída para prévia | DNS/HTTPS de `app.rabbitdesign.com.br` e retornos no Supabase. Site institucional preservado; login autenticado e URL comercial ainda separados. |
| 04 | Bloqueada | Google e SMTP personalizado ainda não ativos. A página de recuperação carrega; falta testar entrega, sessão, logout e duas contas. |
| 05 | Sandbox concluído | Três planos, pagamento fictício, segunda mensalidade simulada, estorno, cancelamento e reenvio registrados; provedor real e recebimentos não verificados. |
| 06 | Pendente de produção | Sandbox não concede minutos. Proteger grants, especificar política de renovação/estorno e implementar o crédito comercial idempotente antes do go-live. |
| 07 | Implementada em parte | Revisão de catálogos viu RLS ativa e quatro grants mais amplos. Revogação preparada no PR #7; teste de duas contas simulado, ainda sem prova real do Storage. |
| 08 | Parcial | Worker Linux real exportou vídeo de QA; a íntegra da edição desktop ainda não foi portada. |
| 09 | Implementada, não publicada | PR #7 reordena candidatos antes de escolher a quantidade; GPT simulado, qualidade editorial com material real ainda não comprovada. |
| 10 | Pendente | Enquadramento atual central estável, sem blur. Não anunciar rastreamento ou falante ativo. |
| 11 | Pendente | Gameplay, webcam e HUD precisam de detecção e amostras autorizadas. |
| 12 | Implementada em parte | Legendas verticais em até duas linhas e área segura validadas em render local; timestamps palavra a palavra e edição pelo painel não implementados. |
| 13 | Implementada, não publicada | Validação de resolução, H.264/AAC, duração e decodificação; render sintético de 80 s confirmado. Matriz de bitrate, FPS e fontes reais pendente. |
| 14 | Pendente | B-roll, origem/licença, trilha e ducking ainda não comprovados. |
| 15 | Implementada em parte | PR #7 cria falha e estorno atômicos e registra saídas em lote. Migrar primeiro, verificar os três novos RPCs e testar queda; lease, requeue e limpeza ainda faltam. |
| 16 | Implementada em parte | Aplicação valida bytes; os dois buckets permanecem privados. Teto de 50 MB mantido. Retomada acima de 6 MB protegida por lista de QA e testada em simulador; falta Supabase homologado e medir vídeos representativos. |
| 17 | Pendente | Assistente textual existe, mas não está habilitado no deploy atual. Busca/renomeação/erros e experiência mobile pedem validação. |
| 18 | Pendente | Ainda não há confirmação autenticada de um plano de edição vindo do chat; não delegar ações financeiras ao modelo. |
| 19 | Parcial | Painel lê plano, saldo e histórico existentes; revisar estados de fila, suporte e assinatura. |
| 20 | Parcial | Avisos da prévia e limite de upload no PR #6. Tutorial e primeira jornada medidos ainda pendentes. |
| 21 | Parcial | RLS e fronteira de autorização revisadas; falta teste real de isolamento, dependências e revisão final de superfície. |
| 22 | Parcial | Monitoramento de vida da API, verbo de prontidão em PR, e circuito de verificação. Alertas operacionais e de pagamento e métricas de job ainda não estabelecidos. |
| 23 | Pendente | Verificador de schema não restaura. Falta baseline completo de esquema, restauração e teste de rollback isolados. |
| 24 | Parcial | CI já cobre Python, JS, imagens Docker; os novos testes SQL, mídia e isolamento ampliam a cobertura. |
| 25 | Pendente | Apenas recortes de QA/Sandbox e smoke deslogado da prévia comprovaram partes. Jornada completa com duas contas e recuperação ainda não passou. |
| 26 | Pendente | Não divulgar capacidade comercial sem medir carga, tempo, CPU/RAM e egress no staging. |
| 27 | Preparada para revisão | Rascunhos de termos, privacidade, cancelamento, estorno e suporte no PR #6; titular/retenção e política ainda exigem confirmação e revisão jurídica. |
| 28 | Parcial | Landing no ar e copy corretiva de prévia em PR #6. Não interligar aquisição ou pagamentos até as condições comerciais. |
| 29 | Implementada em parte | A camada CSS aperfeiçoa indicação de foco e movimento reduzido. Revisão visual e manual por dispositivo pendente. |
| 30 | Bloqueada | Não aprovar lançamento enquanto acesso de clientes, cobrança real, quota/upload, capacidade, restauração e políticas não forem comprovados. |

**Ordem para retomar publicações:** revisar CI → obter aprovação explícita → publicar #6 → aplicar as migrações do #7, antes do worker → executar `sql/verify_release_schema.sql` e `sql/verify_editor_release.sql` → QA com duas contas e mídia própria → publicar a etapa posterior separadamente quando validada. As rotas públicas são verificáveis sem credenciais com `python tools/smoke_preview.py`; só acrescentar `--require-worker` após #6.
