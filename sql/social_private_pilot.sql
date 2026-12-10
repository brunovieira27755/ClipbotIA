-- Apply before starting a worker with RABBIT_PRIVATE_SOCIAL_PILOT enabled.
alter table public.studio_social_posts
  add column delivery_mode text not null default 'legacy'
  check ((delivery_mode='legacy') or
         (delivery_mode='tiktok_inbox' and network='tiktok') or
         (delivery_mode='youtube_private' and network='youtube'));

create function public.studio_schedule_private_test(p_user uuid,p_output uuid,p_connection uuid,p_mode text,p_account text)
returns integer language plpgsql security definer set search_path='' as $$
declare affected integer;
declare destination text := case p_mode when 'tiktok_inbox' then 'tiktok' when 'youtube_private' then 'youtube' end;
begin
  if auth.role() is distinct from 'service_role' then raise exception 'not authorized'; end if;
  if destination is null or nullif(p_account,'') is null then return 0; end if;
  insert into public.studio_social_posts(user_id,output_id,network,connection_id,delivery_mode)
    select c.user_id,o.id,destination,c.id,p_mode
    from public.studio_social_connections c
      join public.video_outputs o on o.user_id=c.user_id
    where c.id=p_connection and c.user_id=p_user and o.id=p_output
      and o.duration_seconds between 1 and 60 and destination=any(c.networks)
      and c.accounts->destination->>'id'=p_account
      and exists(select 1 from public.subscriptions s where s.user_id=p_user
        and s.status='active' and s.period_end>now())
    on conflict(output_id,network) do nothing;
  get diagnostics affected=row_count;
  return affected;
end $$;
revoke all on function public.studio_schedule_private_test(uuid,uuid,uuid,text,text) from public,anon,authenticated;
grant execute on function public.studio_schedule_private_test(uuid,uuid,uuid,text,text) to service_role;

create or replace function public.studio_next_social_post() returns jsonb language plpgsql security definer set search_path='' as $$
declare job public.studio_social_posts%rowtype;
declare conn public.studio_social_connections%rowtype;
declare artifact public.video_outputs%rowtype;
declare secret_key text;
begin
  if auth.role() is distinct from 'service_role' then raise exception 'not authorized'; end if;
  select * into job from public.studio_social_posts where status in ('queued','sending','submitted') and next_check<=now()
    order by next_check,id limit 1 for update skip locked;
  if not found then return null; end if;
  select * into conn from public.studio_social_connections where id=job.connection_id and user_id=job.user_id;
  if not found or not exists(select 1 from public.subscriptions where user_id=job.user_id and status='active' and period_end>now()) then
    update public.studio_social_posts set status=case when job.status='queued' then 'cancelled' else 'unconfirmed' end where id=job.id;
    return null;
  end if;
  if job.attempts>=100 or job.first_attempt<now()-interval '12 hours' then
    update public.studio_social_posts set status='unconfirmed' where id=job.id;
    return null;
  end if;
  select * into strict artifact from public.video_outputs where id=job.output_id and user_id=job.user_id;
  select decrypted_secret into strict secret_key from vault.decrypted_secrets where id=conn.vault_id;
  update public.studio_social_posts set status=case when job.status='submitted' then 'submitted' else 'sending' end,
    attempts=attempts+1,first_attempt=coalesce(first_attempt,now()),next_check=now()+interval '2 minutes' where id=job.id;
  return jsonb_build_object('id',job.id,'status',job.status,'network',job.network,'profile',conn.profile,'key',secret_key,'account',conn.accounts->job.network->>'id',
    'attempt',job.attempts+1,'delivery_mode',job.delivery_mode,'duration_seconds',artifact.duration_seconds,'title',coalesce(artifact.editorial_report->>'title','Corte'),'path',artifact.storage_path);
end $$;


-- A single bundled sample per verified owner, never queued for rendering or posting.
create function public.studio_register_private_social_fixture(p_user uuid,p_project uuid,p_job uuid,p_output uuid,p_size bigint)
returns uuid language plpgsql security definer set search_path='' as $$
declare path text := p_user::text||'/'||p_project::text||'/'||p_job::text||'/rabbit-test-v1.mp4';
begin
  if auth.role() is distinct from 'service_role' then raise exception 'not authorized'; end if;
  if not exists(select 1 from public.subscriptions s where s.user_id=p_user
     and s.status='active' and s.period_end>now()) then return null; end if;
  if p_size<>113740 or not exists(select 1 from storage.objects o where o.bucket_id='videos-editados'
       and o.name=path and o.metadata->>'size'=p_size::text) then return null; end if;
  insert into public.projects(id,user_id,title,status)
    values(p_project,p_user,'Corte de teste de publicação','completed') on conflict(id) do nothing;
  if not exists(select 1 from public.projects p where p.id=p_project and p.user_id=p_user
      and p.title='Corte de teste de publicação' and p.status='completed' and p.studio_settings is null)
  then return null; end if;
  insert into public.edit_jobs(id,project_id,user_id,status,progress,finished_at)
    values(p_job,p_project,p_user,'completed',100,now()) on conflict(id) do nothing;
  if not exists(select 1 from public.edit_jobs j where j.id=p_job and j.project_id=p_project
      and j.user_id=p_user and j.status='completed') then return null; end if;
  insert into public.video_outputs(id,project_id,user_id,job_id,storage_path,duration_seconds,editorial_report)
    values(p_output,p_project,p_user,p_job,path,12,'{"title":"Corte de teste de publicação","fixture":"rabbit-social-v1"}')
    on conflict(id) do nothing;
  if not exists(select 1 from public.video_outputs v where v.id=p_output and v.user_id=p_user
      and v.job_id=p_job and v.storage_path=path and v.editorial_report->>'fixture'='rabbit-social-v1')
  then return null; end if;
  return p_output;
end $$;
revoke all on function public.studio_register_private_social_fixture(uuid,uuid,uuid,uuid,bigint) from public,anon,authenticated;
grant execute on function public.studio_register_private_social_fixture(uuid,uuid,uuid,uuid,bigint) to service_role;

-- Test assets must never be re-routed by the legacy multi-destination action.
create or replace function public.studio_schedule_post(p_user uuid,p_output uuid,p_connection uuid,p_at timestamptz)
returns integer language plpgsql security definer set search_path='' as $$
declare affected integer;
begin
  if auth.role() is distinct from 'service_role' then raise exception 'not authorized'; end if;
  insert into public.studio_social_posts(user_id,output_id,network,connection_id,next_check)
    select c.user_id,o.id,network,c.id,greatest(now(),p_at) from public.studio_social_connections c
      join public.video_outputs o on o.user_id=c.user_id cross join lateral unnest(c.networks) as network
    where c.id=p_connection and c.user_id=p_user and o.id=p_output
      and (o.editorial_report->>'fixture') is distinct from 'rabbit-social-v1'
    on conflict(output_id,network) do update set status='queued',connection_id=excluded.connection_id,next_check=excluded.next_check
      where studio_social_posts.status='cancelled' and studio_social_posts.attempts=0;
  get diagnostics affected=row_count;
  return affected;
end $$;
