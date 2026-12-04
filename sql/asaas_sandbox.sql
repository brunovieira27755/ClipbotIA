begin;
create table if not exists public.asaas_qa_orders (
  external_ref text primary key check (external_ref ~ '^rabbit-asaas-qa-[a-f0-9]{32}$'),
  user_id uuid not null references auth.users(id),
  plan_code text not null references public.plan_catalog(code),
  amount_cents integer not null check (amount_cents > 0),
  checkout_id text unique,
  state text not null default 'creating' check (state in ('creating','pending','paid','closed')),
  created_at timestamptz not null default now()
);
create table if not exists public.asaas_qa_receipts (
  event_id text primary key,
  checkout_id text not null references public.asaas_qa_orders(checkout_id),
  kind text not null check (kind in ('CHECKOUT_PAID','CHECKOUT_EXPIRED','CHECKOUT_CANCELED')),
  received_at timestamptz not null default now(),
  unique(checkout_id,kind)
);
alter table public.asaas_qa_orders enable row level security;
alter table public.asaas_qa_receipts enable row level security;
revoke all on public.asaas_qa_orders,public.asaas_qa_receipts from public,anon,authenticated;
grant select,insert,update on public.asaas_qa_orders to service_role;
grant select on public.asaas_qa_receipts to service_role;

create or replace function public.record_asaas_qa_event(p_checkout text,p_event text,p_kind text)
returns jsonb language plpgsql security definer set search_path = '' as $$
declare recorded text;
begin
  if p_kind is null or p_kind not in ('CHECKOUT_PAID','CHECKOUT_EXPIRED','CHECKOUT_CANCELED')
     or p_event is null or p_event !~ '^[A-Za-z0-9_&.:-]{6,160}$' then
    raise exception 'invalid sandbox event';
  end if;
  perform 1 from public.asaas_qa_orders where checkout_id=p_checkout for update;
  if not found then return jsonb_build_object('ignored',true); end if;
  insert into public.asaas_qa_receipts(event_id,checkout_id,kind)
    values(p_event,p_checkout,p_kind) on conflict do nothing returning event_id into recorded;
  if recorded is null then return jsonb_build_object('duplicate',true); end if;
  update public.asaas_qa_orders set state=case when p_kind='CHECKOUT_PAID' then 'paid' else 'closed' end
    where checkout_id=p_checkout and state<>'paid';
  return jsonb_build_object('recorded',true,'sandbox',true);
end $$;
revoke execute on function public.record_asaas_qa_event(text,text,text) from public,anon,authenticated;
grant execute on function public.record_asaas_qa_event(text,text,text) to service_role;
commit;
