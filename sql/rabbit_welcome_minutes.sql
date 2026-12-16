-- Non-purchase credits for newly authenticated accounts. No order or price change.
begin;
set local lock_timeout = '5s';

create table rabbit_oneoff_private.welcome_launch (
  singleton boolean primary key check (singleton),
  starts_at timestamptz not null
);
insert into rabbit_oneoff_private.welcome_launch values (true,statement_timestamp());
-- Include accounts created beforehand only when they had never signed in.
create table rabbit_oneoff_private.welcome_unstarted (
  user_id uuid primary key references auth.users(id) on delete cascade
);
insert into rabbit_oneoff_private.welcome_unstarted(user_id)
select id from auth.users where last_sign_in_at is null and is_anonymous is false;

create table rabbit_oneoff_private.welcome_credits (
  user_id uuid primary key references auth.users(id) on delete cascade,
  granted_at timestamptz not null default clock_timestamp(),
  remaining numeric(4,2) not null default 10 check (remaining between 0 and 10)
);
create table rabbit_oneoff_private.welcome_job_debits (
  job_id uuid primary key references public.edit_jobs(id) on delete restrict,
  user_id uuid not null references rabbit_oneoff_private.welcome_credits(user_id) on delete cascade,
  minutes numeric(4,2) not null check (minutes>0 and minutes<=10),
  total numeric(6,2) not null check (total>=minutes and total<=1630),
  state text not null default 'reserved' check (state in ('reserved','consumed','returned'))
);
alter table rabbit_oneoff_private.welcome_launch enable row level security;
alter table rabbit_oneoff_private.welcome_unstarted enable row level security;
alter table rabbit_oneoff_private.welcome_credits enable row level security;
alter table rabbit_oneoff_private.welcome_job_debits enable row level security;
revoke all on rabbit_oneoff_private.welcome_launch, rabbit_oneoff_private.welcome_unstarted,
 rabbit_oneoff_private.welcome_credits,
 rabbit_oneoff_private.welcome_job_debits from public,anon,authenticated,service_role;

-- Called with the server-verified user ID only. Prior logins are excluded.
create function public.rabbit_claim_welcome_minutes(p_user uuid,p_issue boolean) returns numeric
language plpgsql security definer set search_path='' as $$
declare amount numeric;
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized' using errcode='42501'; end if;
 select remaining into amount from rabbit_oneoff_private.welcome_credits where user_id=p_user;
 if found then return amount; end if;
 if p_issue is not true then return null; end if;
 insert into rabbit_oneoff_private.welcome_credits(user_id)
 select u.id from auth.users u cross join rabbit_oneoff_private.welcome_launch rollout
 where u.id=p_user and rollout.singleton
 and (u.created_at>=rollout.starts_at or exists(
   select 1 from rabbit_oneoff_private.welcome_unstarted s where s.user_id=p_user))
 and u.last_sign_in_at>=rollout.starts_at and u.email_confirmed_at is not null and u.is_anonymous is false
 on conflict(user_id) do nothing;
 select remaining into amount from rabbit_oneoff_private.welcome_credits where user_id=p_user;
 return amount;
end $$;
revoke all on function public.rabbit_claim_welcome_minutes(uuid,boolean) from public,anon,authenticated,service_role;
grant execute on function public.rabbit_claim_welcome_minutes(uuid,boolean) to service_role;

-- Extend only the entitlement predicate used by the existing owner/draft upload policies.
create or replace function rabbit_oneoff_private.own_active_credit()
returns boolean language sql stable security definer set search_path='' as $$
 select exists(select 1 from public.infinitepay_studio_rollout where singleton and enabled)
    and (exists(select 1 from public.infinitepay_oneoff_credit_lots l
      where l.user_id=auth.uid() and l.suspended_at is null and (l.expires_at is null or l.expires_at>statement_timestamp()) and l.remaining_minutes>0)
    or exists(select 1 from rabbit_oneoff_private.welcome_credits c where c.user_id=auth.uid() and c.remaining>0));
$$;

create function rabbit_oneoff_private.trial_only_job(p_job uuid,p_user uuid)
returns boolean language sql stable set search_path='' as $$
 select exists(select 1 from rabbit_oneoff_private.welcome_job_debits d where d.job_id=p_job and d.user_id=p_user
 and d.state='reserved' and d.minutes=d.total);
