-- Preserve all historical records and immutable amounts. New checkouts
-- carry an explicit idempotency key; the legacy reservation path remains isolated.
begin;
alter table public.infinitepay_oneoff_orders
 add column checkout_attempt uuid,
 add column checkout_coupon text,
 alter column slot drop not null,
 add constraint infinitepay_topup_slot_scope check (
   (checkout_attempt is null and slot is not null and checkout_coupon is null)
   or (checkout_attempt is not null and slot is null and
       (checkout_coupon is null or checkout_coupon ~ '^[A-Z0-9][A-Z0-9_-]{2,23}$'))
 );
drop index public.infinitepay_oneoff_active_user;
create unique index infinitepay_oneoff_active_user on public.infinitepay_oneoff_orders(user_id)
 where checkout_attempt is null and state<>'expired_unissued';
create unique index infinitepay_topup_attempt on public.infinitepay_oneoff_orders(user_id,checkout_attempt)
 where checkout_attempt is not null;
create index infinitepay_topup_open on public.infinitepay_oneoff_orders(user_id,handle,state)
 where state in ('reserved','pending','issuing');
alter table public.infinitepay_oneoff_credit_lots drop constraint infinitepay_oneoff_credit_lots_user_id_key;
create index infinitepay_topup_lots_user on public.infinitepay_oneoff_credit_lots(user_id,order_id);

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
  where user_id=p_user and checkout_attempt is null and state<>'expired_unissued';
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
  if (select count(*) from public.infinitepay_oneoff_orders where state='settled' and checkout_attempt is null)=20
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
 where o.user_id=p_user and o.checkout_attempt is null and o.state<>'expired_unissued'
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




create function public.rabbit_repeat_topup_reserve(p_user uuid,p_offer text,p_handle text,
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
 if exists(select 1 from public.infinitepay_oneoff_orders x
     where x.user_id=p_user and x.state in ('reserved','pending','issuing')
       and (x.handle=p_handle or x.checkout_attempt is not null or x.state<>'issuing' or x.link_url is not null or x.valid_until>n))
 then return jsonb_build_object('active_purchase',true); end if;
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

create table public.infinitepay_topup_debit_parts (
 job_id uuid not null references public.infinitepay_oneoff_job_debits(job_id),
 order_id uuid not null references public.infinitepay_oneoff_credit_lots(order_id),
 minutes numeric(8,2) not null check(minutes>0 and minutes<=1630),
 primary key(job_id,order_id)
);
alter table public.infinitepay_topup_debit_parts enable row level security;
revoke all on public.infinitepay_topup_debit_parts from public,anon,authenticated,service_role;

create or replace function public.infinitepay_studio_balance(p_user uuid)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare result jsonb;
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized' using errcode='42501'; end if;
 if not exists(select 1 from public.infinitepay_studio_rollout where singleton and enabled) then return null; end if;
 select jsonb_build_object('minutes',sum(l.remaining_minutes),
   'expires_at',case when bool_or(l.expires_at is null) then null else max(l.expires_at) end,
   'offer',(array_agg(o.offer order by o.confirmed_at desc,o.id desc))[1])
 into result from public.infinitepay_oneoff_credit_lots l
 join public.infinitepay_oneoff_orders o on o.id=l.order_id and o.user_id=l.user_id
 where l.user_id=p_user and l.suspended_at is null
   and (l.expires_at is null or l.expires_at>statement_timestamp())
 having count(*)>0;
 return result;
end $$;

create or replace function public.infinitepay_oneoff_debit_job(p_job uuid,p_minutes numeric)
returns jsonb language plpgsql security definer set search_path='' as $$
declare j public.edit_jobs%rowtype; d public.infinitepay_oneoff_job_debits%rowtype;
 l public.infinitepay_oneoff_credit_lots%rowtype;
 outstanding numeric:=p_minutes; take numeric; available numeric; first_id uuid;
 n timestamptz;
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized' using errcode='42501'; end if;
 if p_minutes is null or not (p_minutes>0 and p_minutes<=1630) or pg_catalog.scale(p_minutes)>2
 then return jsonb_build_object('status','invalid_minutes'); end if;
 select * into j from public.edit_jobs where id=p_job for update;
 if not found then return jsonb_build_object('status','not_found'); end if;
 select * into d from public.infinitepay_oneoff_job_debits where job_id=j.id;
 if found then
  if d.minutes<>p_minutes then return jsonb_build_object('status','conflict'); end if;
  return jsonb_build_object('status',d.state,'replayed',true);
 end if;
 if j.status<>'claimed' or j.unlimited_minutes is true or coalesce(j.reserved_minutes,0)<>0
 then return jsonb_build_object('status','not_eligible'); end if;
 perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended('rabbit-topup-wallet:'||j.user_id::text,0));
 n:=pg_catalog.clock_timestamp();
 select sum(x.remaining_minutes) into available from (
   select l2.remaining_minutes from public.infinitepay_oneoff_credit_lots l2
    where l2.user_id=j.user_id and l2.suspended_at is null and (l2.expires_at is null or l2.expires_at>n)
    order by l2.order_id for update
 ) x;
 if available is null then return jsonb_build_object('status','no_active_lot'); end if;
 if available<p_minutes then return jsonb_build_object('status','insufficient'); end if;
 for l in select l2.* from public.infinitepay_oneoff_credit_lots l2
   join public.infinitepay_oneoff_orders o on o.id=l2.order_id
   where l2.user_id=j.user_id and l2.remaining_minutes>0
     and l2.suspended_at is null and (l2.expires_at is null or l2.expires_at>n)
   order by l2.expires_at nulls last,o.confirmed_at,o.id
 loop
  exit when outstanding<=0;
  take:=least(l.remaining_minutes,outstanding);
  if first_id is null then
   first_id:=l.order_id;
   insert into public.infinitepay_oneoff_job_debits(job_id,order_id,minutes) values(j.id,first_id,p_minutes);
  end if;
  update public.infinitepay_oneoff_credit_lots set remaining_minutes=remaining_minutes-take where order_id=l.order_id;
  insert into public.infinitepay_topup_debit_parts(job_id,order_id,minutes) values(j.id,l.order_id,take);
  outstanding:=outstanding-take;
 end loop;
 if outstanding<>0 then raise exception 'topup funding allocation mismatch'; end if;
 update public.edit_jobs set status='processing',started_at=now(),progress=5 where id=j.id;
 return jsonb_build_object('status','reserved','replayed',false);
