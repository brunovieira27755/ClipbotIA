# Worker Rabbit Design (beta técnico)

Este worker gera cortes **técnicos** usando FFmpeg. Ele não utiliza o motor de direção editorial GPT nem produz legendas inteligentes. Não anunciar como edição profissional.

**Pré-requisitos:** Supabase com migrações de reservas aplicadas, processamento com CPU/RAM suficientes e espaço temporário para vídeos. **Nunca inicie dois workers com esta implementação;** a fila atual foi projetada para uma única instância e precisa de reivindicação distribuída e recuperações de jobs antes de escalar.

1. Na Railway, crie serviço **worker** no mesmo projeto, conectado ao mesmo GitHub.
2. Configure em Settings > Build > Dockerfile Path: `Dockerfile.worker`.
3. Configure Variables: `SUPABASE_URL` e `SUPABASE_SERVICE_ROLE_KEY`, ambas privadas.
4. Não gere domínio público para esse serviço.
5. Só depois do teste de um trabalho real e da validação do limite de CPU/RAM, configure `RABBIT_WORKER_ENABLED=1` no serviço API e faça deploy.
6. Em falha, o worker registra o erro e reembolsa automaticamente minutos reservados. Se a instância cair durante o trabalho, o job pode ficar preso em processing; é necessário implementar supervisor e reconciliação antes de abrir ao público.
7. É um beta: saída de vídeo vertical técnico, sem legendas, sem seleção criativa, sem GPT. Use vídeos curtos e consentidos para validar.

A Railway Trial com 512 MB de memória pode não executar este worker de forma confiável. Ajuste plano apenas após verificar o custo; não habilite uploads para usuários pagantes até terminar a validação.
