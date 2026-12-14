begin;
create or replace function public.rabbit_repeat_topup_reserve(p_user uuid,p_offer text,p_handle text,
 p_terms_version text,p_coupon text,p_attempt uuid)
returns jsonb language plpgsql security definer set search_path='' as $$
declare
 o public.infinitepay_oneoff_orders%rowtype;
 n timestamptz; partner uuid;
 promo boolean:=coalesce(p_coupon='CABRAL30',false);
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized' using errcode='42501'; end if;
 if p_user is null or p_attempt is null or p_offer is null or p_offer not in ('essencial','creator')
    or p_handle is null or p_handle !~ '^[a-z0-9][a-z0-9-]{2,63}$'
    or p_terms_version is null or p_terms_version not in (
      'rabbit-avulso-pj-v1','rabbit-avulso-pj-v1-cabral30-bonus',
      'rabbit-avulso-pf-v2','rabbit-avulso-pf-v2-cabral30-bonus')
    or promo is distinct from (p_terms_version like '%-cabral30-bonus')
 then return jsonb_build_object('terms_unavailable',true); end if;
 -- Same advisory lock as old reservation and issue claim. Never assume a
 -- timed-out request to the provider failed or repurpose its order reference.
 perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended('rabbit-infinite-oneoff-launch-v1',0));
 n:=pg_catalog.clock_timestamp();
 update public.infinitepay_oneoff_orders set state='expired_unissued'
  where user_id=p_user and state='reserved' and valid_until<=n;
 select * into o from public.infinitepay_oneoff_orders where user_id=p_user and checkout_attempt=p_attempt;
 if found then
  if o.checkout_coupon is distinct from p_coupon or o.offer is distinct from p_offer
     or o.handle is distinct from p_handle or o.terms_version is distinct from p_terms_version
  then return jsonb_build_object('attempt_conflict',true); end if;
  return to_jsonb(o);
 end if;
 -- A different UUID is a separately requested purchase. Do not let
 -- older open, uncertain or expired links block it. All orders and the
 -- transaction-level deduplication remain intact.
 if p_coupon is not null then
  select c.partner_id into partner from public.rabbit_partner_coupons c
    where c.code=p_coupon and c.active for share;
  if (partner is null and not promo) or partner=p_user then
    return jsonb_build_object('coupon_invalid',true);
  end if;
 end if;
 if not exists(select 1 from public.infinitepay_oneoff_terms t where t.version=p_terms_version and t.credit_days=0)
 then return jsonb_build_object('terms_unavailable',true); end if;
 insert into public.infinitepay_oneoff_orders(user_id,offer,amount_cents,minutes,handle,order_ref,
   created_at,valid_until,terms_version,credit_days,checkout_attempt,checkout_coupon)
 values(p_user,p_offer,case p_offer when 'essencial' then 10000 else 15000 end,
   case when promo then case p_offer when 'essencial' then 533 else 1060 end
        else case p_offer when 'essencial' then 410 else 815 end end,
   p_handle,'rabbit-infinite-oneoff-'||pg_catalog.replace(pg_catalog.gen_random_uuid()::text,'-',''),
   n,n+interval '40 minutes',p_terms_version,0,p_attempt,p_coupon)
 returning * into o;
 if partner is not null then
  insert into public.rabbit_partner_order_attribution(order_id,code) values(o.id,p_coupon);
 end if;
 return to_jsonb(o);
end $$;
revoke all on function public.rabbit_repeat_topup_reserve(uuid,text,text,text,text,uuid) from public,anon,authenticated,service_role;
grant execute on function public.rabbit_repeat_topup_reserve(uuid,text,text,text,text,uuid) to service_role;

commit;
