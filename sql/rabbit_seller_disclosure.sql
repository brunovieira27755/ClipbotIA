begin;
create table public.rabbit_seller_identity (
  id smallint primary key check(id=1),
  full_name text not null check(char_length(full_name) between 5 and 120),
  cpf text not null check(cpf ~ '^[0-9]{11}$'),
  published_at timestamptz not null default now()
);
alter table public.rabbit_seller_identity enable row level security;
revoke all on public.rabbit_seller_identity from public,anon,authenticated;
grant select,insert,update,delete on public.rabbit_seller_identity to service_role;
commit;
