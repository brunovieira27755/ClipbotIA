create or replace function public.studio_expire_plans() returns void language plpgsql security definer set search_path='' as $$
declare expired record;
begin
  if auth.role() is distinct from 'service_role' then raise exception 'not authorized'; end if;
  for expired in select user_id,job_id from public.studio_edit_plans where approved is null and expires_at<now() limit 25 loop
    perform public.studio_decide_plan(expired.user_id,expired.job_id,null);
  end loop;
  delete from public.studio_edit_plans plan using public.edit_jobs job where job.id=plan.job_id
    and job.status in ('failed','completed','cancelled');
end $$;
