-- Apply only after asaas_detached_promo_reservations.sql in a test database.
-- Credits stay in a separate lot. It is not a live Studio entitlement yet.
begin;
create table public.asaas_detached_promo_lots (
 order_id uuid primary key references public.asaas_detached_promo_orders(id),
 user_id uuid not null,
 starting_minutes integer not null check(starting_minutes in (820,1630)),
 remaining_minutes numeric not null check(remaining_minutes>=0 and remaining_minutes<=starting_minutes),
 created_at timestamptz not null default now(),
 expires_at timestamptz not null,
 suspended_at timestamptz,
 check (expires_at>created_at)
);
create index asaas_detached_promo_lots_owner on public.asaas_detached_promo_lots(user_id,expires_at);
alter table public.asaas_detached_promo_lots enable row level security;
revoke all on public.asaas_detached_promo_lots from public,anon,authenticated,service_role;
grant select on public.asaas_detached_promo_lots to service_role;

create function public.asaas_detached_promo_bind(p_order uuid,p_ref text,p_checkout text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare o public.asaas_detached_promo_orders%rowtype;
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized'; end if;
 if p_checkout is null or p_checkout !~ '^[A-Za-z0-9_-]{4,90}$' then raise exception 'invalid checkout'; end if;
 select * into o from public.asaas_detached_promo_orders where id=p_order for update;
 if not found or o.external_ref is distinct from p_ref or o.state<>'reserved'
 then return jsonb_build_object('ignored',true); end if;
 if o.checkout_id is not null then
   return jsonb_build_object('bound',o.checkout_id=p_checkout,'reused',true);
 end if;
 update public.asaas_detached_promo_orders set checkout_id=p_checkout where id=o.id;
 return jsonb_build_object('bound',true);
end $$;

create function public.asaas_detached_promo_settle(p_order uuid,p_ref text,p_checkout text,
  p_payment text,p_amount integer,p_duration_days integer)
returns jsonb language plpgsql security definer set search_path='' as $$
declare o public.asaas_detached_promo_orders%rowtype;
declare until_at timestamptz;
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized'; end if;
 if p_payment is null or p_payment !~ '^pay_[A-Za-z0-9_-]{4,86}$'
   or p_checkout is null or p_ref is null or p_amount is null
   or p_duration_days is null or p_duration_days not between 1 and 365
 then raise exception 'invalid one-off proof or duration'; end if;
 select * into o from public.asaas_detached_promo_orders where id=p_order for update;
 if not found or o.external_ref is distinct from p_ref or o.checkout_id is distinct from p_checkout
   or o.amount_cents is distinct from p_amount
 then return jsonb_build_object('ignored',true); end if;
 if o.state='fulfilled' and o.payment_id=p_payment then return jsonb_build_object('duplicate',true); end if;
 if o.state<>'reserved' then return jsonb_build_object('review',true); end if;
 until_at:=now()+pg_catalog.make_interval(days=>p_duration_days);
 -- Global unique payment_id prevents replay across two orders, even concurrently.
 update public.asaas_detached_promo_orders set state='fulfilled',payment_id=p_payment,fulfilled_at=now() where id=o.id;
 insert into public.asaas_detached_promo_lots(order_id,user_id,starting_minutes,remaining_minutes,expires_at)
 values(o.id,o.user_id,o.granted_minutes,o.granted_minutes,until_at);
 return jsonb_build_object('granted',true,'minutes',o.granted_minutes,'expires_at',until_at);
end $$;

create function public.asaas_detached_promo_hold(p_checkout text,p_payment text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare o public.asaas_detached_promo_orders%rowtype;
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized'; end if;
 if p_checkout is null or p_payment is null then return jsonb_build_object('ignored',true); end if;
 select * into o from public.asaas_detached_promo_orders
 where checkout_id=p_checkout and payment_id=p_payment and state='fulfilled' for update;
 if not found then return jsonb_build_object('ignored',true); end if;
 update public.asaas_detached_promo_lots set suspended_at=now() where order_id=o.id and suspended_at is null;
 return jsonb_build_object('held',true);
end $$;
revoke execute on function public.asaas_detached_promo_bind(uuid,text,text),
 public.asaas_detached_promo_settle(uuid,text,text,text,integer,integer),
 public.asaas_detached_promo_hold(text,text) from public,anon,authenticated;
grant execute on function public.asaas_detached_promo_bind(uuid,text,text),
 public.asaas_detached_promo_settle(uuid,text,text,text,integer,integer),
 public.asaas_detached_promo_hold(text,text) to service_role;
commit;
