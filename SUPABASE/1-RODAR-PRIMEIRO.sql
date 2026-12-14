-- =====================================================================
-- FY Entrevista · RODAR ESTE ARQUIVO INTEIRO UMA VEZ
-- Supabase > projeto qnvernpnlllubwrebcir > SQL Editor > New query > colar tudo > Run
-- Faz: tabelas + segurança + senha de sincronização do app (já preenchida).
-- Não mande este arquivo para ninguém: tem a senha que o app usa para mandar dados.
-- =====================================================================

-- =====================================================================
-- FY Entrevista · dashboard do RH · esquema do Supabase
-- Rodar UMA vez no SQL Editor do projeto novo (Supabase > SQL Editor > New query > colar > Run).
-- Pode rodar de novo sem estragar nada (tudo é "if not exists" / "or replace").
--
-- Privacidade: aqui NÃO entra telefone inteiro, texto de conversa nem perfil do WhatsApp.
--   id do candidato = HMAC do telefone com um segredo que só o PC conhece;
--   o telefone aparece só com os 4 últimos dígitos.
-- Quem escreve: o app do PC, só pela função ent_sincronizar (com a senha de sincronização);
--               o RH, só pela função ent_marcar_presenca (Veio/Faltou).
-- Quem lê: só usuários logados que estão na tabela ent_acessos.
-- =====================================================================

create extension if not exists pgcrypto with schema extensions;

-- ---------- tabelas ----------
create table if not exists public.ent_candidatos (
  id              text primary key,             -- HMAC do telefone (nunca o telefone)
  primeiro_nome   text not null default '',
  fone_final      text not null default '',     -- só os 4 últimos dígitos
  origem          text not null default '',
  status          text not null default '',
  aparelho        text not null default '',
  enviado_em      timestamptz,
  respondeu       boolean not null default false,
  data_entrevista date,
  criado_em       timestamptz not null default now(),
  atualizado_em   timestamptz not null default now()
);
create index if not exists ent_candidatos_enviado on public.ent_candidatos (enviado_em);
create index if not exists ent_candidatos_entrevista on public.ent_candidatos (data_entrevista);

create table if not exists public.ent_presenca (
  candidato_id  text primary key references public.ent_candidatos (id) on delete cascade,
  valor         text check (valor in ('VEIO', 'FALTOU')),   -- null = desmarcado
  marcado_em    timestamptz not null,
  origem        text not null check (origem in ('app', 'dashboard')),
  marcado_por   text not null default '',
  atualizado_em timestamptz not null default now()
);

create table if not exists public.ent_aparelhos (
  nome          text primary key,
  estado        text not null default '',       -- conectado | qr | banido | fechado
  desde         timestamptz,
  limite_dia    integer not null default 30,
  enviados_hoje integer not null default 0,
  atualizado_em timestamptz not null default now()
);

create table if not exists public.ent_quedas (
  aparelho      text not null,
  inicio        timestamptz not null,
  fim           timestamptz,
  motivo        text not null default '',
  envios_no_dia integer,
  primary key (aparelho, inicio)
);

create table if not exists public.ent_acessos (
  user_id   uuid primary key references auth.users (id) on delete cascade,
  nome      text not null default '',
  criado_em timestamptz not null default now()
);

create table if not exists public.ent_config (
  id          integer primary key default 1 check (id = 1),
  senha_hash  text,                 -- sha256 da senha de sincronização (a senha mesmo fica só no PC)
  ultima_sync timestamptz,          -- última vez que o PC mandou dados
  pc_versao   text not null default ''
);
insert into public.ent_config (id) values (1) on conflict (id) do nothing;

-- ---------- segurança (RLS) ----------
alter table public.ent_candidatos enable row level security;
alter table public.ent_presenca   enable row level security;
alter table public.ent_aparelhos  enable row level security;
alter table public.ent_quedas     enable row level security;
alter table public.ent_acessos    enable row level security;
alter table public.ent_config     enable row level security;

revoke all on public.ent_candidatos, public.ent_presenca, public.ent_aparelhos, public.ent_quedas,
              public.ent_acessos, public.ent_config from anon, authenticated;
grant select on public.ent_candidatos, public.ent_presenca, public.ent_aparelhos, public.ent_quedas,
                public.ent_acessos to authenticated;

create or replace function public.ent_tem_acesso() returns boolean
language sql stable security definer set search_path = public as $$
  select exists (select 1 from public.ent_acessos where user_id = auth.uid());
