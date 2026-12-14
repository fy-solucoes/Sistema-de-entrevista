-- Rodar DEPOIS de criar o login do Eduardo em Authentication > Users > Add user
-- (e-mail + senha, marque "Auto Confirm User"). Troque o e-mail abaixo e clique em Run.
insert into public.ent_acessos (user_id, nome)
select id, 'Eduardo' from auth.users where email = 'EMAIL_DO_EDUARDO@EXEMPLO.COM'
on conflict (user_id) do nothing;

select a.nome, u.email from public.ent_acessos a join auth.users u on u.id = a.user_id;
