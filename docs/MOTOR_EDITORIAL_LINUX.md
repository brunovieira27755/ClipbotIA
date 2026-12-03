# Rabbit Design — motor editorial Linux (beta fechado)

Atualização implementada em 03/12/2026 utilizando como base funcional os módulos de transcrição/contexto e o GPT Editorial Director do ClipBot Windows fornecidos pelo proprietário.

## O que o worker faz
1. Busca o MP4 do projeto no Storage privado.
2. Valida duração com FFprobe e reserva os minutos de entrada na carteira em transação atômica.
3. Transcreve com Faster-Whisper em CPU (modelo base, PT-BR).
4. Procura candidatos contextuais com duração de 22 a 90 segundos, sem sobreposição.
5. Opcionalmente usa OpenAI Responses para ordenar candidatos a partir das falas. O MP4 não é enviado à OpenAI e o GPT não pode inventar novos timestamps.
6. Cria legendas SRT e queima legendas simples na saída vertical 1080×1920.
7. Rende MP4 H.264/AAC com FFmpeg e registra o arquivo no Supabase.
8. Registra falhas e tenta devolver minutos reservados caso o job falhe.

## O que ainda NÃO faz
- O diretor GPT não cria uma timeline complexa; ele somente reorganiza candidatos.
- Smart Face, Smart Gameplay, B-roll, trilhas, tracking de falante ativo e editor de timeline ainda não estão portados.
- Este worker não usa o SQLite local, e não importa perfis ou arquivos de usuários do PC.
- A seleção usa transcrição heurística, não comprova eventos visualmente.
- Não há checkpoint/retry para jobs interrompidos por queda, nem fila distribuída; somente UMA instância.
- O processamento não foi testado com credenciais de produção e MP4 real neste servidor.

## Como configurar
Serviço Railway separado usando Dockerfile.worker:
```env
SUPABASE_URL=https://cyijeviwqusrgpoqbugx.supabase.co
SUPABASE_SERVICE_ROLE_KEY=<variável privada da Railway>
RABBIT_WHISPER_MODEL=base
RABBIT_GPT_ENABLED=0
```

Para habilitar análise editorial GPT (opcional, com cobrança de tokens), adicione as variáveis SOMENTE na Railway worker:
```env
OPENAI_API_KEY=<variável privada>
RABBIT_GPT_ENABLED=1
RABBIT_GPT_MODEL=gpt-4.1-mini
```

Nota: `gpt-4.1-mini` é valor inicial e precisa estar disponível na conta/projeto de API. O motor dá fallback para seleção local quando a API não está disponível. O Faster-Whisper pode baixar pesos do modelo na primeira execução; planeje recursos de memória, cache e disponibilidade de rede.

### Ordem segura de teste
- Manter `RABBIT_WORKER_ENABLED=0` na API e `RABBIT_SALES_ENABLED=0`.
- Garantir que o serviço worker tenha pelo menos a capacidade necessária para processamento em CPU (um plano trial de 512MB é provavelmente insuficiente).
- Criar uma conta de teste e um crédito administrativo válido, sem assinatura paga.
- Enviar vídeo próprio, 30–90s, com falas em PT-BR, até 50 MB; testar renderização, legibilidade das legendas, RLS e consumo.
- Só depois ativar fila na API. Nunca abrir vendas antes de QA visual, política de reembolso, tempos de execução, LGPD e pagamento verificado.

### Limites conhecidos
- Os buckets de origem e saída têm limites de 50MB por arquivo, insuficientes para vídeos longos e alguns vídeos 1080p. Configurar Storage/projeto compatível antes do lançamento.
- 1080×1920 pode cortar laterais de imagens horizontais. Crop atual central e estático (sem active-speaker tracking); revisar cenas importantes.
- Uma queda durante a codificação pode deixar job em `processing`; recuperação automática e deduplicação precisam ser concluídas.
- A seleção pode encontrar menos cortes do que o solicitado em material pobre em diálogo, por design. Não inventa cortes para cumprir a quantidade.

## Segurança
NUNCA colocar `SUPABASE_SERVICE_ROLE_KEY`, `OPENAI_API_KEY`, bancos SQLite, arquivos MP4 pessoais nem credenciais em GitHub público. Não habilitar acesso público aos buckets.
