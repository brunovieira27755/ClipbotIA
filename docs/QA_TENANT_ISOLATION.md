# Contrato de isolamento entre contas · Prévia Rabbit

Execute na raiz do repositório, em ambiente de desenvolvimento:

```sh
python -m pip install -r requirements.txt httpx==0.28.1
python -m unittest discover -s tests -p 'test_preview_tenant_isolation.py' -v
```

Os testes entram pelas rotas FastAPI reais e simulam o transporte Auth, PostgREST e Storage. Duas contas independentes, ambas com assinatura ativa, têm projetos e resultados distintos. O simulador aplica os filtros que a aplicação enviou, sem ocultar registros por conta própria. Ele não acessa a rede nem usa chaves, usuários ou vídeos reais.

Critérios: cada conta só encontra seus projetos e cortes; a confirmação de upload de outra conta retorna 404 sem alterar o projeto nem consultar o Storage; o download cruzado retorna 404 sem sequer solicitar URL assinada; o dono recebe URL com pedido de expiração de 180 segundos; sessão ausente ou rejeitada retorna 401 antes de qualquer chamada privilegiada.

Este é um teste da aplicação, não uma validação do RLS real, do relógio do Storage ou de um deploy. Antes da abertura comercial, repetir os cenários com duas contas controladas e mídia sintética em ambiente isolado, verificar as mesmas permissões via Storage autenticado e confirmar que uma URL legítima expira de fato. Não usar arquivos de clientes, tokens de produção ou links compartilhados para a homologação.

