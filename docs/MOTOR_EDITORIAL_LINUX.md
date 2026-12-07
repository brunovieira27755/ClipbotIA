# ClipBot no estúdio Rabbit Design

O assinante entra em `/dashboard` e abre `/studio`. A API confere a assinatura e o dono do recurso em cada operação. O navegador envia os arquivos diretamente ao armazenamento privado. As franquias e o checkout continuam sob responsabilidade dos módulos de cobrança.

## Edição

O formulário aceita o MP4 original e uma mídia complementar de até 200 MB cada. A trilha MP3 opcional aceita até 32 MB. O projeto guarda o perfil editorial, a quantidade solicitada, a duração e os ajustes usados na renderização.

O worker Linux usa Faster-Whisper para transcrever em português com tempos de palavras. O seletor procura até dez trechos distintos de 70 a 90 segundos e prioriza o contexto da fala e as instruções do projeto. Um usuário que já tem um corte nessa faixa pode escolher manter o vídeo inteiro. Smart Face acompanha o rosto visível. Smart Gameplay estima a região da webcam ou usa o canto informado. Se a detecção automática for incerta, a gravação completa é preservada e o relatório registra essa decisão.

A composição pode usar mídia inferior contínua ou uma inserção curta de imagem de apoio. O renderizador oferece título de abertura, legendas clássicas ou dinâmicas, exportação limpa, áudio equilibrado e música própria. O MP4 usa H.264, AAC e composição vertical Full HD. O relatório inclui os tempos, as ações aplicadas, a auditoria de fala e o SHA-256 do MP4. O estúdio permite assistir ao resultado e baixar o vídeo, as legendas, a transcrição e o relatório.

A revisão opcional suspende o trabalho após a seleção. O dono tem 48 horas para escolher os trechos. A aprovação aproveita a transcrição e a reserva originais. Cancelamento ou expiração libera os minutos. O modo adaptativo consulta as preferências de legenda registradas pelo mesmo cliente, perfil e tipo de conteúdo.

A pesquisa opcional consulta Wikipédia e Wikimedia Commons com palavras-chave. As referências aparecem na revisão do corte. O diretor GPT depende das variáveis privadas `RABBIT_GPT_ENABLED=1` e `OPENAI_API_KEY` no worker e pode receber amostras de fala e avaliações. Sem a integração, a edição local continua disponível. O chat textual do estúdio usa uma configuração independente na API.

## Publicação

Em **Minhas redes**, o assinante conecta as contas pelo Upload-Post, informa a própria chave, busca o perfil e escolhe os destinos. A chave vai para o Supabase Vault. A API retorna apenas os dados da conexão necessários para o estúdio. Ao remover a conexão, o banco exclui o segredo e cancela os envios pendentes.

Cada projeto começa com a publicação desmarcada, inclusive quando os ajustes são reutilizados. A autorização vale para a versão específica da conexão e para os cortes desse projeto. Um corte pronto também pode ser autorizado ou agendado na revisão. O worker verifica a assinatura e o destino antes do envio, usa uma chave de idempotência por rede e confirma o resultado com o provedor. Depois que o envio chega à rede, o cliente pode gerenciá-lo na própria plataforma.

A integração depende das contas, autorizações e limites do Upload-Post de cada assinante. As condições atuais estão nos [planos do provedor](https://www.upload-post.com/pricing/). Os contratos técnicos estão na [API de vídeo](https://docs.upload-post.com/api/upload-video) e na [API de perfis](https://docs.upload-post.com/api/user-profiles).

## Publicação da versão

Após as migrações das franquias e dos uploads grandes, aplicar, em ordem, `sql/clipbot_studio.sql`, `sql/clipbot_social.sql`, `sql/clipbot_plan_review.sql`, `sql/clipbot_editor_messages.sql` e `sql/clipbot_review_expiry_fix.sql`. O banco precisa do Supabase Vault. A API e o worker devem executar a mesma revisão. As imagens de produção, a reserva e o estorno, a fila de publicação e a renderização de mídia são verificados pelo fluxo de validação do GitHub.
