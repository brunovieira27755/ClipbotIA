# Rabbit: validar as vendas antes de escalar

Use amostras representativas antes de atribuir a causa de uma queda nas vendas. O checkout atual é InfinitePay, não o Asaas legado. Não mude preços, provedor ou orçamento com base em uma amostra curta.

## Medição

- No Railway (API de produção), procure `rabbit_conversion event=` para visualizações da página, planos visíveis, clique por pacote, passagem para login, catálogo indisponível e falha ao abrir checkout. Categorias por sinal: meta, google, tiktok, other, none. Sem identificação de visitante, sem gravação de sessão: conte eventos, não usuários únicos nem atribuição de vendas. Alguns navegadores limitam o sinal; rastreadores e testes também podem influir, então use como diagnóstico.
- `rabbit_conversion_server event=`: link realmente criado e vinculado ao pedido, compra realmente confirmada e crédito concedido pela primeira vez. Não confundir com clique ou retorno da InfinitePay. Logs são diagnóstico, não livro-caixa nem histórico permanente. Confirme pagamentos pelo registro de pedidos/InfinitePay.
- Com acesso ao Meta e configuração de privacidade: site PageView, planos ViewContent, cadastro realmente confirmado CompleteRegistration, redirecionamento InitiateCheckout; Purchase apenas da transação confirmada, com valor BRL, identificador opaco de evento e deduplicação. FirstCutGenerated somente após primeiro corte concluído. Não inserir Pixel, Conversions API ou Clarity em painéis, entradas de mídia ou páginas privadas. Validar consentimento, domínio, ID, e eventos de teste antes de ativar. O código atual não chama nenhum desses fornecedores.
- URL sugerida para separar a campanha: `https://app.rabbitdesign.com.br/?utm_source=meta&utm_medium=paid_social&utm_campaign=rabbit_vendas_01`. Não presume acesso nem altera anúncios ativos.

## Teste dos dois criativos, sem publicar ainda

1. **Tela real, 20 segundos.** 0–3s: “Quanto tempo você gasta procurando um bom trecho?”. 3–8s: MP4 próprio em ambiente de teste e as sugestões reais do Studio (sem fingir velocidade). 8–15s: corte vertical real com legenda revisada, comparado com o original. 15–20s: “Pacotes avulsos, sem mensalidade. Veja como funciona.” Sem dados da conta na gravação.
2. **Bruno explicando, 20 segundos.** “Eu criei a Rabbit porque rever uma gravação inteira só pra achar cortes me tomava muito tempo.” Mostre a seleção de um trecho, o ajuste de início e fim e o resultado real. Feche com: “Você revisa, baixa e posta. Sem outra mensalidade.”

Gravar com um arquivo próprio ou com autorização expressa para publicação. Mostrar tempo real ou identificar quando acelerar a captura. Não chamar a demonstração ilustrativa de resultado real nem inventar depoimentos, economia ou conversões.

## Limite para um novo plano

Starter de R$19,90/60 min e primeiro corte gratuito são hipóteses, não ofertas ativas. Medir custo variável por minuto de origem em uma transcrição e render íntegros (não um teste que reaproveitou transcrição), custos de egress, taxas, suporte, falhas e margem. Para cortesia pública, limitar conta verificada, jobs/duração e reuso, separando custo e eventuais compras. Não aumentar o limite de upload antes de testar recuperação e volume de armazenamento/processamento. Não rodar novo anúncio nem aumentar gasto antes de validar eventos e recebimento real com comprador autorizado.
