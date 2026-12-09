begin;
create table if not exists public.rabbit_seller_company_draft (
  id smallint primary key check (id = 1),
  legal_name text not null check (char_length(legal_name) between 2 and 180),
  cnpj text not null check (cnpj ~ '^[0-9]{14}$'),
  updated_at timestamptz not null default now()
);
alter table public.rabbit_seller_company_draft enable row level security;
revoke all on public.rabbit_seller_company_draft from public, anon, authenticated;
grant select, insert, update, delete on public.rabbit_seller_company_draft to service_role;
commit;