$$;

drop policy if exists ler on public.ent_candidatos;
create policy ler on public.ent_candidatos for select to authenticated using (public.ent_tem_acesso());
drop policy if exists ler on public.ent_presenca;
create policy ler on public.ent_presenca for select to authenticated using (public.ent_tem_acesso());
drop policy if exists ler on public.ent_aparelhos;
create policy ler on public.ent_aparelhos for select to authenticated using (public.ent_tem_acesso());
drop policy if exists ler on public.ent_quedas;
create policy ler on public.ent_quedas for select to authenticated using (public.ent_tem_acesso());
drop policy if exists ler_o_proprio on public.ent_acessos;
create policy ler_o_proprio on public.ent_acessos for select to authenticated using (user_id = auth.uid());
-- ent_config: sem política = ninguém lê direto (só pelas funções abaixo)

-- ---------- função do PC: manda tudo o que mudou e recebe as presenças marcadas no dashboard ----------
create or replace function public.ent_sincronizar(
  p_senha      text,
  p_candidatos jsonb default '[]',
  p_aparelhos  jsonb default '[]',
  p_quedas     jsonb default '[]',
  p_presencas  jsonb default '[]',
  p_desde      timestamptz default null,
  p_versao     text default ''
) returns jsonb
language plpgsql security definer set search_path = public, extensions as $$
declare
  v_hash  text;
  v_agora timestamptz := now();
begin
  select senha_hash into v_hash from public.ent_config where id = 1;
  if v_hash is null or p_senha is null or encode(digest(p_senha, 'sha256'), 'hex') <> v_hash then
    raise exception 'senha de sincronização inválida' using errcode = '28000';
  end if;
  if jsonb_array_length(p_candidatos) > 2000 then
    raise exception 'lote grande demais (máx. 2000)';
  end if;

  insert into public.ent_candidatos as c (id, primeiro_nome, fone_final, origem, status, aparelho,
                                          enviado_em, respondeu, data_entrevista, atualizado_em)
  select x.id, left(coalesce(x.primeiro_nome, ''), 40), right(coalesce(x.fone_final, ''), 4),
         left(coalesce(x.origem, ''), 40), left(coalesce(x.status, ''), 20), left(coalesce(x.aparelho, ''), 40),
         x.enviado_em, coalesce(x.respondeu, false), x.data_entrevista, v_agora
  from jsonb_to_recordset(p_candidatos) as x(id text, primeiro_nome text, fone_final text, origem text,
       status text, aparelho text, enviado_em timestamptz, respondeu boolean, data_entrevista date)
  where x.id ~ '^[0-9a-f]{32}$'
  on conflict (id) do update set primeiro_nome = excluded.primeiro_nome, fone_final = excluded.fone_final,
     origem = excluded.origem, status = excluded.status, aparelho = excluded.aparelho,
     enviado_em = excluded.enviado_em, respondeu = excluded.respondeu,
     data_entrevista = excluded.data_entrevista, atualizado_em = v_agora;

  -- presença marcada no app: só vale se for mais nova que a que já está aqui
  insert into public.ent_presenca as p (candidato_id, valor, marcado_em, origem, marcado_por, atualizado_em)
  select x.id, nullif(x.valor, ''), x.marcado_em, 'app', 'PC', v_agora
  from jsonb_to_recordset(p_presencas) as x(id text, valor text, marcado_em timestamptz)
  where exists (select 1 from public.ent_candidatos c where c.id = x.id)
    and coalesce(nullif(x.valor, ''), 'VEIO') in ('VEIO', 'FALTOU')
  on conflict (candidato_id) do update set valor = excluded.valor, marcado_em = excluded.marcado_em,
     origem = 'app', marcado_por = 'PC', atualizado_em = v_agora
  where p.marcado_em < excluded.marcado_em;

  insert into public.ent_aparelhos as a (nome, estado, desde, limite_dia, enviados_hoje, atualizado_em)
  select left(x.nome, 40), coalesce(x.estado, ''), x.desde, coalesce(x.limite_dia, 30), coalesce(x.enviados_hoje, 0), v_agora
  from jsonb_to_recordset(p_aparelhos) as x(nome text, estado text, desde timestamptz, limite_dia int, enviados_hoje int)
  where x.nome is not null
  on conflict (nome) do update set estado = excluded.estado, desde = excluded.desde, limite_dia = excluded.limite_dia,
     enviados_hoje = excluded.enviados_hoje, atualizado_em = v_agora;

  insert into public.ent_quedas as q (aparelho, inicio, fim, motivo, envios_no_dia)
  select left(x.aparelho, 40), x.inicio, x.fim, left(coalesce(x.motivo, ''), 120), x.envios_no_dia
  from jsonb_to_recordset(p_quedas) as x(aparelho text, inicio timestamptz, fim timestamptz, motivo text, envios_no_dia int)
  where x.aparelho is not null and x.inicio is not null
  on conflict (aparelho, inicio) do update set fim = excluded.fim, motivo = excluded.motivo,
     envios_no_dia = excluded.envios_no_dia;

  update public.ent_config set ultima_sync = v_agora, pc_versao = left(coalesce(p_versao, ''), 40) where id = 1;

  -- limpeza (LGPD): candidato parado há 180 dias sai da nuvem
  delete from public.ent_candidatos where atualizado_em < v_agora - interval '180 days';
  delete from public.ent_quedas where inicio < v_agora - interval '180 days';

  return jsonb_build_object(
    'ok', true,
    'agora', v_agora,
    'presencas', coalesce((select jsonb_agg(jsonb_build_object('id', candidato_id, 'valor', valor, 'marcado_em', marcado_em))
                           from public.ent_presenca
                           where origem = 'dashboard' and (p_desde is null or atualizado_em > p_desde)), '[]'::jsonb)
  );
