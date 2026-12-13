-- Additive; does not enable sales, grant Studio access, or modify order prices.
begin;
create table public.rabbit_partner_coupons (
 code text primary key check (code ~ '^[A-Z0-9][A-Z0-9_-]{2,23}$'),
 partner_id uuid not null references auth.users(id) on delete restrict,
 active boolean not null default true
);
create index rabbit_partner_coupons_partner on public.rabbit_partner_coupons(partner_id);
create table public.rabbit_partner_order_attribution (
 order_id uuid primary key references public.infinitepay_oneoff_orders(id),
 code text not null references public.rabbit_partner_coupons(code)
);
create index rabbit_partner_attribution_code on public.rabbit_partner_order_attribution(code);
alter table public.rabbit_partner_coupons enable row level security;
alter table public.rabbit_partner_order_attribution enable row level security;
revoke all on public.rabbit_partner_coupons,public.rabbit_partner_order_attribution
 from public,anon,authenticated,service_role;

-- Management only through the owner-checked API. Codes cannot be reassigned.
create function public.rabbit_partner_manage(p_code text,p_email text,p_active boolean)
returns jsonb language plpgsql security definer set search_path='' as $$
declare partner uuid;
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized' using errcode='42501'; end if;
 if p_code is null or p_code !~ '^[A-Z0-9][A-Z0-9_-]{2,23}$' then return jsonb_build_object('result','invalid'); end if;
 if p_email is not null and p_active is null then
   select case when count(*)=1 then (array_agg(id))[1] end into partner
   from auth.users where lower(email)=p_email and email_confirmed_at is not null;
   if partner is null then return jsonb_build_object('result','account_missing'); end if;
   insert into public.rabbit_partner_coupons(code,partner_id) values(p_code,partner)
   on conflict do nothing;
   if not found then return jsonb_build_object('result','exists'); end if;
 elsif p_email is null and p_active is not null then
   update public.rabbit_partner_coupons set active=p_active where code=p_code;
   if not found then return jsonb_build_object('result','missing'); end if;
 else
   return jsonb_build_object('result','invalid');
 end if;
 return jsonb_build_object('result','saved');
end $$;

-- Same campaign lock as reserve/claim. Stamp once, inside the reservation
-- transaction, before provider issuance; never backfill existing orders.
create function public.rabbit_partner_reserve(p_user uuid,p_offer text,p_handle text,p_terms_version text,p_coupon text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare existing_id uuid; existing_code text; res jsonb;
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized' using errcode='42501'; end if;
 perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended('rabbit-infinite-oneoff-launch-v1',0));
 -- Expired never-issued reservations do not count as history or attribution.
 select o.id,a.code into existing_id,existing_code
 from public.infinitepay_oneoff_orders o
 left join public.rabbit_partner_order_attribution a on a.order_id=o.id
 where o.user_id=p_user and o.state<>'expired_unissued'
   and (o.state<>'reserved' or o.valid_until>pg_catalog.clock_timestamp());
 if existing_id is not null and p_coupon is distinct from existing_code then
   return jsonb_build_object('coupon_conflict',true);
 end if;
 if existing_id is null then
   perform 1 from public.rabbit_partner_coupons c
   where c.code=p_coupon and c.active and c.partner_id<>p_user for share;
   if not found then return jsonb_build_object('coupon_invalid',true); end if;
 end if;
 res:=public.infinitepay_oneoff_reserve(p_user,p_offer,p_handle,p_terms_version);
 if res ? 'id' and (res->>'id')::uuid is distinct from existing_id then
   perform 1 from public.rabbit_partner_coupons c
   where c.code=p_coupon and c.active and c.partner_id<>p_user for share;
   if not found then raise exception 'coupon no longer active'; end if;
   insert into public.rabbit_partner_order_attribution(order_id,code)
   values((res->>'id')::uuid,p_coupon);
 end if;
 return res;
end $$;

-- Only sanitized rows: no buyer identifiers, contact data, provider
-- references, payment links or timestamps smaller than a calendar day.
create function public.rabbit_partner_report(p_partner uuid,p_admin boolean)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare coupons jsonb; purchases jsonb;
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized' using errcode='42501'; end if;
 if p_partner is null or p_admin is null then return null; end if;
 select coalesce(jsonb_agg(to_jsonb(grouped) order by grouped.code),'[]'::jsonb)
 into coupons from (
   select c.code,c.active,
     count(distinct o.user_id) filter(where o.state='settled') as buyers,
     count(*) filter(where o.state='settled') as paid,
     count(*) filter(where o.state='pending') as pending,
     coalesce(sum(o.amount_cents) filter(where o.state='settled'),0) as gross_cents
   from public.rabbit_partner_coupons c
   left join public.rabbit_partner_order_attribution a on a.code=c.code
   left join public.infinitepay_oneoff_orders o on o.id=a.order_id
   where p_admin or c.partner_id=p_partner
   group by c.code,c.active
 ) grouped;
 if not p_admin and coupons='[]'::jsonb then return null; end if;
 select coalesce(jsonb_agg(jsonb_build_object(
   'code',a.code,'package',o.offer,'amount_cents',o.amount_cents,
   'state',o.state,'day',((coalesce(o.confirmed_at,o.created_at) at time zone 'America/Sao_Paulo')::date)
 ) order by coalesce(o.confirmed_at,o.created_at) desc,o.id),'[]'::jsonb)
 into purchases from public.infinitepay_oneoff_orders o
 join public.rabbit_partner_order_attribution a on a.order_id=o.id
 join public.rabbit_partner_coupons c on c.code=a.code
 where (p_admin or c.partner_id=p_partner) and o.state in ('pending','settled');
 return jsonb_build_object('coupons',coupons,'purchases',purchases);
end $$;
revoke all on function public.rabbit_partner_manage(text,text,boolean),public.rabbit_partner_reserve(uuid,text,text,text,text),
 public.rabbit_partner_report(uuid,boolean) from public,anon,authenticated,service_role;
grant execute on function public.rabbit_partner_manage(text,text,boolean),public.rabbit_partner_reserve(uuid,text,text,text,text),
 public.rabbit_partner_report(uuid,boolean) to service_role;
commit;
