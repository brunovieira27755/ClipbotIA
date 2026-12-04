begin;
create table if not exists public.asaas_qa_subscription_links (
  subscription_id text primary key,
  checkout_id text not null unique references public.asaas_qa_orders(checkout_id),
  created_at timestamptz not null default now()
);
create table if not exists public.asaas_qa_cycles (
  payment_id text primary key,
  subscription_id text not null references public.asaas_qa_subscription_links(subscription_id),
  due_date date not null,
  amount_cents int not null check (amount_cents > 0),
  state text not null check (state in ('pending','paid','overdue','refunded','disputed','deleted')),
  updated_at timestamptz not null default now()
);
alter table public.asaas_qa_subscription_links enable row level security;
alter table public.asaas_qa_cycles enable row level security;
revoke all on public.asaas_qa_subscription_links, public.asaas_qa_cycles from public, anon, authenticated;
grant select on public.asaas_qa_subscription_links, public.asaas_qa_cycles to service_role;

create or replace function public.record_asaas_qa_cycle(
  p_checkout text,p_subscription text,p_payment text,p_amount int,p_due date,p_state text,p_direct boolean
)
returns jsonb language plpgsql security definer set search_path = '' as $$
declare
  o public.asaas_qa_orders%rowtype;
  link text;
  receipt public.asaas_qa_cycles%rowtype;
begin
  if p_subscription is null or p_subscription !~ '^sub_[A-Za-z0-9_]{4,90}$'
    or p_payment is null or p_payment !~ '^pay_[A-Za-z0-9_]{4,90}$'
    or p_state is null or p_state not in ('pending','paid','overdue','refunded','disputed','deleted')
    or p_due is null then raise exception 'invalid test cycle'; end if;
  select * into o from public.asaas_qa_orders where checkout_id=p_checkout for update;
  if not found or o.state not in ('paid','pending') then return jsonb_build_object('ignored',true); end if;
  if p_amount is distinct from o.amount_cents then raise exception 'unexpected test cycle amount'; end if;
  if p_direct then
    insert into public.asaas_qa_subscription_links(subscription_id,checkout_id)
      values(p_subscription,p_checkout) on conflict do nothing;
  end if;
  select checkout_id into link from public.asaas_qa_subscription_links where subscription_id=p_subscription;
  if link is distinct from p_checkout then raise exception 'unexpected test subscription link'; end if;
  select * into receipt from public.asaas_qa_cycles where payment_id=p_payment for update;
  if found then
    if receipt.subscription_id<>p_subscription or receipt.amount_cents<>p_amount
      then raise exception 'test payment already linked'; end if;
    if receipt.state in ('refunded','deleted')
      or (receipt.state='paid' and p_state in ('pending','overdue'))
      or (receipt.state=p_state and receipt.due_date=p_due) then
      return jsonb_build_object('duplicate',true,'sandbox',true);
    end if;
    update public.asaas_qa_cycles set state=p_state,due_date=p_due,updated_at=now() where payment_id=p_payment;
  else
    insert into public.asaas_qa_cycles(payment_id,subscription_id,due_date,amount_cents,state)
      values(p_payment,p_subscription,p_due,p_amount,p_state);
  end if;
  return jsonb_build_object('recorded',true,'sandbox',true);
end $$;
revoke execute on function public.record_asaas_qa_cycle(text,text,text,int,date,text,boolean) from public,anon,authenticated;
grant execute on function public.record_asaas_qa_cycle(text,text,text,int,date,text,boolean) to service_role;
commit;
