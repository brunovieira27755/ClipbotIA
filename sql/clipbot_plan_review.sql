-- A reviewed plan keeps its original reservation until approval or cancellation.
alter table public.edit_jobs drop constraint if exists edit_jobs_status_check;
alter table public.edit_jobs add constraint edit_jobs_status_check check (status in
  ('queued','claimed','processing','awaiting_review','completed','partial','failed','cancelled'));
create table public.studio_edit_plans (
  job_id uuid primary key references public.edit_jobs(id) on delete cascade,
  user_id uuid not null, candidates jsonb not null, transcript jsonb not null,
  approved jsonb, expires_at timestamptz not null default now()+interval '48 hours'
);
alter table public.studio_edit_plans enable row level security;
revoke all on public.studio_edit_plans from public,anon,authenticated;
grant select,insert,update,delete on public.studio_edit_plans to service_role;
create function public.studio_hold_for_review(p_job uuid,p_candidates jsonb,p_segments jsonb)
returns void language plpgsql security definer set search_path='' as $$
declare j public.edit_jobs%rowtype;
begin
  if auth.role() is distinct from 'service_role' then raise exception 'not authorized'; end if;
  select * into strict j from public.edit_jobs where id=p_job and status='processing' for update;
  if jsonb_array_length(p_candidates) not between 1 and j.requested_clips then raise exception 'invalid candidates'; end if;
  insert into public.studio_edit_plans(job_id,user_id,candidates,transcript) values(j.id,j.user_id,p_candidates,p_segments);
  update public.edit_jobs set status='awaiting_review',progress=40 where id=j.id;
end $$;
create function public.studio_decide_plan(p_user uuid,p_job uuid,p_choices integer[])
returns boolean language plpgsql security definer set search_path='' as $$
declare j public.edit_jobs%rowtype;
declare plan public.studio_edit_plans%rowtype;
declare selected jsonb;
begin
  if auth.role() is distinct from 'service_role' then raise exception 'not authorized'; end if;
  select * into j from public.edit_jobs where id=p_job and user_id=p_user and status='awaiting_review' for update;
  if not found then return false;end if;
  select * into strict plan from public.studio_edit_plans where job_id=j.id and user_id=p_user;
  if p_choices is null or plan.expires_at<now() then
    update public.edit_jobs set status='processing' where id=j.id;
    perform public.record_editorial_job_failure(j.id,'processing');
    update public.edit_jobs set status='cancelled',error_message=null where id=j.id;
    update public.projects set status='cancelled' where id=j.project_id and user_id=p_user and status='failed';
    delete from public.studio_edit_plans where job_id=j.id;
    return p_choices is null;
  end if;
  select jsonb_agg(plan.candidates->idx order by idx) into selected from
    (select distinct idx from unnest(p_choices) as idx where idx>=0 and idx<jsonb_array_length(plan.candidates)) valid;
  if selected is null or jsonb_array_length(selected)<>cardinality(p_choices) then return false;end if;
  update public.studio_edit_plans set approved=selected where job_id=j.id;
  update public.edit_jobs set status='queued' where id=j.id;
  update public.projects set status='queued' where id=j.project_id and user_id=p_user;
  return true;
end $$;
create function public.studio_resume_plan(p_job uuid) returns boolean language plpgsql security definer set search_path='' as $$
begin
  if auth.role() is distinct from 'service_role' then raise exception 'not authorized'; end if;
  update public.edit_jobs j set status='processing' where id=p_job and status='claimed'
    and (unlimited_minutes or reserved_minutes>0)
    and exists(select 1 from public.studio_edit_plans p where p.job_id=j.id and p.approved is not null)
    and exists(select 1 from public.subscriptions s where s.user_id=j.user_id and s.status='active' and s.period_end>now()
               and (not j.unlimited_minutes or s.plan_code='studio'));
  return found;
end $$;
create function public.studio_expire_plans() returns void language plpgsql security definer set search_path='' as $$
declare p record;
begin
  if auth.role() is distinct from 'service_role' then raise exception 'not authorized'; end if;
  for p in select user_id,job_id from public.studio_edit_plans where approved is null and expires_at<now() limit 25 loop
    perform public.studio_decide_plan(p.user_id,p.job_id,null);
  end loop;
  delete from public.studio_edit_plans p using public.edit_jobs j where j.id=p.job_id
    and j.status in ('failed','completed','cancelled');
end $$;
revoke all on function public.studio_hold_for_review(uuid,jsonb,jsonb),public.studio_decide_plan(uuid,uuid,integer[]),
  public.studio_resume_plan(uuid),public.studio_expire_plans() from public,anon,authenticated;
grant execute on function public.studio_hold_for_review(uuid,jsonb,jsonb),public.studio_decide_plan(uuid,uuid,integer[]),
  public.studio_resume_plan(uuid),public.studio_expire_plans() to service_role;
