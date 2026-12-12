# Aceite: cadastro novo seguindo o link de upload

O cadastro iniciado pelo link oficial `/studio#project-form` pode pedir ao
Supabase o retorno fixo `/auth/confirmed`. O visitante precisa entrar com
o mesmo e-mail, mesmo se o aplicativo de e-mail abrir outro navegador. A
página de retorno não verifica identidade, não consome os possíveis tokens
no fragmento e não entrega acesso ao Estúdio. O login e a verificação de
permissão continuam separados.

1. Em homologação, confira a URL exata de confirmação nas
   [URLs permitidas do Supabase](https://supabase.com/docs/guides/auth/redirect-urls)
   e se o modelo de confirmação respeita a URL solicitada. Não use curinga
   nem mude os caminhos de recuperação ou de Google.
2. Ligue `RABBIT_UPLOAD_CONFIRMATION_RETURN=1` **só em homologação**.
   Comece no link do PDF/upload a partir de um celular e cadastre um e-mail
   descartável sob controle da equipe. Receba a mensagem real. Abra em outro
   navegador ou perfil, use o botão e entre com o mesmo e-mail. Confirme
   identidade e rota sem copiar tokens. O teste local substitui o Supabase
   e o e-mail; não prova o modelo SMTP, a lista de redirects ou iOS Safari.
3. Teste link vencido, ausência de e-mail e fallback do Site URL. Para o
   usuário: “Confirme seu e-mail, volte ao link do Rabbit pelo Chrome ou
   Safari e entre com o mesmo e-mail.” Cadastro geral não foi alterado.
4. Teste Google separadamente com conta que não seja dona ou testadora.
   Comece e termine na mesma aba de Safari/Chrome. Se o app social abrir
   WebView bloqueada, abra o link original no navegador e recomece;
   não transfira código ou sessão. A proteção PKCE não muda.
5. Confirme que a conta nova sem compra ainda não pode editar e depois rode
   o aceite de pagamento simulado, débito, retomada, exportação e histórico
   com a mesma conta comum. Confirmação de e-mail não equivale a crédito.

O flag nasce desligado; nenhum cadastro, e-mail real ou alteração de
autenticação em produção faz parte desta mudança.
