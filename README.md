# Rabbit Design Cloud

Base inicial segura do futuro SaaS de edição de vídeos da Rabbit Design.

> **Estado:** API web e catálogo público de planos. **Não** é ainda um editor online com upload, assinaturas ou renderização. O motor legado do ClipbotIA precisa ser migrado com autenticação, storage privado e worker separado antes de ir a produção.

## Executar localmente

Requer Python 3.11 ou superior:

```bash
python -m venv .venv
# Windows: .venv\Scripts\python.exe -m pip install -r requirements.txt
# Linux:
.venv/bin/pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Visite http://127.0.0.1:8000. Verifique `/api/health` e `/api/plans`.

## Deploy na Railway

1. Conecte este repositório ao serviço Railway.
2. A Railway deve detectar o `Dockerfile`; ele utiliza `$PORT`.
3. Opcionalmente configure `SUPABASE_URL` e `SUPABASE_PUBLISHABLE_KEY` (somente a chave **publicável**).
4. Gere um domínio temporário após o deploy passar em `/api/health`.

**Não use chaves `service_role` no frontend.** Não habilite endpoints de upload antes da autenticação, RLS e isolamento por usuário.

## Integração existente

O projeto Supabase **ClipbotIA Cloud** tem planos Essencial (R$100/120 min), Creator (R$150/230 min), Studio (R$250/480 min) e buckets privados. A API deste repositório só consulta o catálogo de planos publicável. Pagamentos e créditos ainda exigem backend validado e webhooks.

## Próximos módulos

- Supabase Auth e sessões verificadas no backend
- Upload privado com links assinados
- Jobs persistentes e workers independentes com FFmpeg
- GPT Editorial Engine via OpenAI Responses API
- Consumo atômico de minutos após validação por ffprobe
- Webhooks de pagamento, notificações e observabilidade

O código desktop/legado não foi incluído nesta base pública porque seu backend anterior não possuía controles multiusuário necessários para hospedagem aberta.
