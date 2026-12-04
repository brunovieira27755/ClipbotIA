-- Additive. No existing orders, memberships, or balances are migrated.
begin;
create table if not exists public.abacate_orders (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id),
    plan_code text not null references public.plan_catalog(code),
    product_id text not null,
    amount_cents integer not null check (amount_cents > 0),
    included_minutes numeric not null check (included_minutes > 0),
    dev_mode boolean not null,
    external_id text not null unique,
    checkout_id text unique,
    subscription_id text unique,
    state text not null default 'creating' check (state in ('creating','pending','subscribed','closed')),
    created_at timestamptz not null default now(),
    cancelled_at timestamptz
);
create unique index if not exists abacate_active_order
    on public.abacate_orders(user_id,dev_mode) where state in ('creating','pending');
create table if not exists public.abacate_receipts (
    dev_mode boolean not null,
    event_id text not null,
    order_id uuid not null references public.abacate_orders(id),
    kind text not null,
    subscription_id text not null,
    payment_id text,
    cycle_start timestamptz,
    cycle_end timestamptz,
    created_at timestamptz not null default now(),
    primary key(dev_mode,event_id)
);
create unique index if not exists abacate_payment_once on public.abacate_receipts(dev_mode,payment_id)
    where payment_id is not null;
create unique index if not exists abacate_cycle_once on public.abacate_receipts(dev_mode,subscription_id,cycle_end)
    where cycle_end is not null;

alter table public.abacate_orders enable row level security;
alter table public.abacate_receipts enable row level security;
revoke all on public.abacate_orders,public.abacate_receipts from public,anon,authenticated;
grant select,insert,update on public.abacate_orders to service_role;
grant select on public.abacate_receipts to service_role;

create or replace function public.begin_abacate_checkout(p_user uuid,p_plan text,p_product text,
 p_amount integer,p_dev boolean,p_external_id text)
returns setof public.abacate_orders
language plpgsql security invoker set search_path = '' as $$
declare
    minutes numeric;
    row_order public.abacate_orders%rowtype;
begin
    if p_user is null or p_dev is null or p_amount is null or p_product !~ '^prod_[A-Za-z0-9_-]{6,140}$'
       or p_external_id !~ '^rabbit-[a-f0-9]{32}$' then
       raise exception 'invalid AbacatePay order';
    end if;
    perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(p_user::text || ':' || p_dev::text,0));
    select * into row_order from public.abacate_orders
    where user_id=p_user and dev_mode=p_dev and state in ('creating','pending')
    for update;
    if found then
        return next row_order;
        return;
    end if;
    if not p_dev and exists(select 1 from public.subscriptions
       where user_id=p_user and status='active' and period_end>now()) then
        raise exception 'active subscription already exists';
    end if;
    select included_minutes into strict minutes from public.plan_catalog
        where code=p_plan and active and price_brl * 100 = p_amount;
    insert into public.abacate_orders(user_id,plan_code,product_id,amount_cents,included_minutes,dev_mode,external_id)
        values(p_user,p_plan,p_product,p_amount,minutes,p_dev,p_external_id) returning * into row_order;
    return next row_order;
end $$;
revoke execute on function public.begin_abacate_checkout(uuid,text,text,integer,boolean,text) from public,anon,authenticated;
grant execute on function public.begin_abacate_checkout(uuid,text,text,integer,boolean,text) to service_role;

-- Exactly one committed receipt per event, payment and verified subscription cycle.
-- Receipt, period and wallet always commit together; sandbox receipts never grant spendable minutes.
create or replace function public.reconcile_abacate_subscription(p_order uuid,p_event text,p_kind text,
 p_subscription text,p_payment text,p_start timestamptz,p_end timestamptz,p_remote_updated timestamptz,p_cancel_now boolean)
returns text
language plpgsql security definer set search_path = '' as $$
declare
    o public.abacate_orders%rowtype;
    paid boolean := p_kind in ('subscription.completed','subscription.renewed');
    receipt text;
    existing_user uuid;
begin
    if p_kind is null or p_kind not in ('subscription.completed','subscription.renewed','subscription.cancelled','subscription.payment_failed')
      or p_event is null or p_subscription is null or p_remote_updated is null or p_cancel_now is null then
      raise exception 'invalid AbacatePay event';
    end if;
    select * into strict o from public.abacate_orders where id=p_order for update;
    if o.checkout_id is null or (o.subscription_id is not null and o.subscription_id<>p_subscription) then
        raise exception 'subscription does not match order';
    end if;
    if paid and (p_payment is null or p_start is null or p_end is null or p_end<=p_start
        or p_end < now() or p_end>now()+interval '35 days' or p_start>now()+interval '5 minutes') then
        raise exception 'invalid paid period';
    end if;
    if paid and o.cancelled_at is not null then
        return 'cancelled';
    end if;
    insert into public.abacate_receipts(dev_mode,event_id,order_id,kind,subscription_id,payment_id,cycle_start,cycle_end)
    values(o.dev_mode,p_event,o.id,p_kind,p_subscription,
        case when paid then p_payment end,case when paid then p_start end,case when paid then p_end end)
    on conflict do nothing returning event_id into receipt;
    if receipt is null then return 'duplicate'; end if;

    if p_kind='subscription.cancelled' then
        update public.abacate_orders set subscription_id=p_subscription, state='closed',
            cancelled_at=p_remote_updated where id=o.id;
        if p_cancel_now and not o.dev_mode then
            update public.subscriptions set status='cancelled',period_end=least(period_end,now())
              where provider='abacatepay' and provider_subscription_id=p_subscription and user_id=o.user_id;
        end if;
        return 'cancelled';
    end if;
    if not paid then return 'payment_failed_no_grant'; end if;
    update public.abacate_orders set subscription_id=p_subscription,state='subscribed' where id=o.id;
    if o.dev_mode then return 'sandbox_recorded'; end if;
    select user_id into existing_user from public.subscriptions where provider_subscription_id=p_subscription;
    if existing_user is not null and existing_user<>o.user_id then
        raise exception 'AbacatePay subscription user mismatch';
    end if;
    insert into public.subscriptions(user_id,provider,provider_subscription_id,plan_code,status,period_end)
    values(o.user_id,'abacatepay',p_subscription,o.plan_code,'active',p_end)
    on conflict(provider_subscription_id) do update set status='active',
        period_end=greatest(public.subscriptions.period_end,excluded.period_end)
        where public.subscriptions.user_id=excluded.user_id and public.subscriptions.provider='abacatepay';
    if not found then raise exception 'AbacatePay subscription provider mismatch'; end if;
    insert into public.credit_wallets(user_id,available_minutes) values(o.user_id,o.included_minutes)
        on conflict(user_id) do update set available_minutes=public.credit_wallets.available_minutes+excluded.available_minutes,updated_at=now();
    insert into public.credit_ledger(user_id,delta_minutes,reason)
        values(o.user_id,o.included_minutes,'abacatepay:'||p_payment);
    return 'granted';
end $$;
revoke execute on function public.reconcile_abacate_subscription(uuid,text,text,text,text,timestamptz,timestamptz,timestamptz,boolean)
    from public,anon,authenticated;
grant execute on function public.reconcile_abacate_subscription(uuid,text,text,text,text,timestamptz,timestamptz,timestamptz,boolean)
    to service_role;
commit;