end;
$$;

-- ---------- função do dashboard: Veio / Faltou ----------
create or replace function public.ent_marcar_presenca(p_id text, p_valor text) returns void
language plpgsql security definer set search_path = public as $$
begin
  if not public.ent_tem_acesso() then
    raise exception 'sem acesso' using errcode = '42501';
  end if;
  if p_valor is not null and p_valor not in ('VEIO', 'FALTOU') then
    raise exception 'valor inválido';
  end if;
  insert into public.ent_presenca (candidato_id, valor, marcado_em, origem, marcado_por, atualizado_em)
  values (p_id, p_valor, now(), 'dashboard', coalesce(auth.jwt() ->> 'email', ''), now())
  on conflict (candidato_id) do update set valor = excluded.valor, marcado_em = excluded.marcado_em,
     origem = 'dashboard', marcado_por = excluded.marcado_por, atualizado_em = excluded.atualizado_em;
end;
$$;

-- ---------- função do dashboard: quando o PC mandou dados pela última vez ----------
create or replace function public.ent_status() returns jsonb
language sql stable security definer set search_path = public as $$
  select case when public.ent_tem_acesso()
    then (select jsonb_build_object('ultima_sync', ultima_sync, 'pc_versao', pc_versao, 'configurado', senha_hash is not null)
          from public.ent_config where id = 1)
    else null end;
$$;

-- ---------- função do admin: grava a senha de sincronização (rodar só no SQL Editor) ----------
create or replace function public.ent_definir_senha(p_senha text) returns text
language plpgsql security definer set search_path = public, extensions as $$
begin
  if length(coalesce(p_senha, '')) < 24 then raise exception 'senha curta demais'; end if;
  update public.ent_config set senha_hash = encode(digest(p_senha, 'sha256'), 'hex') where id = 1;
  return 'ok: senha de sincronização gravada';
end;
$$;

-- o Supabase dá EXECUTE para anon/authenticated por padrão: tira de todos e libera só o necessário
revoke execute on function public.ent_sincronizar(text, jsonb, jsonb, jsonb, jsonb, timestamptz, text) from public, anon, authenticated;
revoke execute on function public.ent_marcar_presenca(text, text) from public, anon, authenticated;
revoke execute on function public.ent_status() from public, anon, authenticated;
revoke execute on function public.ent_definir_senha(text) from public, anon, authenticated;
revoke execute on function public.ent_tem_acesso() from public, anon, authenticated;
grant execute on function public.ent_sincronizar(text, jsonb, jsonb, jsonb, jsonb, timestamptz, text) to anon;
grant execute on function public.ent_marcar_presenca(text, text) to authenticated;
grant execute on function public.ent_status() to authenticated;
grant execute on function public.ent_tem_acesso() to authenticated;

-- ---------- senha de sincronização (a mesma que vai dentro do app) ----------
select public.ent_definir_senha('6M40hPlxJXczBG9GappLS_ZzCewTEdGD');

-- ---------- conferir: deve listar 6 tabelas ent_ ----------
select table_name from information_schema.tables where table_schema = 'public' and table_name like 'ent_%' order by 1;
