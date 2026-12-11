# Checkout oficial Asaas com vendedor PJ

Este código não ativa vendas. A opção PJ usa a razão social e o CNPJ confirmados, sem publicar CPF e sem tratar rascunho como aprovação. A opção anterior permanece como padrão quando a modalidade não foi selecionada.

1. Manter `RABBIT_ASAAS_PUBLIC_CHECKOUT=0` e não habilitar o sinalizador legado `RABBIT_SALES_ENABLED` ou o piloto. Pelo admin autenticado, consultar `GET /api/admin/asaas-production-company-check`. Este GET usa a chave já vinculada ao Rabbit, não cria cobrança e retorna apenas estados e coincidência. Exigir `account.ready=true` e `company_matches=true`. Se a API não retornar o CNPJ ou não permitir a consulta, não liberar o checkout nem substituir por CPF.
2. Conferir, sem divulgar os dados brutos, a razão social, o CNPJ, a compatibilidade da atividade e o endereço que o titular autorizou publicar. Confirmar integração de produção, eventos, concessão do plano correto e retorno ao Studio antes da abertura. Sandbox comprova o contrato de teste, não entrega de eventos da conta real.
3. Só então configurar `RABBIT_PUBLIC_SELLER_KIND=company` e `RABBIT_PUBLIC_SELLER_COMPANY_SHA256` igual ao digest produzido por `seller_identity.company_release_digest` para o registro exato conferido. Não comitar valores reais. O digest fixa a razão social, o CNPJ e o endereço juntos. Qualquer alteração pede nova conferência; não existe fallback para CPF nessa modalidade. Conferir a página `/ajuda` e o checkout antes de divulgar.
4. Preservar o webhook e a reconciliação. Para interromper novas compras, desativar apenas `RABBIT_ASAAS_PUBLIC_CHECKOUT`. Não apagar cobranças, assinaturas ou recibos.

Referências: [status da conta](https://docs.asaas.com/reference/consultar-situacao-cadastral-da-conta), [dados comerciais](https://docs.asaas.com/reference/recuperar-dados-comerciais).