end $$;

create or replace function public.infinitepay_oneoff_finalize_job_debit(p_job uuid)
returns jsonb language plpgsql security definer set search_path='' as $$
declare j public.edit_jobs%rowtype; d public.infinitepay_oneoff_job_debits%rowtype; next_state text;
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized' using errcode='42501'; end if;
 select * into j from public.edit_jobs where id=p_job for update;
 if not found then return jsonb_build_object('status','not_found'); end if;
 select * into d from public.infinitepay_oneoff_job_debits where job_id=j.id;
 if not found then return jsonb_build_object('status','not_found'); end if;
 if d.state<>'reserved' then return jsonb_build_object('status',d.state,'replayed',true); end if;
 if j.status='completed' then next_state:='consumed';
 elsif j.status in ('failed','cancelled') then
  perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended('rabbit-topup-wallet:'||j.user_id::text,0));
  update public.infinitepay_oneoff_credit_lots l set remaining_minutes=l.remaining_minutes+p.minutes
   from public.infinitepay_topup_debit_parts p where p.job_id=j.id and l.order_id=p.order_id and l.user_id=j.user_id;
  if not found then
   -- Pre-migration jobs were funded by exactly one lot.
   update public.infinitepay_oneoff_credit_lots set remaining_minutes=remaining_minutes+d.minutes
    where order_id=d.order_id and user_id=j.user_id;
   if not found then raise exception 'debit does not belong to this job'; end if;
  end if;
  next_state:='returned';
 else return jsonb_build_object('status','unresolved');
 end if;
 update public.infinitepay_oneoff_job_debits set state=next_state,finalized_at=clock_timestamp() where job_id=j.id;
 return jsonb_build_object('status',next_state,'replayed',false);
end $$;

-- Existing RPCs already check the primary funding lot. Extend that check
-- at the same transaction boundary to cover all component lots.
create function rabbit_oneoff_private.guard_split_topup()
returns trigger language plpgsql security definer set search_path='' as $$
begin
 if new.status is distinct from old.status and new.status in ('processing','completed')
  and exists(select 1 from public.infinitepay_topup_debit_parts p
     join public.infinitepay_oneoff_credit_lots l on l.order_id=p.order_id
     where p.job_id=new.id and (l.user_id<>new.user_id or l.suspended_at is not null
        or (new.status='processing' and l.expires_at is not null and l.expires_at<=clock_timestamp())))
 then raise exception 'one-off funding is not active' using errcode='23514'; end if;
 return new;
end $$;
revoke all on function rabbit_oneoff_private.guard_split_topup() from public,anon,authenticated,service_role;
create trigger oneoff_guard_split_topup before update of status on public.edit_jobs
 for each row execute function rabbit_oneoff_private.guard_split_topup();
commit;
