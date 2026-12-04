# Rabbit Design: ensaio de upload resumível

Implementação opt-in para homologação. Não muda o limite comercial, o plano de armazenamento, as regras de créditos ou a configuração em produção. Só um projeto autorizado recebe a opção. O fluxo HTTP simples é mantido para todos os demais usuários, clientes antigos e arquivos até 6.000.000 bytes.

## Configurar apenas no ambiente de homologação

1. Confirme que o workspace de teste tem os buckets privados e as políticas de leitura, inserção e exclusão por usuário, e use uma conta QA já habilitada no editor.
2. No serviço **API** de teste, use a origem padrão do projeto Supabase e configure `RABBIT_TUS_UPLOADS_ENABLED=1` e `RABBIT_TUS_UPLOADS_TEST_USER_IDS=<UUID QA autorizado>`. Pode separar vários UUIDs por vírgula. Mantenha as duas variáveis ausentes em produção.
3. Abra `/studio` como QA. O servidor oferece TUS só após criar o rascunho, vinculado a `<usuário>/<projeto>/source.mp4`. O navegador usa o JWT do próprio usuário no domínio direto daquele projeto Supabase, sem chave administrativa, assinatura compartilhada ou sobrescrita. O CSP libera essa origem exata apenas na página do estúdio enquanto o recurso está opt-in.
4. O cap de prévia continua 50.000.000 bytes por arquivo. O tamanho de cada pedaço TUS é 6 MiB, salvo o último. Um MP4 sintético de 12 a 20 MB é suficiente para ensaiar vários pedaços sem exceder o plano.
5. Depois do primeiro pedaço, interrompa a rede do navegador de teste e religue. Registre se o navegador obteve o progresso via `HEAD` e continuou no byte retornado, em vez de mandar a parte já aceita novamente. Se esgotar as tentativas, mantenha a mesma aba e arquivo selecionado e clique em enviar para retomar. Confirme que existe um projeto e um arquivo final no caminho privado. O projeto só fica disponível para a fila após o backend validar o tamanho real do objeto, e só enfileirar/debitar se um trabalho for solicitado depois.
6. Repita com dois uploads em abas distintas e dois usuários QA autorizados. Não compartilhe URL de sessão, token, nomes reais ou gravações privadas. Verifique que cada conta só vê seus próprios projetos e arquivos. Teste também um arquivo acima do cap sem enviar bytes ao provedor.

Se o protocolo direto não estiver disponível nesse ambiente, não aumente o cap e não desabilite verificações. Retire a flag/allowlist e confirme que o fluxo simples permanece. Flags não revogam sessões de armazenamento já iniciadas; o Supabase pode manter a sessão TUS por até 24 horas. Recarregar ou fechar a aba não retoma, por desenho: não gravamos URL da sessão nem identidade do arquivo em armazenamento do navegador. Remoção programada de rascunhos abandonados e suporte a vídeos longos reais continuam separados.

## Provas locais

- `python -m unittest tests.test_project_resumable_upload -v`
- `node --test tests/project_resumable_upload_browser.test.cjs`
- `node --check static/app.js`

A simulação cobre resposta perdida depois de o armazenamento aceitar um pedaço, queda prolongada e retomada do mesmo projeto, cursor incompatível, destinatário inválido, usuário não elegível e flag desligada. Não equivale a uma homologação no Supabase. Na primeira rodada real, confirme CORS de `Location`, `Upload-Length` e `Upload-Offset`, funcionamento em navegador, tempo e uso de rede.

Referências: [Supabase Resumable Uploads](https://supabase.com/docs/guides/storage/uploads/resumable-uploads), [protocolo TUS 1.0](https://tus.io/protocols/resumable-upload), [implementação da rota no Supabase Storage](https://github.com/supabase/storage/blob/master/src/http/routes/tus/index.ts).
