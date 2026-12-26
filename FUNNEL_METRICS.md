# Rabbit: leitura do funil (v1)
Dados de diagnóstico agregados, sem identificação de visitante. Não cruzar eventos
como se fossem uma pessoa ou sessão única, nem chamar diferenças de abandono.
O cliente reduz a origem à categoria meta, google, tiktok, other ou none; categoria
declarada não comprova mídia paga. Guarda só categoria + timestamp na aba por
até 30 min. A política Referrer-Policy: no-referrer impede distinguir várias
navegações internas de entradas diretas. Uma abertura de landing/guia sem
marcação e sem referrer interno verificável limpa a atribuição anterior,
mesmo se o usuário veio de outra página da Rabbit. Outros sinais na mesma
aba (por exemplo, login) podem aproveitar a categoria recente; não há
atribuição entre abas, navegadores ou todas as páginas do funil.
GPC/DNT interrompem os sinais do navegador. Clarity permanece opcional e restrito
à página pública elegível; nada de gravação de login, Estúdio, painel ou pagamento.

`rabbit_conversion event=... channel=...` é no máximo um sinal por evento/documento
com envio aceito pelo navegador. Refresh/reabertura podem contar outra vez;
navegação, bloqueios, falhas e bots podem perder ou inflar sinais. Sem ID,
URL, texto, nome de arquivo, credenciais, vídeo, cupom ou valor de pagamento.

| Evento | Significado |
|---|---|
| landing_view, guide_view | abertura pública/guia; não visitantes únicos |
| guide_cta, trial_cta, signup_cta | ação de início; no guia só “Começar” e “Já gravei”, não “Já tenho conta”; não cadastro ou upload |
| guide_login_cta | ação “Já tenho conta”, login ou Estúdio para sessão existente; distinta de iniciar primeiro corte |
| plans_view | grade entra no campo de visão; não inspeção de preço |
| demo_play | abertura do player (nome histórico); não reprodução |
| demo_progress | avanço observado do vídeo mestre enquanto visível, sem busca; não conclusão |
| demo_plan_cta, demo_trial_cta | ação na demonstração |
| signup_response | resposta HTTP de cadastro aceito; não nova conta garantida |
| signup_confirmation_required | resposta de cadastro sem sessão; não confirmação de email |
| auth_session | autenticação interativa com token (senha/Google); não primeira conta |
| studio_ready | tela acessível após dados carregados; não edição |
| upload_attempt, upload_complete, upload_error | envio submetido, confirmação recebida, ou erro observado; podem coexistir após tentativa repetida |
| download_click | clique no link atual de MP4 (exclui administrador identificado no Estúdio); não prova de arquivo salvo |
| buy_starter/essencial/creator, buy_login, login_complete, checkout_error | sinais já existentes de intenção/erro |

Contagens oficiais de contas novas, concessão de boas-vindas, jobs finalizados/falhos,
arquivos renderizados e pedidos confirmados vêm dos registros persistentes
do servidor, por datas/estados próprios, excluindo testes quando possível.
`rabbit_conversion_server` registra emissão de link e pagamento confirmado;
não é necessário inferir pagamento por retorno do checkout ou clique.
Compare volumes em janelas iguais e informe lacunas de logs/consentimento;
não calcular taxa de conversão por usuário com estes sinais.
