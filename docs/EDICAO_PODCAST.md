# Studio: edição vertical de podcasts

## Legendas
Selecione o estilo no Studio. A exportação SRT usa os mesmos blocos do vídeo com legenda, com até duas linhas; a opção limpa mantém o SRT separado. Em modo dinâmico, o trecho em destaque muda de cor no momento medido pelo transcritor, não de tamanho ou posição. Se houver grafias conhecidas, informe-as no campo de nomes, marcas e siglas. O transcritor local usa essas grafias como referência, não como substituição obrigatória. Legendas já gravadas no vídeo original não são removidas.

## Smart Face
Dentro do mesmo plano, o editor limita a velocidade, segura detecções perdidas brevemente e abre o quadro quando a evidência permanece incerta. Cortes que já existem na fonte reiniciam o rastreamento. Movimento de boca é evidência visual, não diarização nem identificação biométrica. Se dois rostos forem confiáveis mas a fala estiver incerta, o plano aberto tem preferência. Um original já em 9:16 pode ficar intacto quando reenquadrar não ajuda.

## Quando preservar o quadro inteiro
Em reportagens, tutoriais e gravações com créditos ou legendas nas bordas, use **Quadro inteiro**. O vídeo fica em 9:16 com margens neutras e sem cortar os elementos da fonte. A legenda do Rabbit continua na área segura.

## Referências e mídia de apoio
- Com **Sugerir referências** ligado e sem tema público, as sugestões do texto são apenas locais. Um tema público digitado é o único texto enviado à Wikipédia e ao Wikimedia Commons quando a opção está ligada. Resultados de terceiros são sugestões a revisar: uma licença listada não comprova permissão para todo uso, e similaridade de nome não comprova identidade ou evento.
- Para inserir, use **Imagem de apoio**, envie seu JPG/PNG/WebP/MP4, indique uma expressão dita e confirme o direito de uso. O resultado mantém a voz do original. O relatório registra o trecho, tempos no original e no corte e dados de fonte, licença e crédito, quando informados. Sem correspondência, direito confirmado ou arquivo disponível, o podcast permanece. Nenhum resultado remoto é baixado ou colocado automaticamente.

## Verificação
`python -m unittest discover -s tests -v` e `node --test tests/*.test.cjs`.
Instale também requirements-worker.txt para testar PyAV e FFmpeg. Use vídeo próprio sem legendas gravadas, com um falante, uma dupla em plano aberto e uma menção com mídia autorizada. Conferir perda e retorno de rosto, troca de câmera do original, sobreposição de falas e exatidão das palavras e dos tempos. Confirme visualmente o crédito de mídia e a legibilidade no celular. A decisão de lançamento é separada da comparação local.
