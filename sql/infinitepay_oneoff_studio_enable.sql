-- Staging migration. Depends on campaign and ledger; flag OFF by default.
begin;
create table public.infinitepay_studio_rollout (
 singleton boolean primary key check(singleton),
 enabled boolean not null
);
alter table public.infinitepay_studio_rollout enable row level security;
revoke all on public.infinitepay_studio_rollout from public,anon,authenticated,service_role;

-- Private policy helper: caller can only learn its own upload eligibility.
create schema if not exists rabbit_oneoff_private;
revoke all on schema rabbit_oneoff_private from public,anon,authenticated,service_role;
grant usage on schema rabbit_oneoff_private to authenticated;
create function rabbit_oneoff_private.own_active_credit()
returns boolean language sql stable security definer set search_path='' as $$
 select exists(select 1 from public.infinitepay_studio_rollout where singleton and enabled)
    and exists(select 1 from public.infinitepay_oneoff_credit_lots l
      where l.user_id=auth.uid() and l.suspended_at is null and (l.expires_at is null or l.expires_at>statement_timestamp()) and l.remaining_minutes>0);
$$;
revoke all on function rabbit_oneoff_private.own_active_credit() from public,anon,authenticated,service_role;
grant execute on function rabbit_oneoff_private.own_active_credit() to authenticated;

-- Additive, exact owned draft object paths; don't change legacy policies.
create policy oneoff_studio_original_insert on storage.objects for insert to authenticated with check (
 bucket_id='videos-originais' and (select rabbit_oneoff_private.own_active_credit()) and exists(
 select 1 from public.projects p where p.user_id=(select auth.uid()) and p.status='draft'
 and storage.objects.name=p.user_id::text||'/'||p.id::text||'/source.mp4'));
create policy oneoff_studio_lower_insert on storage.objects for insert to authenticated with check (
 bucket_id='project-lower-media' and (select rabbit_oneoff_private.own_active_credit()) and exists(
 select 1 from public.projects p where p.user_id=(select auth.uid()) and p.status='draft'
 and storage.objects.name=p.user_id::text||'/'||p.id::text||'/bottom.'||p.lower_media_ext));
create policy oneoff_studio_music_insert on storage.objects for insert to authenticated with check (
 bucket_id='project-soundtracks' and (select rabbit_oneoff_private.own_active_credit()) and exists(
 select 1 from public.projects p where p.user_id=(select auth.uid()) and p.status='draft'
 and p.music_bytes>0 and storage.objects.name=p.user_id::text||'/'||p.id::text||'/music.mp3'));
create policy oneoff_studio_parts_insert on storage.objects for insert to authenticated with check (
 bucket_id='project-upload-parts' and (select rabbit_oneoff_private.own_active_credit()) and exists(
 select 1 from public.projects p
 cross join lateral (values ('source.mp4',p.source_size_bytes),
  ('bottom.'||p.lower_media_ext,p.lower_size_bytes)) f(filename,bytes)
 cross join lateral generate_series(0,(f.bytes-1)/32000000) i(part)
 where p.user_id=(select auth.uid()) and p.status='draft' and f.bytes>50000000
 and storage.objects.name=p.user_id::text||'/'||p.id::text||'/'||f.filename||'/part-'||i.part::text));

create function public.infinitepay_studio_ready()
returns boolean language sql stable security definer set search_path='' as $$
 select auth.role() is not distinct from 'service_role' and
 exists(select 1 from public.infinitepay_studio_rollout where singleton and enabled);
$$;
revoke all on function public.infinitepay_studio_ready() from public,anon,authenticated,service_role;
grant execute on function public.infinitepay_studio_ready() to service_role;

create function public.infinitepay_studio_balance(p_user uuid)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare result jsonb;
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized' using errcode='42501'; end if;
 if not exists(select 1 from public.infinitepay_studio_rollout where singleton and enabled) then return null; end if;
 select jsonb_build_object('minutes',l.remaining_minutes,'expires_at',l.expires_at,'offer',o.offer)
  into result from public.infinitepay_oneoff_credit_lots l
  join public.infinitepay_oneoff_orders o on o.id=l.order_id and o.user_id=l.user_id
  where l.user_id=p_user and l.suspended_at is null and (l.expires_at is null or l.expires_at>statement_timestamp());
 return result;
end $$;

create function public.reserve_studio_job_funding(p_job_id uuid,p_minutes numeric)
returns jsonb language plpgsql security definer set search_path='' as $$
declare j public.edit_jobs%rowtype; result jsonb;
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized' using errcode='42501'; end if;
 select * into strict j from public.edit_jobs where id=p_job_id for update;
 if exists(select 1 from public.infinitepay_oneoff_job_debits where job_id=j.id) then
  return public.infinitepay_oneoff_debit_job(p_job_id,p_minutes);
 end if;
 -- Preserve legacy entitlement priority. Never fall back after an RPC error.
 if exists(select 1 from public.subscriptions s where s.user_id=j.user_id and s.status='active' and s.period_end>now())
 or not exists(select 1 from public.infinitepay_studio_rollout where singleton and enabled)
 then return public.reserve_job_minutes(p_job_id,p_minutes); end if;
 result:=public.infinitepay_oneoff_debit_job(p_job_id,p_minutes);
 return result;
end $$;

-- Terminal status and one-off refund/consumption commit together. A partial
-- status is not consumed/returned by guessing; it needs an explicit policy.
create function rabbit_oneoff_private.settle_terminal()
returns trigger language plpgsql security definer set search_path='' as $$
begin
 if new.status in ('failed','cancelled','completed') and new.status is distinct from old.status
 and exists(select 1 from public.infinitepay_oneoff_job_debits d where d.job_id=new.id)
 then perform public.infinitepay_oneoff_finalize_job_debit(new.id); end if;
 return new;
end $$;
revoke all on function rabbit_oneoff_private.settle_terminal() from public,anon,authenticated,service_role;
create trigger oneoff_settle_terminal after update of status on public.edit_jobs
 for each row execute function rabbit_oneoff_private.settle_terminal();

revoke all on function public.infinitepay_studio_balance(uuid),public.reserve_studio_job_funding(uuid,numeric)
 from public,anon,authenticated,service_role;
grant execute on function public.infinitepay_studio_balance(uuid),public.reserve_studio_job_funding(uuid,numeric)
 to service_role;

create or replace function public.studio_resume_plan(p_job uuid) returns boolean language plpgsql security definer set search_path='' as $$
begin
  if auth.role() is distinct from 'service_role' then raise exception 'not authorized'; end if;
  update public.edit_jobs j set status='processing' where id=p_job and status='claimed'
    and exists(select 1 from public.studio_edit_plans p where p.job_id=j.id and p.user_id=j.user_id and p.approved is not null)
    and (((j.unlimited_minutes or j.reserved_minutes>0)
           and exists(select 1 from public.subscriptions s where s.user_id=j.user_id and s.status='active'
                      and s.period_end>now() and (not j.unlimited_minutes or s.plan_code='studio')))
         or exists(select 1 from public.infinitepay_oneoff_job_debits d
            join public.infinitepay_oneoff_credit_lots l on l.order_id=d.order_id
            where d.job_id=j.id and d.state='reserved' and l.user_id=j.user_id
             and (l.expires_at is null or l.expires_at>clock_timestamp()) and l.suspended_at is null));
  return found;
end $$;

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
$function$;

revoke all on function public.complete_editorial_job(uuid,jsonb) from public,anon,authenticated;
grant execute on function public.complete_editorial_job(uuid,jsonb) to service_role;
commit;
