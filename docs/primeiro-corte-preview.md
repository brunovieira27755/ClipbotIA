# Rabbit Design · Do primeiro corte à primeira compra
A página foi preparada em cima da revisão 4b81115. O lançamento posterior libera apenas a página e o caminho de uso, sem compra de teste, anúncios, rastreamento novo ou alteração de saldo real.

| Etapa | O que foi verificado | Próximo teste |
|---|---|---|
| Página de entrada | Rota pública, fora do índice de busca nesta primeira rodada. Página mobile-first, demonstração sintética 480×270 → 360×640 e três temas interativos. Sem rastreador na rota. | Testar layout, consentimento e navegação em celulares reais. |
| Login e teste | Testes locais de acesso inicial, saldo, conta antiga e conta sem acesso. A prévia reusa o cadastro e encaminha o login ao Estúdio. | Validar Google e e-mail confirmado com uma identidade de teste, inclusive se a confirmação abrir outra aba. |
| Envio, revisão e download | Fluxos exercitados em testes de componentes do Estúdio, com dados isolados. Os vídeos de exemplo são para assistir, não consomem saldo. | Subir uma gravação autorizada de 2–5 minutos em homologação e medir até o MP4 baixado em um celular. |
| Checkout Starter | R$30/60 minutos e permissões verificados nas simulações do backend. A oferta no Estúdio depende do saldo e do catálogo. | Nenhuma transação real. Conferir em homologação a volta ao pedido, sem disparar outra cobrança. |
| Confirmação | Os testes locais cobrem erros na emissão, retorno/prova inválida, confirmação válida e confirmação repetida. A confirmação válida credita uma vez. | Validar a ponta a ponta somente num ambiente controlado; não criar pedido em produção. |
| Medição | Agregador isolado com dados fictícios: separa origens, parceiro, página e anúncio; janela de 7 dias; elimina pedidos duplicados e não conta pendentes como venda. | O sistema atual não mede visitantes únicos, primeira exportação ou recompra por campanha de forma confiável. A prévia não ativa coleta nova. Definir consentimento e associação mínima antes de ativar. |

## Usar a prévia
- O HTML autônomo demonstra visual e roteiros sem login, transmissão de dados ou checkout. Abra no navegador, de preferência também no celular.
- Para a versão integrada: inicie a aplicação **em homologação** e acesse `/primeiro-corte`. Não habilite a confirmação nem cole credenciais de produção no ambiente de teste.
- Para o ensaio com cinco iniciantes, peça que gravem uma fala própria de 2–5 minutos, escolham um corte e baixem o MP4, sem orientação. Registre a primeira tela em que travaram, o tempo até a exportação e se o download foi concluído. Convites não foram enviados.

## Criativo orgânico de 20 segundos · duas aberturas para o mesmo corte
- A, 0–5 s: “Só mais um corte…” / Coelho: “Já pensou em criar seu próprio canal de cortes?”
- B, 0–5 s: “Eu não sei editar!” / Coelho: “Olha o que a Rabbit fez com esse vídeo.”
- 5–9 s: mostre o parceiro gravando a resposta no celular e subindo o mesmo vídeo na Rabbit. 9–13 s: toque o corte real com legenda em PT-BR. 13–16 s: mostre a revisão e o download. 16–20 s: “Grave uma história sua e teste a Rabbit: 10 minutos de vídeo no primeiro acesso, sem cartão.”
- Use o mesmo corpo e a mesma chamada nos dois criativos. Identifique a parceria; use material próprio ou autorizado e não prometa monetização ou renda. Compare primeiro as duas páginas com o mesmo criativo; só depois alterne as aberturas.
