-- Review-only trimming: keep the original proposal and reservation intact.
-- Apply after the live clipbot_plan_review / clipbot_studio migrations.
begin;
create or replace function public.studio_decide_trimmed_plan(
    p_user uuid, p_job uuid, p_choices integer[], p_trims jsonb)
returns boolean language plpgsql security definer set search_path = '' as $$
declare j public.edit_jobs%rowtype;
declare plan public.studio_edit_plans%rowtype;
declare trim jsonb;
declare chosen integer;
declare seen integer[] := array[]::integer[];
declare start_ms numeric;
declare end_ms numeric;
declare candidate jsonb;
declare edits jsonb := '{}'::jsonb;
declare selected jsonb;
begin
  if auth.role() is distinct from 'service_role' then
    raise exception 'not authorized' using errcode='42501';
  end if;
  if p_choices is null or cardinality(p_choices) not between 1 and 10
      or jsonb_typeof(p_trims) is distinct from 'array' then return false; end if;
  if jsonb_array_length(p_trims) not between 1 and 10 then return false; end if;
  -- Same lock order as the legacy review decision/expiry path.
  select * into j from public.edit_jobs where id=p_job and user_id=p_user
    and status='awaiting_review' for update;
  if not found then return false; end if;
  select * into plan from public.studio_edit_plans where job_id=j.id and user_id=p_user
    and approved is null and expires_at>=now();
  if not found then return false; end if;
  for trim in select value from jsonb_array_elements(p_trims) loop
    if jsonb_typeof(trim) is distinct from 'object'
      or jsonb_typeof(trim->'index') is distinct from 'number'
      or jsonb_typeof(trim->'start_ms') is distinct from 'number'
      or jsonb_typeof(trim->'end_ms') is distinct from 'number'
      or coalesce(trim->>'index','') !~ '^[0-9]$'
      or coalesce(trim->>'start_ms','') !~ '^[0-9]{1,16}$'
      or coalesce(trim->>'end_ms','') !~ '^[0-9]{1,16}$' then return false; end if;
    chosen := (trim->>'index')::integer;
    if not coalesce(chosen=any(p_choices),false) or chosen=any(seen) then return false; end if;
    seen := array_append(seen,chosen);
    candidate := plan.candidates->chosen;
    start_ms := (trim->>'start_ms')::numeric;
    end_ms := (trim->>'end_ms')::numeric;
    -- Do not move outside the candidate: only its transcript is retained.
    if jsonb_typeof(candidate->'start') is distinct from 'number'
      or jsonb_typeof(candidate->'end') is distinct from 'number' then return false; end if;
    if start_ms < (candidate->>'start')::numeric*1000
      or end_ms > (candidate->>'end')::numeric*1000
      or end_ms-start_ms not between 15000 and 90000 then return false; end if;
    edits := edits || jsonb_build_object(chosen::text,
      (candidate-'gpt_editorial_note') || jsonb_build_object(
        'start',start_ms/1000,'end',end_ms/1000,'reason','Intervalo ajustado na revisão',
        'manual_range',true));
  end loop;
  -- Reuse existing single-transaction approval, expiry, and retained reservation.
  if not public.studio_decide_plan(p_user,p_job,p_choices) then return false; end if;
  select jsonb_agg(coalesce(edits->(idx::text),plan.candidates->idx) order by idx)
    into selected from unnest(p_choices) as idx;
  update public.studio_edit_plans set approved=selected where job_id=j.id and user_id=p_user;
  return true;
end $$;

revoke all on function public.studio_decide_trimmed_plan(uuid,uuid,integer[],jsonb) from public,anon,authenticated;
grant execute on function public.studio_decide_trimmed_plan(uuid,uuid,integer[],jsonb) to service_role;

-- Preserve normal 70–90 second output validation; only accept shorter
-- outputs when the same owner/job has that exact approved duration.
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
  if j.status <> 'processing' or (not j.unlimited_minutes and coalesce(j.reserved_minutes,0) <= 0) then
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
