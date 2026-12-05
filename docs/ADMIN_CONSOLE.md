# Administração do Rabbit Design

O link **Administração** aparece no painel quando o servidor confirma a conta profissional. Em uma aba sem sessão, entre primeiro pelo login do Rabbit. O HTML de `/admin` contém apenas a estrutura da tela, sem dados administrativos. `GET /api/admin/overview` exige sessão validada pelo Supabase Auth, e-mail confirmado, identidade Google vinculada e um único UUID canônico configurado no serviço de API como `RABBIT_ADMIN_OWNER_USER_ID`. A autorização não se baseia em metadados editáveis pelo usuário. Sem configuração válida, o serviço nega o acesso inclusive com o e-mail correto.

A tela exibe a disponibilidade do editor, o estado das vendas e contagens por status dos trabalhos criados nas últimas 24 horas. Não exibe arquivos, usuários, referências de pagamento ou segredos. É somente para consulta. O painel não habilita vendas ou operações financeiras. A integração interna de aprovação financeira ainda exige configuração separada e não deve ser habilitada como parte desta entrega.

Não registre o UUID da conta ou credenciais no repositório. Para revogar o acesso administrativo, remova a variável na API e confirme o deploy dessa configuração. Se mudar a conta profissional, revalide o UUID e a identidade antes de configurar a nova autorização. Para operações futuras de escrita, projete antes autenticação em duas etapas, autorização própria e trilha de auditoria.

## Verificação após a publicação

- Sem sessão, a API administrativa deve retornar 401 e nunca enviar métricas.
- Com outra conta autenticada, deve retornar 403 e o atalho não deve estar visível.
- Com a conta profissional correta, **Administração** abre o resumo. Conferir que se vê somente dados agregados e que as vendas permanecem desativadas.
- Confirmar que o login normal, a página do Studio e as permissões dos buckets não mudaram.