$$;

create function rabbit_oneoff_private.finalize_welcome_job()
returns trigger language plpgsql security definer set search_path='' as $$
declare d rabbit_oneoff_private.welcome_job_debits%rowtype;
begin
 if new.status not in ('failed','cancelled','completed') or new.status is not distinct from old.status
 then return new; end if;
 select * into d from rabbit_oneoff_private.welcome_job_debits where job_id=new.id and user_id=new.user_id for update;
 if not found or d.state<>'reserved' then return new; end if;
 if new.status in ('failed','cancelled') then
  update rabbit_oneoff_private.welcome_credits set remaining=remaining+d.minutes where user_id=d.user_id;
 end if;
 update rabbit_oneoff_private.welcome_job_debits
 set state=case when new.status='completed' then 'consumed' else 'returned' end where job_id=d.job_id;
 return new;
end $$;
revoke all on function rabbit_oneoff_private.trial_only_job(uuid,uuid),
 rabbit_oneoff_private.finalize_welcome_job() from public,anon,authenticated,service_role;
create trigger welcome_settle_terminal after update of status on public.edit_jobs
 for each row execute function rabbit_oneoff_private.finalize_welcome_job();

create or replace function public.reserve_studio_job_funding(p_job_id uuid,p_minutes numeric)
returns jsonb language plpgsql security definer set search_path='' as $$
declare j public.edit_jobs%rowtype; d rabbit_oneoff_private.welcome_job_debits%rowtype;
 grant_left numeric; trial_part numeric; paid_result jsonb;
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized' using errcode='42501'; end if;
 if p_minutes is null or not (p_minutes>0 and p_minutes<=1630) or scale(p_minutes)>2
 then return jsonb_build_object('status','invalid_minutes'); end if;
 select * into strict j from public.edit_jobs where id=p_job_id for update;
 select * into d from rabbit_oneoff_private.welcome_job_debits where job_id=j.id;
 if found then
  if d.total<>p_minutes then return jsonb_build_object('status','conflict'); end if;
  return jsonb_build_object('status',d.state,'replayed',true);
 end if;
 if exists(select 1 from public.infinitepay_oneoff_job_debits where job_id=j.id) then
  return public.infinitepay_oneoff_debit_job(p_job_id,p_minutes);
 end if;
 if exists(select 1 from public.subscriptions s where s.user_id=j.user_id and s.status='active' and s.period_end>now())
 or not exists(select 1 from public.infinitepay_studio_rollout where singleton and enabled)
 then return public.reserve_job_minutes(p_job_id,p_minutes); end if;
 if j.status<>'claimed' or j.unlimited_minutes is true or coalesce(j.reserved_minutes,0)<>0
 then return jsonb_build_object('status','not_eligible'); end if;
 -- Same lock and lock ordering as existing paid reservations/refunds.
 perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended('rabbit-topup-wallet:'||j.user_id::text,0));
 select remaining into grant_left from rabbit_oneoff_private.welcome_credits where user_id=j.user_id for update;
 if coalesce(grant_left,0)=0 then return public.infinitepay_oneoff_debit_job(p_job_id,p_minutes); end if;
 trial_part:=least(p_minutes,grant_left);
 if trial_part<p_minutes then
   paid_result:=public.infinitepay_oneoff_debit_job(p_job_id,p_minutes-trial_part);
   if paid_result->>'status' is distinct from 'reserved' then return paid_result; end if;
 else
   update public.edit_jobs set status='processing',started_at=now(),progress=5 where id=j.id;
 end if;
 insert into rabbit_oneoff_private.welcome_job_debits(job_id,user_id,minutes,total)
 values(j.id,j.user_id,trial_part,p_minutes);
 update rabbit_oneoff_private.welcome_credits set remaining=remaining-trial_part where user_id=j.user_id;
 return jsonb_build_object('status','reserved','replayed',false);
end $$;

