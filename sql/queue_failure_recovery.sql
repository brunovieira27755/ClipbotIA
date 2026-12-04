-- Apply before deploying worker/runner.py. The old worker remains compatible.
-- Do not roll back the SQL while workers running the new revision use these RPCs.
-- Roll back code first if needed. Keep the existing stale-job RPC/guard in place.
-- This migration does not modify existing projects, jobs, wallets, or ledger rows.
begin;

create or replace function public.record_editorial_job_failure(p_job_id uuid, p_failure text)
returns jsonb language plpgsql security definer set search_path = '' as $$
declare j public.edit_jobs%rowtype;
declare detail text;
begin
  if auth.role() is distinct from 'service_role' then
    raise exception 'not authorized' using errcode='42501';
  end if;
  detail := case p_failure
    when 'media' then 'Arquivo de vídeo vazio, inválido ou acima do limite de tamanho.'
    when 'limit' then 'O vídeo ou corte excedeu os limites do editor.'
    when 'credits' then 'Minutos insuficientes para processar este vídeo.'
    else 'Não foi possível concluir a edição. Tente novamente.'
  end;
  select * into j from public.edit_jobs where id=p_job_id for update;
  if not found then return jsonb_build_object('status','not_found'); end if;
  if j.status not in ('claimed','processing','failed') then
    return jsonb_build_object('status','not_active');
  end if;
  if j.status <> 'failed' then
    update public.edit_jobs
      set status='failed', error_message=detail, finished_at=now()
      where id=j.id;
  end if;
  -- Never overwrite a terminal project state. A later job, if present, owns its state.
  update public.projects p
    set status='failed', updated_at=now()
    where p.id=j.project_id and p.user_id=j.user_id
      and p.status in ('queued','processing')
      and not exists (
        select 1 from public.edit_jobs newer
        where newer.project_id=j.project_id and newer.user_id=j.user_id
          and newer.id<>j.id
          and (newer.status in ('queued','claimed','processing')
               or (newer.created_at > j.created_at and newer.status in ('completed','partial','failed','cancelled')))
      );
  if coalesce(j.reserved_minutes,0) > 0 then
    -- The existing refund RPC assumes a wallet row already exists. Preserve
    -- reservation evidence (and roll back this transaction) if it does not.
    perform 1 from public.credit_wallets where user_id=j.user_id for update;
    if not found then raise exception 'reserved job has no wallet'; end if;
    return jsonb_build_object('status','failed','refund',public.refund_failed_job(j.id));
  end if;
  return jsonb_build_object('status','failed');
end;
$$;

create or replace function public.repair_editorial_job_refunds()
returns integer language plpgsql security definer set search_path = '' as $$
declare jid uuid;
declare repaired integer := 0;
begin
  if auth.role() is distinct from 'service_role' then
    raise exception 'not authorized' using errcode='42501';
  end if;
  for jid in
    select j.id from public.edit_jobs j
    where j.status='failed' and j.reserved_minutes > 0
      and exists (select 1 from public.credit_wallets w where w.user_id=j.user_id)
    order by j.finished_at nulls first, j.id
    for update of j skip locked limit 25
  loop
    perform public.record_editorial_job_failure(jid,'processing');
    repaired := repaired+1;
  end loop;
  return repaired;
end;
$$;

create or replace function public.complete_editorial_job(p_job_id uuid, p_outputs jsonb)
returns jsonb language plpgsql security definer set search_path = '' as $$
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
  if j.status <> 'processing' or coalesce(j.reserved_minutes,0) <= 0 then
    return jsonb_build_object('status','not_active');
  end if;
  if jsonb_typeof(p_outputs) is distinct from 'array' then
    raise exception 'invalid outputs';
  end if;
  if jsonb_array_length(p_outputs) < 1 or jsonb_array_length(p_outputs) > least(3,j.requested_clips) then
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
    insert into public.video_outputs(project_id,user_id,job_id,storage_path,duration_seconds)
      values(j.project_id,j.user_id,j.id,object_path,seconds);
  end loop;
  update public.edit_jobs set status='completed',progress=100,finished_at=now() where id=j.id;
  update public.projects set status='completed',updated_at=now() where id=j.project_id and user_id=j.user_id;
  return jsonb_build_object('status','completed');
end;
$$;

revoke all on function public.record_editorial_job_failure(uuid,text) from public,anon,authenticated;
revoke all on function public.repair_editorial_job_refunds() from public,anon,authenticated;
revoke all on function public.complete_editorial_job(uuid,jsonb) from public,anon,authenticated;
grant execute on function public.record_editorial_job_failure(uuid,text) to service_role;
grant execute on function public.repair_editorial_job_refunds() to service_role;
grant execute on function public.complete_editorial_job(uuid,jsonb) to service_role;
commit;
