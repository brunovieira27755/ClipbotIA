CREATE OR REPLACE FUNCTION public.record_editorial_job_failure(p_job_id uuid, p_failure text)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO ''
AS $function$
declare j public.edit_jobs%rowtype;
declare detail text;
begin
  if auth.role() is distinct from 'service_role' then
    raise exception 'not authorized' using errcode='42501';
  end if;
  detail := case p_failure
    when 'media' then 'Arquivo de vídeo vazio, inválido ou acima do limite de tamanho.'
    when 'limit' then 'O vídeo ou corte excedeu os limites do editor.'
    when 'whole_duration' then 'Para manter a duração inteira, envie um MP4 de 70 a 90 segundos.'
    when 'dialogue' then 'Não foi encontrada uma fala completa de 70 a 90 segundos. Para um corte já pronto nessa duração, escolha manter o vídeo inteiro.'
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
$function$;