CREATE OR REPLACE FUNCTION public.studio_resume_plan(p_job uuid)
 RETURNS boolean
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO ''
AS $function$
begin
  if auth.role() is distinct from 'service_role' then raise exception 'not authorized'; end if;
  update public.edit_jobs j set status='processing' where id=p_job and status='claimed'
    and exists(select 1 from public.studio_edit_plans p where p.job_id=j.id and p.user_id=j.user_id and p.approved is not null)
    and (((j.unlimited_minutes or j.reserved_minutes>0)
           and exists(select 1 from public.subscriptions s where s.user_id=j.user_id and s.status='active'
                      and s.period_end>now() and (not j.unlimited_minutes or s.plan_code='studio')))
         or rabbit_oneoff_private.trial_only_job(j.id,j.user_id)
         or exists(select 1 from public.infinitepay_oneoff_job_debits d
            join public.infinitepay_oneoff_credit_lots l on l.order_id=d.order_id
            where d.job_id=j.id and d.state='reserved' and l.user_id=j.user_id
             and (l.expires_at is null or l.expires_at>clock_timestamp()) and l.suspended_at is null));
  return found;
end $function$
;

CREATE OR REPLACE FUNCTION public.complete_editorial_job(p_job_id uuid, p_outputs jsonb)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO ''
AS $function$
declare j public.edit_jobs%rowtype;
declare item jsonb;
declare n integer := 0;
declare seconds numeric;
declare object_path text;
declare reviewed jsonb;
declare entry jsonb;
declare has_trim boolean;
begin
  if auth.role() is distinct from 'service_role' then
    raise exception 'not authorized' using errcode='42501';
  end if;
  select * into j from public.edit_jobs where id=p_job_id for update;
  if not found then return jsonb_build_object('status','not_found'); end if;
  if j.status = 'completed' then return jsonb_build_object('status','completed'); end if;
  if j.status <> 'processing' or (not j.unlimited_minutes and coalesce(j.reserved_minutes,0) <= 0
      and not rabbit_oneoff_private.trial_only_job(j.id,j.user_id)
      and not exists(select 1 from public.infinitepay_oneoff_job_debits d
        join public.infinitepay_oneoff_credit_lots l on l.order_id=d.order_id
        where d.job_id=j.id and d.state='reserved' and l.user_id=j.user_id and l.suspended_at is null)) then
    return jsonb_build_object('status','not_active');
  end if;
  if jsonb_typeof(p_outputs) is distinct from 'array' then
    raise exception 'invalid outputs';
  end if;
  if jsonb_array_length(p_outputs) < 1 or jsonb_array_length(p_outputs) > least(10,j.requested_clips) then
    raise exception 'invalid output count';
  end if;
  perform 1 from public.projects
    where id=j.project_id and user_id=j.user_id and status='processing' for update;
  if not found then return jsonb_build_object('status','not_active'); end if;
  select approved into reviewed from public.studio_edit_plans
    where job_id=j.id and user_id=j.user_id and approved is not null;
  has_trim := reviewed @> '[{"manual_range":true}]'::jsonb;
  if has_trim and jsonb_array_length(reviewed)<>jsonb_array_length(p_outputs) then
    raise exception 'invalid output count';
  end if;
  for item in select value from jsonb_array_elements(p_outputs) loop
    n := n+1;
    if jsonb_typeof(item->'duration_seconds') is distinct from 'number' then
      raise exception 'invalid output duration';
    end if;
    seconds := (item->>'duration_seconds')::numeric;
    object_path := j.user_id::text||'/'||j.project_id::text||'/'||j.id::text||'/cut_'||n::text||'.mp4';
    if item->>'storage_path' is distinct from object_path then raise exception 'invalid output'; end if;
    entry := reviewed->(n-1);
    if entry->'manual_range'='true'::jsonb then
      if seconds not between 15 and 90 or seconds is distinct from
        ((entry->>'end')::numeric-(entry->>'start')::numeric) then raise exception 'invalid output'; end if;
    elsif seconds < 69.99 or seconds > 90.01 then raise exception 'invalid output';
    end if;
    insert into public.video_outputs(project_id,user_id,job_id,storage_path,duration_seconds,editorial_report)
      values(j.project_id,j.user_id,j.id,object_path,seconds,item->'report');
  end loop;
  update public.edit_jobs set status='completed',progress=100,finished_at=now() where id=j.id;
  update public.projects set status='completed',updated_at=now() where id=j.project_id and user_id=j.user_id;
  return jsonb_build_object('status','completed');
end;
$function$
;
commit;
