# Rabbit Studio: análise da abertura (etapa 1)

Pipeline de referência: Faster-Whisper/PT gera segmentos e palavras com tempo; o seletor
encontra janelas contínuas de 70–90 s e usa cobertura de fala, pistas narrativas e
preferências do projeto. O worker guarda sugestões opcionais para aprovação, renderiza
o intervalo selecionado com FFmpeg e entrega ao sistema de créditos já existente.
Antes desta etapa, a abertura só recebia uma penalidade simples pelo início do segmento.

O Hook Engine compara, em cada início candidato, palavras já completas em 1, 3, 5
e 10 segundos. Sinais restritos em PT-BR penalizam cumprimentos, hesitação e dependência
da fala anterior; perguntas e promessas precisam de evidência indicativa de desfecho no
intervalo para receber bônus. Os ajustes são pequenos e preservam os filtros de duração,
cobertura, final válido, não sobreposição e quantidade máxima. O painel de revisão
mostra os sinais da abertura original e identifica quando faltam marcações. O relatório
de exportação omite a análise quando o intervalo foi ajustado manualmente.

Validação isolada no worker com `RABBIT_HOOK_ENGINE=1`. Ausente ou igual a `0`,
mantém a seleção anterior. Sem migrações, novas chamadas a APIs, alteração de cobrança,
novos downloads ou rearranjo da fala. A direção GPT já existente continua inalterada.
A análise é heurística: pergunta não equivale a suspense, marcador de desfecho não prova
que uma promessa foi cumprida, e esta etapa não mede retenção nem prevê viralização.
Sem tempo por palavra não há inferência dentro de segmentos; a nota adicional fica neutra
se não houver sinais suficientes.

## Validação e limites

- `python -m unittest tests.test_hook_engine tests.test_editorial_batch` compara os dois
  seletores com as mesmas transcrições, incluindo ausência de tempos e lote de dez.
- No exemplo sintético da bateria, o intervalo passa de 0–90 s (cumprimento) a 12–90 s
  (descoberta), mantendo o desfecho. Isso não comprova ganho de retenção real.
- Antes de ativar, comparar em ambiente de teste com vídeos autorizados de mais de um
  nicho, avaliando às cegas gancho, contexto, desfecho e precisão do início.
- Próximas etapas: ranking contextual, diversificação semântica, três aberturas quando
  houver evidência, mídia multimodal com direitos autorizados e métricas reais opt-in.
  Não anunciar Viral Score, reordenação de fala ou previsão de retenção nesta etapa.
