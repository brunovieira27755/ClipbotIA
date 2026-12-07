-- Additive, for a closed, approved pilot only. No migration of sandbox receipts or existing wallets.
begin;
create table public.asaas_live_orders (
 id uuid primary key default gen_random_uuid(),
 user_id uuid not null unique references auth.users(id),
 plan_code text not null references public.plan_catalog(code),
 amount_cents integer not null check(amount_cents>0),
 external_ref text not null unique,
 checkout_id text unique,
 subscription_id text unique,
 customer_id text,
 state text not null default 'creating' check(state in ('creating','pending','active','review')),
 valid_until timestamptz not null default (now()+interval '30 minutes'),
 created_at timestamptz not null default now()
);
create table public.asaas_live_cycles (
 payment_id text primary key,
 order_id uuid not null references public.asaas_live_orders(id),
 cycle_due date not null,
 period_end timestamptz not null,
 granted_minutes numeric not null check(granted_minutes>=0),
 state text not null default 'paid' check(state in ('paid','refunded','review')),
 created_at timestamptz not null default now(),
 unique(order_id,cycle_due)
);
create table public.asaas_live_holds (
 payment_id text primary key,
 order_id uuid not null references public.asaas_live_orders(id),
 kind text not null check(kind in ('refunded','review')),
 created_at timestamptz not null default now()
);
create table public.asaas_live_review_queue (
 payment_id text not null,
 event_kind text not null,
 order_id uuid references public.asaas_live_orders(id),
 reason text not null check(reason in ('unlinked','grant_held')),
 first_seen_at timestamptz not null default now(),
 last_seen_at timestamptz not null default now(),
 resolved_at timestamptz,
 primary key(payment_id,event_kind)
);
alter table public.asaas_live_review_queue enable row level security;
revoke all on public.asaas_live_review_queue from public,anon,authenticated;
grant select on public.asaas_live_review_queue to service_role;
alter table public.asaas_live_orders enable row level security;
alter table public.asaas_live_cycles enable row level security;
alter table public.asaas_live_holds enable row level security;
revoke all on public.asaas_live_orders,public.asaas_live_cycles,public.asaas_live_holds from public,anon,authenticated;
grant select,update(checkout_id,state) on public.asaas_live_orders to service_role;
grant select on public.asaas_live_cycles,public.asaas_live_holds to service_role;

create function public.asaas_live_begin(p_user uuid,p_plan text,p_amount int,p_external_ref text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare o public.asaas_live_orders%rowtype;
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized'; end if;
 if p_user is null or p_external_ref is null or p_external_ref !~ '^rabbit-asaas-live-[a-f0-9]{32}$'
    or p_plan not in ('essencial','creator','studio') or p_amount is null
    or not exists(select 1 from public.plan_catalog where code=p_plan and active and price_brl*100=p_amount)
 then raise exception 'invalid pilot order'; end if;
 perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended('asaas:'||p_user::text,0));
 select * into o from public.asaas_live_orders where user_id=p_user for update;
 if found then return to_jsonb(o); end if;
 if exists(select 1 from public.subscriptions where user_id=p_user and status='active' and period_end>now())
 then raise exception 'choose a test user without an active subscription'; end if;
 insert into public.asaas_live_orders(user_id,plan_code,amount_cents,external_ref)
 values(p_user,p_plan,p_amount,p_external_ref) returning * into o;
 return to_jsonb(o);
end $$;

create function public.asaas_live_queue_review(p_payment text,p_event text,p_reason text,p_order uuid)
returns jsonb language plpgsql security definer set search_path='' as $$
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized'; end if;
 if p_payment is null or p_payment !~ '^pay_[A-Za-z0-9_-]{4,90}$' or p_event is null
    or p_event not in ('PAYMENT_CONFIRMED','PAYMENT_RECEIVED','PAYMENT_REFUNDED',
       'PAYMENT_PARTIALLY_REFUNDED','PAYMENT_CHARGEBACK_REQUESTED','PAYMENT_CHARGEBACK_DISPUTE',
       'PAYMENT_AWAITING_CHARGEBACK_REVERSAL','PAYMENT_OVERDUE','PAYMENT_DELETED')
    or p_reason is null or p_reason not in ('unlinked','grant_held')
    or (p_reason='grant_held') is distinct from (p_order is not null)
 then raise exception 'invalid review event'; end if;
 -- A retry may already have reconciled this payment since the caller read it.
 if p_order is not null then
   perform 1 from public.asaas_live_orders where id=p_order for update;
 end if;
 insert into public.asaas_live_review_queue as q(payment_id,event_kind,order_id,reason,resolved_at)
 values(p_payment,p_event,p_order,p_reason,case when exists(
   select 1 from public.asaas_live_cycles c where c.payment_id=p_payment and c.state='paid'
 ) then now() end)
 on conflict(payment_id,event_kind) do update set
   order_id=coalesce(excluded.order_id,q.order_id),
   reason=case when excluded.order_id is null then q.reason else excluded.reason end,
   last_seen_at=now(),resolved_at=coalesce(q.resolved_at,excluded.resolved_at);
 return jsonb_build_object('queued',true);
