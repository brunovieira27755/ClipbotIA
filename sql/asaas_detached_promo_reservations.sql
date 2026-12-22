-- Staged, not a release. The only new RPC reserves a promotion slot; it
-- neither calls Asaas nor grants minutes. Fulfillment is a separate migration.
begin;
create table public.asaas_detached_promo_orders (
 id uuid primary key default gen_random_uuid(),
 user_id uuid not null,
 offer_code text not null,
 amount_cents integer not null,
 granted_minutes integer not null,
 slot smallint not null check (slot between 1 and 20),
 external_ref text not null unique,
 checkout_id text unique,
 payment_id text unique,
 fulfilled_at timestamptz,
 state text not null default 'reserved' check (state in ('reserved','fulfilled','verified_void')),
 created_at timestamptz not null default now(),
 constraint asaas_detached_promo_proof_check check
  (state<>'fulfilled' or (checkout_id is not null and payment_id is not null and fulfilled_at is not null)),
 constraint asaas_detached_promo_offer_check check
  ((offer_code='essencial' and amount_cents=10000 and granted_minutes=820) or
   (offer_code='creator' and amount_cents=15000 and granted_minutes=1630)),
 constraint asaas_detached_promo_ref_check
  check (external_ref ~ '^rabbit-asaas-oneoff-[a-f0-9]{32}$')
);
alter table public.asaas_detached_promo_orders enable row level security;
create unique index asaas_detached_promo_one_ticket_per_user
 on public.asaas_detached_promo_orders(user_id) where state<>'verified_void';
create unique index asaas_detached_promo_slot_once
 on public.asaas_detached_promo_orders(slot) where state<>'verified_void';
revoke all on public.asaas_detached_promo_orders from public,anon,authenticated,service_role;
-- Only RPCs may mutate the order; a later reconciler may read sealed orders.
grant select on public.asaas_detached_promo_orders to service_role;

create function public.asaas_detached_promo_reserve(p_user uuid,p_offer text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare o public.asaas_detached_promo_orders%rowtype; next_slot smallint;
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized'; end if;
 if p_user is null or p_offer is null or p_offer not in ('essencial','creator')
 then raise exception 'invalid one-off offer'; end if;
 -- Same lock for both tiers. A lost provider response never frees a slot.
 perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended('rabbit-asaas-oneoff-launch-v1',0));
 select * into o from public.asaas_detached_promo_orders
 where user_id=p_user and state<>'verified_void';
 if found then
   if o.offer_code is distinct from p_offer then return jsonb_build_object('conflict',true); end if;
   return to_jsonb(o);
 end if;
 select s::smallint into next_slot from pg_catalog.generate_series(1,20) s
 where not exists(select 1 from public.asaas_detached_promo_orders where slot=s and state<>'verified_void')
 order by s limit 1;
 if next_slot is null then return jsonb_build_object('sold_out',true); end if;
 insert into public.asaas_detached_promo_orders(user_id,offer_code,amount_cents,granted_minutes,slot,external_ref)
 values(p_user,p_offer,case p_offer when 'essencial' then 10000 else 15000 end,
        case p_offer when 'essencial' then 820 else 1630 end,next_slot,
        'rabbit-asaas-oneoff-'||pg_catalog.replace(pg_catalog.gen_random_uuid()::text,'-',''))
 returning * into o;
 return to_jsonb(o);
end $$;
revoke execute on function public.asaas_detached_promo_reserve(uuid,text) from public,anon,authenticated;
grant execute on function public.asaas_detached_promo_reserve(uuid,text) to service_role;
commit;
