# Consolidação dos arquivos ClipbotIA — 03/12/2026

## Versões recebidas

Os cinco arquivos do último envio (clipbot_studio(4).py, main(4).py, advanced_editor.py, core(1).py e styled_editor.py) foram comparados com os módulos do pacote RabbitDesign_Cloud_Codigo_Completo(2).zip. São versões anteriores: o ZIP já contém módulos com recursos incorporados posteriormente. A CLI antiga não contempla Smart Face nem Smart Gameplay; o editor antigo usa exportação 720p/30 FPS.

**Não substituir o código atual por essas versões antigas.** Preservar como referências para legendas ASS, paletas, presets e B-roll autorizado.

## Integração cloud já criada

- Worker Linux beta: Faster-Whisper CPU, seleção contextual, ranking GPT opcional, MP4 vertical e legendas.
- Política da v4.3.7: cortes de 70 a 90 segundos baseados em falas completas; sem padding artificial; sem sobreposição de trechos.
- Testes de regressão adicionados para limites de duração e continuidade de tópicos.
- O worker verifica o limite de 50MB antes do upload para o Storage.
- O código ainda necessita teste completo com projeto real e Railway.

## Ainda não implementado/validado online

- Smart Face e Smart Gameplay completos; detector de webcam, tracking e split screen dinâmico.
- Timeline visual e efeitos semânticos da linha 4.3.x.
- Fila distribuída com recuperação após reinicialização e compensação de resultados parciais.
- Reconciliação automática do produto InfinitePay Planos e Recorrências com Supabase.
- Operação e renderização real na Railway.

## Segurança

Nunca publicar SQLite, bancos de backup, tokens, OAuth, variáveis de ambiente privadas, chaves Supabase ou mídias pessoais em GitHub público. O Tkinter é interface Windows e não deve ir para o worker Linux.

Manter RABBIT_SALES_ENABLED=0 e RABBIT_WORKER_ENABLED=0 até testes de ponta a ponta.