end $$;

create function public.asaas_live_apply_payment(p_order uuid,p_checkout text,p_subscription text,
 p_customer text,p_payment text,p_amount int,p_due date)
returns jsonb language plpgsql security definer set search_path='' as $$
declare
 o public.asaas_live_orders%rowtype;
 c public.asaas_live_cycles%rowtype;
 paid_until timestamptz;
 minutes numeric;
 local_today date := (now() at time zone 'America/Sao_Paulo')::date;
 provider_id text := 'asaas:'||p_subscription;
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized'; end if;
 if p_checkout is null or p_checkout !~ '^[A-Za-z0-9_-]{4,90}$'
   or p_subscription is null or p_subscription !~ '^sub_[A-Za-z0-9_-]{4,90}$'
   or p_customer is null or p_customer !~ '^cus_[A-Za-z0-9_-]{4,90}$'
   or p_payment is null or p_payment !~ '^pay_[A-Za-z0-9_-]{4,90}$' or p_due is null
 then raise exception 'invalid canonical payment'; end if;
 select * into strict o from public.asaas_live_orders where id=p_order for update;
 if o.checkout_id is distinct from p_checkout or p_amount is distinct from o.amount_cents
   or (o.subscription_id is not null and o.subscription_id<>p_subscription)
   or (o.customer_id is not null and o.customer_id<>p_customer)
 then raise exception 'payment belongs to a different order'; end if;
 if o.state not in ('pending','active') then return jsonb_build_object('review',true); end if;
 select * into c from public.asaas_live_cycles where payment_id=p_payment;
 if found then
   if c.order_id<>o.id or c.cycle_due<>p_due then raise exception 'payment already belongs to another cycle'; end if;
   if c.state <> 'paid' then return jsonb_build_object('review',true); end if;
   update public.asaas_live_review_queue set resolved_at=now(),order_id=o.id
   where payment_id=p_payment and resolved_at is null;
   return jsonb_build_object('duplicate',true);
 end if;
 if exists(select 1 from public.asaas_live_holds where payment_id=p_payment) then return jsonb_build_object('review',true); end if;
 -- Due date is the canonical original due date, not the date a webhook arrived.
 paid_until := (p_due+interval '1 month') at time zone 'America/Sao_Paulo';
 if p_due>local_today or paid_until<=now() then return jsonb_build_object('review',true); end if;
 -- Only process newer cycles automatically; never add quota on a late/out-of-order older event.
 if exists(select 1 from public.asaas_live_cycles where order_id=o.id and cycle_due>=p_due)
 then return jsonb_build_object('review',true); end if;
 if exists(select 1 from public.subscriptions where user_id=o.user_id and status='active'
    and period_end>now() and provider_subscription_id is distinct from provider_id)
 then return jsonb_build_object('review',true); end if;
 select case when code='studio' then 0 else included_minutes end into strict minutes
 from public.plan_catalog where code=o.plan_code and active and price_brl*100=o.amount_cents;
 if minutes is null or minutes<0 then raise exception 'allowance not configured'; end if;
 insert into public.asaas_live_cycles(payment_id,order_id,cycle_due,period_end,granted_minutes)
 values(p_payment,o.id,p_due,paid_until,minutes);
 update public.asaas_live_orders set state='active',subscription_id=p_subscription,customer_id=p_customer where id=o.id;
 insert into public.subscriptions(user_id,provider,provider_subscription_id,plan_code,status,period_end)
 values(o.user_id,'asaas',provider_id,o.plan_code,'active',paid_until)
 on conflict(provider_subscription_id) do update set status='active',
     period_end=greatest(public.subscriptions.period_end,excluded.period_end)
 where public.subscriptions.user_id=excluded.user_id and public.subscriptions.provider='asaas'
       and public.subscriptions.plan_code=excluded.plan_code;
 if not found then raise exception 'subscription ownership mismatch'; end if;
 if minutes>0 then
   insert into public.credit_wallets(user_id,available_minutes) values(o.user_id,minutes)
   on conflict(user_id) do update set available_minutes=public.credit_wallets.available_minutes+excluded.available_minutes,updated_at=now();
   insert into public.credit_ledger(user_id,delta_minutes,reason) values(o.user_id,minutes,'asaas:'||p_payment);
 end if;
 update public.asaas_live_review_queue set resolved_at=now(),order_id=o.id
 where payment_id=p_payment and resolved_at is null;
 return jsonb_build_object('granted',true,'period_end',paid_until,'minutes',minutes);
