-- Keep receipts and prior orders. A verified terminal checkout can be replaced;
-- a timeout, browser redirect, or uncertain provider response cannot.
begin;
alter table public.asaas_live_orders
 add column source text not null default 'pilot' check(source in ('pilot','public')),
 add column terminal_at timestamptz,
 add column terminal_status text check(terminal_status in ('CANCELED','EXPIRED')),
 add constraint asaas_live_terminal_consistent check(
   (terminal_at is null and terminal_status is null) or
   (terminal_at is not null and terminal_status is not null and state='review')
 );
alter table public.asaas_live_orders drop constraint asaas_live_orders_user_id_key;
create unique index asaas_live_one_open_user_idx on public.asaas_live_orders(user_id) where terminal_at is null;

create function public.asaas_public_begin(p_user uuid,p_plan text,p_amount int,p_external_ref text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare o public.asaas_live_orders%rowtype;
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized'; end if;
 if p_user is null or p_external_ref is null or p_external_ref !~ '^rabbit-asaas-live-[a-f0-9]{32}$'
   or p_plan is null or p_plan not in ('essencial','creator','studio') or p_amount is null
   or not exists (select 1 from public.plan_catalog where code=p_plan and active and price_brl*100=p_amount)
 then raise exception 'invalid public order'; end if;
 perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended('asaas:'||p_user::text,0));
 select * into o from public.asaas_live_orders where user_id=p_user and terminal_at is null for update;
 -- Existing subscriptions (any provider) cannot start an overlapping order.
 if exists (select 1 from public.subscriptions where user_id=p_user and status='active' and period_end>now())
 then return jsonb_build_object('conflict',true); end if;
 if exists (select 1 from public.asaas_live_review_queue q join public.asaas_live_orders a on a.id=q.order_id
     where a.user_id=p_user and a.terminal_at is not null and q.resolved_at is null)
 then return jsonb_build_object('conflict',true); end if;
 if o.id is not null then return to_jsonb(o); end if;
 insert into public.asaas_live_orders(user_id,plan_code,amount_cents,external_ref,source)
 values(p_user,p_plan,p_amount,p_external_ref,'public') returning * into o;
 return to_jsonb(o);
end $$;

create function public.asaas_checkout_mark_unpaid(p_checkout text,p_external_ref text,p_status text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare o public.asaas_live_orders%rowtype;
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized'; end if;
 if p_checkout is null or p_checkout !~ '^[A-Za-z0-9_-]{4,90}$'
    or p_status is null or p_status not in ('CANCELED','EXPIRED')
 then raise exception 'invalid terminal checkout'; end if;
 select * into o from public.asaas_live_orders where checkout_id=p_checkout for update;
 if not found then return jsonb_build_object('ignored',true); end if;
 if p_external_ref is not null and p_external_ref is distinct from o.external_ref
 then return jsonb_build_object('ignored',true); end if;
 if o.terminal_status is not null then return jsonb_build_object('duplicate',true); end if;
 if o.state<>'pending' or o.subscription_id is not null
   or exists(select 1 from public.asaas_live_cycles where order_id=o.id)
   or exists(select 1 from public.asaas_live_holds where order_id=o.id)
 then return jsonb_build_object('ignored',true); end if;
 update public.asaas_live_orders set state='review',terminal_at=now(),terminal_status=p_status where id=o.id;
 return jsonb_build_object('closed_unpaid',true);
end $$;
revoke execute on function public.asaas_public_begin(uuid,text,int,text),
 public.asaas_checkout_mark_unpaid(text,text,text) from public,anon,authenticated;
grant execute on function public.asaas_public_begin(uuid,text,int,text),
 public.asaas_checkout_mark_unpaid(text,text,text) to service_role;
commit;
