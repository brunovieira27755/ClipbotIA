-- PJ is a separate seller and uses new immutable quotes. PF is preserved.
begin;
create table public.rabbit_seller_company_public (
 id smallint primary key check (id=1),
 legal_name text not null check (char_length(legal_name) between 2 and 180),
 cnpj text not null check (cnpj ~ '^[0-9]{14}$'),
 public_address text not null check (char_length(public_address) between 8 and 220),
 merchant_handle text not null check (merchant_handle ~ '^[a-z0-9][a-z0-9-]{2,63}$'),
 authorized_at timestamptz not null
);
alter table public.rabbit_seller_company_public enable row level security;
revoke all on public.rabbit_seller_company_public from public, anon, authenticated;
grant select,insert,update on public.rabbit_seller_company_public to service_role;

alter table public.infinitepay_oneoff_orders
 drop constraint infinitepay_oneoff_orders_versioned_package,
 add constraint infinitepay_oneoff_orders_versioned_package check(
  case when terms_version in ('rabbit-avulso-pf-v2-cabral30-bonus','rabbit-avulso-pj-v1-cabral30-bonus') then
   (offer='essencial' and amount_cents=10000 and minutes=533) or
   (offer='creator' and amount_cents=15000 and minutes=1060)
  when terms_version='rabbit-avulso-pf-v2-cabral30' then
   (offer='essencial' and amount_cents=7000 and minutes=410) or
   (offer='creator' and amount_cents=10500 and minutes=815)
  when terms_version in ('rabbit-avulso-pf-v2','rabbit-avulso-pj-v1') then
   (offer='essencial' and amount_cents=10000 and minutes=410) or
   (offer='creator' and amount_cents=15000 and minutes=815)
  else
   (offer='essencial' and amount_cents=10000 and minutes=820) or
   (offer='creator' and amount_cents=15000 and minutes=1630)
  end
 );
create or replace function public.infinitepay_oneoff_reserve(p_user uuid,p_offer text,p_handle text,p_terms_version text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare o public.infinitepay_oneoff_orders%rowtype; slot_n integer; credit_days_n integer; at_lock timestamptz;
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized'; end if;
 if p_user is null or p_offer is null or p_offer not in ('essencial','creator')
   or p_handle is null or p_handle !~ '^[a-z0-9][a-z0-9-]{2,63}$'
 then raise exception 'invalid one-off offer'; end if;
 perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended('rabbit-infinite-oneoff-launch-v1',0));
 at_lock := pg_catalog.clock_timestamp();
 -- Same lock as claim_issue. Once a claim wins, even an unknown provider
 -- outcome survives expiry pending reconciliation.
 update public.infinitepay_oneoff_orders set state='expired_unissued'
  where state='reserved' and valid_until<=at_lock;
 select * into o from public.infinitepay_oneoff_orders
  where user_id=p_user and state<>'expired_unissued';
 if found then
  if o.offer is distinct from p_offer or o.handle is distinct from p_handle
    or o.terms_version is distinct from p_terms_version
  then return jsonb_build_object('conflict',true); end if;
  return to_jsonb(o);
 end if;
 select t.credit_days into credit_days_n from public.infinitepay_oneoff_terms t where t.version=p_terms_version;
 if not found then return jsonb_build_object('terms_unavailable',true); end if;
 select s into slot_n from pg_catalog.generate_series(1,20) s where not exists
   (select 1 from public.infinitepay_oneoff_orders os
    where os.slot=s and os.state<>'expired_unissued') order by s limit 1;
 if slot_n is null then
  if (select count(*) from public.infinitepay_oneoff_orders where state='settled')=20
  then return jsonb_build_object('sold_out',true); end if;
  return jsonb_build_object('capacity_held',true);
 end if;
 insert into public.infinitepay_oneoff_orders(user_id,slot,offer,amount_cents,minutes,handle,
  order_ref,created_at,valid_until,terms_version,credit_days)
 values(p_user,slot_n,p_offer,(case p_offer when 'essencial' then 10000 else 15000 end)
   * (case when p_terms_version='rabbit-avulso-pf-v2-cabral30' then 70 else 100 end) / 100,
  case when p_terms_version in ('rabbit-avulso-pf-v2-cabral30-bonus','rabbit-avulso-pj-v1-cabral30-bonus')
   then case p_offer when 'essencial' then 533 else 1060 end
   else (case p_offer when 'essencial' then 820 else 1630 end)
   / (case when p_terms_version in ('rabbit-avulso-pf-v2','rabbit-avulso-pf-v2-cabral30','rabbit-avulso-pj-v1') then 2 else 1 end) end,p_handle,
  'rabbit-infinite-oneoff-'||pg_catalog.replace(pg_catalog.gen_random_uuid()::text,'-',''),at_lock,at_lock+interval '40 minutes',p_terms_version,credit_days_n)
 returning * into o;
 return to_jsonb(o);
end $$;

create or replace function public.rabbit_partner_reserve(p_user uuid,p_offer text,p_handle text,p_terms_version text,p_coupon text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare existing_id uuid; existing_code text; existing_version text; res jsonb;
 promo boolean:=p_coupon='CABRAL30' and p_terms_version in ('rabbit-avulso-pf-v2-cabral30','rabbit-avulso-pf-v2-cabral30-bonus','rabbit-avulso-pj-v1-cabral30-bonus');
 partner uuid;
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized' using errcode='42501'; end if;
 perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended('rabbit-infinite-oneoff-launch-v1',0));
 -- Expired never-issued reservations do not count as history or attribution.
 select o.id,a.code,o.terms_version into existing_id,existing_code,existing_version
 from public.infinitepay_oneoff_orders o
 left join public.rabbit_partner_order_attribution a on a.order_id=o.id
 where o.user_id=p_user and o.state<>'expired_unissued'
   and (o.state<>'reserved' or o.valid_until>pg_catalog.clock_timestamp());
 if existing_id is not null then
   if promo and existing_version=p_terms_version and existing_code is null
      then null;
   elsif p_coupon is distinct from existing_code then return jsonb_build_object('coupon_conflict',true);
   end if;
 else
   select c.partner_id into partner from public.rabbit_partner_coupons c
   where c.code=p_coupon and c.active for share;
   if (partner is null and not promo) or partner=p_user then
     return jsonb_build_object('coupon_invalid',true);
   end if;
 end if;
 res:=public.infinitepay_oneoff_reserve(p_user,p_offer,p_handle,p_terms_version);
 if res ? 'id' and (res->>'id')::uuid is distinct from existing_id and partner is not null then
   insert into public.rabbit_partner_order_attribution(order_id,code)
   values((res->>'id')::uuid,p_coupon);
 end if;
 return res;
end $$;



insert into public.infinitepay_oneoff_terms(version,credit_days,terms_text,post_expiry_text)
select case when version='rabbit-avulso-pf-v2' then 'rabbit-avulso-pj-v1' else 'rabbit-avulso-pj-v1-cabral30-bonus' end,0,
 terms_text || E'\nOs novos pedidos registrados sob estas condições são emitidos pela conta CNPJ do vendedor identificado na página Ajuda → Dados do vendedor.',
 post_expiry_text
from public.infinitepay_oneoff_terms
where version in ('rabbit-avulso-pf-v2','rabbit-avulso-pf-v2-cabral30-bonus') and credit_days=0
on conflict(version) do nothing;
commit;
