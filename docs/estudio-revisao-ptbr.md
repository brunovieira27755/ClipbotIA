# Revisão de cortes em português

## Como usar

1. Em Estúdio → Edição, escreva “Gere cinco cortes de 1 minuto e 30 segundos sobre a final com legendas discretas”. Clique em **Aplicar ajustes do pedido**. Confira os campos e a estimativa de saldo na revisão. A quantidade é um máximo. O alvo não garante a duração exata. A seleção automática continua entre 70 e 90 segundos.
2. Use **pergunta e resposta**, **história completa** ou **reviravolta** para orientar a classificação local. Os nomes do assunto orientam a busca por palavras. A edição não inventa falas. O botão interpreta quantidade, alvo e estilo por regras locais e não ativa publicação.
3. Em **Corrigir nomes nas legendas**, informe por exemplo `Neimar = Neymar`. Até 20 trocas de uma palavra por outra no projeto. As trocas se aplicam à faixa de legenda antes de gerar o vídeo e o SRT. Confira o efeito de palavras comuns e homônimos. Títulos e transcrição fonte ficam intactos. Em vídeo limpo, o ajuste aparece só no SRT.
4. Use **Dupla** para uma câmera horizontal fixa com uma pessoa na metade esquerda e outra na direita. A imagem inteira de cada metade é preservada, com margens quando necessário. Para material que troca de câmera, prefira Smart Face. Dupla não faz diarização.
5. Marque **Revisar e ajustar os cortes pela transcrição**. Em Projetos, abra a sugestão, veja início e final e use **Começar aqui** ou **Terminar aqui**. Tudo entre as duas falas será incluído. Limites de 15 a 90 segundos dentro da proposta. Quando faltarem marcações completas, use o ajuste em segundos. Alertas são heurísticas, não garantias. Baixa confiança só aparece quando a transcrição contém esse dado.

## Selecione o gancho

Na revisão, abra **Selecione o gancho** em cada corte. Pesquise uma parte da fala, com ou sem acentos, e escolha o horário da ocorrência desejada. O início passa para aquela frase, sem repetir a fala nem deslocar o fim. **Voltar ao início sugerido** preserva ajustes de fim. **Voltar ao trecho sugerido** restaura os dois limites. A aprovação envia apenas os tempos para a mesma operação de recorte.

A busca é local e limitada ao trecho sugerido. O sistema divide falas pelo horário real das palavras quando há pontuação e alinhamento confiável. Sem esse alinhamento usa o bloco transcrito, sem inventar tempos. Frases que deixariam menos de 15 segundos até o fim ficam desativadas. Um título manual é um texto sobreposto e não seleciona áudio.

## Operação e validação

Usa o contrato atual de studio_review_trim.sql e os campos JSON já existentes. Atualizar o worker antes da interface para que novos projetos Dupla e grafias sejam respeitados. Projetos existentes seguem válidos. Sem mudança de acesso ao piloto social ou à cobrança. Em falhas de confirmação o worker consulta o mesmo identificador com intervalo progressivo e não reenvia o vídeo. No piloto, o quinto retorno 404 com contador de tentativa leva a conferência manual. Demais limites da fila continuam no banco.

Para homologar, usar gravações autorizadas com sotaques distintos, interrupções, nomes próprios, fala rápida e dois convidados. Comparar versões sobre as mesmas fontes, no mesmo alvo e quantidade, ocultando a origem das propostas dos avaliadores. Registrar quantos cortes foram sugeridos e aprovados sem ajuste, cortes que perderam contexto, erros de nome por minuto, rostos cortados e tempo até o primeiro download. Registrar também fontes sem saída. A meta sugerida de 80% publicáveis sem ajuste ainda precisa de avaliação humana. Validar em celular, com download e reprodução do MP4. Em redes, testar com simulação de atraso e conferência de duplicação, sem postagem pública.

## Decisões do radar

- A [edição por transcrição](https://feedback.descript.com/announcements/edit-descript-projects-inside-chatgpt) motivou os controles de início e fim. Remover blocos intermediários exige uma montagem descontínua e novos tempos para áudio e legendas.
- O [incidente de 24 de dezembro](https://status.opus.pro/cmy1meota019c1mpao1vn06wh) motivou a revisão de reenvios. Novos destinos públicos dependem de validação ponta a ponta do provedor e da conta.
- Priorizar uma comparação real de custo por gravação, sem equiparar créditos de IA a minutos de origem. Manter o modelo avulso atual. Referências de [OpusClip](https://www.opus.pro/pricing) e [CapCut](https://www.capcut.com/pt-br/pricing).
- Próximas avaliações: atribuição de fala por pessoa, alinhamento audiovisual em câmeras alternadas, instruções livres de montagem e exportação 4K. Só adotar com testes de qualidade e custo. O PR anterior de ganchos #70 também altera a seleção. Reconciliar as regras antes de combiná-las.
