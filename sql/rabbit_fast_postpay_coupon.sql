-- Keep the paid quote immutable. An optional redemption augments the same
-- credit lot and preserves the partner report without another payment.
begin;
create table public.rabbit_fast_checkout_coupons (
 order_id uuid primary key references public.infinitepay_oneoff_orders(id),
 code text check (code ~ '^[A-Z0-9][A-Z0-9_-]{2,23}$'),
 bonus_minutes integer not null default 0 check (bonus_minutes in (0,123,245)),
 redeemed_at timestamptz,
 check ((code is null and redeemed_at is null and bonus_minutes=0)
     or (code is not null and redeemed_at is not null))
);
alter table public.rabbit_fast_checkout_coupons enable row level security;
revoke all on public.rabbit_fast_checkout_coupons from public,anon,authenticated,service_role;

create function public.rabbit_fast_checkout_reserve(p_user uuid,p_offer text,p_handle text,
 p_terms_version text,p_coupon text,p_attempt uuid)
returns jsonb language plpgsql security definer set search_path='' as $$
declare res jsonb;
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized' using errcode='42501'; end if;
 if p_coupon is not null or p_terms_version is distinct from 'rabbit-avulso-pj-v1' then
   return jsonb_build_object('terms_unavailable',true);
 end if;
 res:=public.rabbit_repeat_topup_reserve(p_user,p_offer,p_handle,p_terms_version,null,p_attempt);
 if res ? 'id' then
   insert into public.rabbit_fast_checkout_coupons(order_id) values((res->>'id')::uuid)
   on conflict (order_id) do nothing;
 end if;
 return res;
end $$;

create function public.rabbit_fast_checkout_coupon(p_user uuid,p_ref text,p_code text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare o public.infinitepay_oneoff_orders%rowtype; c public.rabbit_fast_checkout_coupons%rowtype;
 l public.infinitepay_oneoff_credit_lots%rowtype; partner uuid; enabled boolean; bonus integer;
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized' using errcode='42501'; end if;
 select * into o from public.infinitepay_oneoff_orders where order_ref=p_ref and user_id=p_user;
 if not found then return jsonb_build_object('status','not_found'); end if;
 if p_code is null then
   select * into c from public.rabbit_fast_checkout_coupons where order_id=o.id;
   return jsonb_build_object('status',case when o.state='settled' then 'paid' else 'pending' end,
      'eligible',c.order_id is not null and c.redeemed_at is null and o.state='settled'
       and exists(select 1 from public.infinitepay_oneoff_credit_lots where order_id=o.id and suspended_at is null),
      'bonus_minutes',coalesce(c.bonus_minutes,0));
 end if;
 if p_code !~ '^[A-Z0-9][A-Z0-9_-]{2,23}$' then return jsonb_build_object('status','invalid'); end if;
 perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended('rabbit-topup-wallet:'||p_user::text,0));
 select * into o from public.infinitepay_oneoff_orders where id=o.id and user_id=p_user for update;
 if not found or o.state<>'settled' then return jsonb_build_object('status','pending'); end if;
 select * into c from public.rabbit_fast_checkout_coupons where order_id=o.id for update;
 if not found then return jsonb_build_object('status','unavailable'); end if;
 if c.redeemed_at is not null then
   if c.code=p_code then return jsonb_build_object('status','applied','bonus_minutes',c.bonus_minutes); end if;
   return jsonb_build_object('status','already_used');
 end if;
 select * into l from public.infinitepay_oneoff_credit_lots where order_id=o.id and user_id=p_user for update;
 if not found or l.suspended_at is not null or l.expires_at is not null or l.starting_minutes<>o.minutes then
   return jsonb_build_object('status','unavailable');
 end if;
 select partner_id,active into partner,enabled from public.rabbit_partner_coupons where code=p_code for share;
 if (partner is null and p_code<>'CABRAL30') or enabled is false or partner=p_user then
   return jsonb_build_object('status','invalid');
 end if;
 bonus:=case when p_code='CABRAL30' then (o.minutes*30+99)/100 else 0 end;
 if partner is not null then
   insert into public.rabbit_partner_order_attribution(order_id,code) values(o.id,p_code);
 end if;
 if bonus>0 then
   update public.infinitepay_oneoff_credit_lots set starting_minutes=starting_minutes+bonus,
     remaining_minutes=remaining_minutes+bonus where order_id=o.id;
 end if;
 update public.rabbit_fast_checkout_coupons set code=p_code,bonus_minutes=bonus,redeemed_at=clock_timestamp() where order_id=o.id;
 return jsonb_build_object('status','applied','bonus_minutes',bonus);
end $$;
revoke all on function public.rabbit_fast_checkout_reserve(uuid,text,text,text,text,uuid),
 public.rabbit_fast_checkout_coupon(uuid,text,text) from public,anon,authenticated,service_role;
grant execute on function public.rabbit_fast_checkout_reserve(uuid,text,text,text,text,uuid),
 public.rabbit_fast_checkout_coupon(uuid,text,text) to service_role;
commit;
