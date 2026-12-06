-- Existing projects retain their original rendering defaults.
alter table public.projects add column if not exists studio_settings jsonb,
    add column if not exists music_bytes integer check (music_bytes between 1 and 32000000);
alter table public.video_outputs add column if not exists editorial_report jsonb,
    add column if not exists editorial_feedback jsonb;

insert into storage.buckets (id,name,public,file_size_limit,allowed_mime_types)
values ('project-soundtracks','project-soundtracks',false,32000000,array['audio/mpeg'])
on conflict (id) do nothing;
create policy soundtrack_for_own_draft on storage.objects for insert to authenticated
with check (bucket_id='project-soundtracks' and exists (
    select 1 from public.projects p join public.subscriptions s on s.user_id=p.user_id
    where p.user_id=(select auth.uid()) and p.status='draft' and p.music_bytes>0
      and name=p.user_id::text||'/'||p.id::text||'/music.mp3'
      and s.status='active' and s.period_end>now()
));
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
  for item in select value from jsonb_array_elements(p_outputs) loop
    n := n+1;
    if jsonb_typeof(item->'duration_seconds') is distinct from 'number' then
      raise exception 'invalid output duration';
    end if;
    seconds := (item->>'duration_seconds')::numeric;
    object_path := j.user_id::text||'/'||j.project_id::text||'/'||j.id::text||'/cut_'||n::text||'.mp4';
    if seconds < 69.99 or seconds > 90.01 or item->>'storage_path' is distinct from object_path then
      raise exception 'invalid output';
    end if;
    insert into public.video_outputs(project_id,user_id,job_id,storage_path,duration_seconds,editorial_report)
      values(j.project_id,j.user_id,j.id,object_path,seconds,item->'report');
  end loop;
  update public.edit_jobs set status='completed',progress=100,finished_at=now() where id=j.id;
  update public.projects set status='completed',updated_at=now() where id=j.project_id and user_id=j.user_id;
  return jsonb_build_object('status','completed');
end;
$function$;

CREATE OR REPLACE FUNCTION public.enqueue_editorial_job(p_user_id uuid, p_project_id uuid, p_count integer, p_target integer)
 RETURNS uuid
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO ''
AS $function$
declare p public.projects%rowtype;
declare new_id uuid;
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized'; end if;
 if p_count < 1 or p_count > 10 or p_target < 70 or p_target > 90 then
   raise exception 'invalid edit job parameters';
 end if;
 select * into p from public.projects
 where id=p_project_id and user_id=p_user_id for update;
 if not found then raise exception 'project not found';end if;
 if p.status <> 'uploaded' then raise exception 'project is not uploaded';end if;
 insert into public.edit_jobs(project_id,user_id,status,requested_clips,clip_duration_target)
 values(p.id,p.user_id,'queued',p_count,p_target)
 returning id into new_id;
 update public.projects set status='queued',updated_at=now() where id=p.id;
 return new_id;
end $function$;
revoke all on function public.enqueue_editorial_job(uuid,uuid,integer,integer), public.complete_editorial_job(uuid,jsonb) from public,anon,authenticated;
grant execute on function public.enqueue_editorial_job(uuid,uuid,integer,integer), public.complete_editorial_job(uuid,jsonb) to service_role;