end $$;

create function public.asaas_live_hold(p_order uuid,p_subscription text,p_payment text,p_state text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare o public.asaas_live_orders%rowtype;
        c public.asaas_live_cycles%rowtype;
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized'; end if;
 if p_state is null or p_state not in ('refunded','review') or p_subscription is null or
   p_subscription !~ '^sub_[A-Za-z0-9_-]{4,90}$' or p_payment is null or p_payment !~ '^pay_[A-Za-z0-9_-]{4,90}$'
 then raise exception 'invalid review event'; end if;
 select * into strict o from public.asaas_live_orders where id=p_order for update;
 if o.checkout_id is null or (o.subscription_id is not null and o.subscription_id<>p_subscription)
 then raise exception 'review order mismatch'; end if;
 select * into c from public.asaas_live_cycles where payment_id=p_payment;
 if found and c.order_id<>o.id then raise exception 'review payment mismatch'; end if;
 insert into public.asaas_live_holds(payment_id,order_id,kind) values(p_payment,o.id,p_state)
 on conflict(payment_id) do update set kind=excluded.kind where public.asaas_live_holds.order_id=o.id
 and public.asaas_live_holds.kind='review' and excluded.kind='refunded';
 -- A full refund is final for this payment alone; it cannot block unrelated
 -- future paid cycles. An unresolved dispute or partial refund still halts grants.
 if p_state='review' and exists(select 1 from public.asaas_live_holds
      where payment_id=p_payment and order_id=o.id and kind='review') then
   update public.asaas_live_orders set state='review' where id=o.id;
 elsif p_state='refunded' and o.subscription_id is not null and not exists(
       select 1 from public.asaas_live_holds where order_id=o.id and kind='review') then
   update public.asaas_live_orders set state='active' where id=o.id and state='review';
 end if;
 update public.asaas_live_review_queue set resolved_at=now(),order_id=o.id
 where payment_id=p_payment and resolved_at is null;
 if c.payment_id is not null then
   update public.asaas_live_cycles set state=p_state where payment_id=p_payment and state<>'refunded';
   -- Do not touch a later paid period or a shared wallet. Its reconciliation
   -- needs an operator: minutes may already have been spent or reserved.
   if p_state='refunded' and not exists(select 1 from public.asaas_live_cycles
      where order_id=o.id and state='paid' and cycle_due>c.cycle_due) then
     update public.subscriptions set status='cancelled',period_end=least(period_end,now())
     where provider='asaas' and provider_subscription_id='asaas:'||p_subscription
       and user_id=o.user_id and period_end<=c.period_end;
   end if;
 end if;
 return jsonb_build_object('review',true);
end $$;

revoke execute on function public.asaas_live_begin(uuid,text,int,text),
 public.asaas_live_apply_payment(uuid,text,text,text,text,int,date),
 public.asaas_live_queue_review(text,text,text,uuid),
 public.asaas_live_hold(uuid,text,text,text) from public,anon,authenticated;
grant execute on function public.asaas_live_begin(uuid,text,int,text),
 public.asaas_live_apply_payment(uuid,text,text,text,text,int,date),
 public.asaas_live_queue_review(text,text,text,uuid),
 public.asaas_live_hold(uuid,text,text,text) to service_role;
commit;
