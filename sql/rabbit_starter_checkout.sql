-- Add a PJ-only non-expiring Starter quote without editing any historic order.
-- Apply after rabbit_independent_topup_checkout and rabbit_fast_postpay_coupon.
begin;
set local lock_timeout = '5s';
alter table public.infinitepay_oneoff_orders
 drop constraint infinitepay_oneoff_orders_versioned_package,
 add constraint infinitepay_oneoff_orders_versioned_package check (
  case when offer='starter' then
   terms_version='rabbit-avulso-pj-v1' and amount_cents=3000 and minutes=60
   and credit_days=0 and checkout_attempt is not null and checkout_coupon is null and slot is null
  when terms_version in ('rabbit-avulso-pf-v2-cabral30-bonus','rabbit-avulso-pj-v1-cabral30-bonus') then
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
alter table public.infinitepay_oneoff_credit_lots
 drop constraint infinitepay_oneoff_credit_lots_starting_minutes_check,
 add constraint infinitepay_oneoff_credit_lots_starting_minutes_check
 check(starting_minutes in (60,410,533,815,820,1060,1630));

-- Use a separate service-only RPC, the same database lock, and the existing
-- attempt uniqueness, payment verification and exactly-once credit settlement.
create function public.rabbit_starter_reserve(p_user uuid,p_offer text,p_handle text,
 p_terms_version text,p_attempt uuid)
returns jsonb language plpgsql security definer set search_path='' as $$
declare
 o public.infinitepay_oneoff_orders%rowtype;
 n timestamptz;
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized' using errcode='42501'; end if;
 if p_user is null or p_attempt is null or p_offer is distinct from 'starter'
    or p_handle is null or p_handle !~ '^[a-z0-9][a-z0-9-]{2,63}$'
    or p_terms_version is distinct from 'rabbit-avulso-pj-v1'
 then return jsonb_build_object('terms_unavailable',true); end if;

 perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended('rabbit-infinite-oneoff-launch-v1',0));
 n:=pg_catalog.clock_timestamp();
 update public.infinitepay_oneoff_orders set state='expired_unissued'
  where user_id=p_user and offer='starter' and state='reserved' and valid_until<=n;
 select * into o from public.infinitepay_oneoff_orders where user_id=p_user and checkout_attempt=p_attempt;
 if found then
  if o.offer is distinct from 'starter' or o.checkout_coupon is not null
     or o.handle is distinct from p_handle or o.terms_version is distinct from p_terms_version
  then return jsonb_build_object('attempt_conflict',true); end if;
  return to_jsonb(o);
 end if;
 if not exists(select 1 from public.infinitepay_oneoff_terms t where t.version=p_terms_version and t.credit_days=0)
 then return jsonb_build_object('terms_unavailable',true); end if;

 insert into public.infinitepay_oneoff_orders(user_id,offer,amount_cents,minutes,handle,order_ref,
   created_at,valid_until,terms_version,credit_days,checkout_attempt)
 values(p_user,'starter',3000,60,p_handle,
   'rabbit-infinite-oneoff-'||pg_catalog.replace(pg_catalog.gen_random_uuid()::text,'-',''),
   n,n+interval '40 minutes',p_terms_version,0,p_attempt)
 returning * into o;
 return to_jsonb(o);
end $$;

-- Capability is installed in the same transaction as the Starter constraints.
create function public.rabbit_starter_checkout_ready()
returns boolean language sql stable set search_path='' as $$
 select exists (select 1 from public.infinitepay_oneoff_terms
   where version='rabbit-avulso-pj-v1' and credit_days=0)
$$;
revoke all on function public.rabbit_starter_reserve(uuid,text,text,text,uuid),
 public.rabbit_starter_checkout_ready() from public,anon,authenticated,service_role;
grant execute on function public.rabbit_starter_reserve(uuid,text,text,text,uuid),
 public.rabbit_starter_checkout_ready() to service_role;
commit;
