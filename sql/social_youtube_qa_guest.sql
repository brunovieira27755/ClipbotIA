-- Apply before enabling the single-account QA invite. Existing connections are never replaced.
create function public.studio_connect_private_youtube_qa(
  p_user uuid, p_profile text, p_channel text, p_label text, p_key text
) returns uuid language plpgsql security definer set search_path='' as $$
declare current_row public.studio_social_connections%rowtype;
declare new_id uuid;
begin
  if auth.role() is distinct from 'service_role' then raise exception 'not authorized'; end if;
  if p_user is null or p_profile is null or p_profile !~ '^rabbit-qa-private-[A-Za-z0-9_-]{1,80}$'
    or p_channel is null or p_channel !~ '^UC[A-Za-z0-9_-]{22}$'
    or coalesce(length(p_key),0) not between 8 and 2048
    or not exists(select 1 from auth.users where id=p_user and email_confirmed_at is not null)
    or not exists(select 1 from public.subscriptions where user_id=p_user and status='active' and period_end>now())
  then return null; end if;
  perform pg_advisory_xact_lock(hashtextextended(p_user::text,0));
  select * into current_row from public.studio_social_connections where user_id=p_user;
  if found then
    if current_row.profile=p_profile and current_row.networks=array['youtube']
       and current_row.accounts->'youtube'->>'id'=p_channel then return current_row.id; end if;
    return null;
  end if;
  insert into public.studio_social_connections(user_id,profile,networks,accounts,vault_id)
  values(p_user,p_profile,array['youtube'],
     jsonb_build_object('youtube',jsonb_build_object('id',p_channel,'label',left(coalesce(nullif(p_label,''),p_channel),140))),
     vault.create_secret(p_key))
  returning id into new_id;
  return new_id;
end $$;
revoke all on function public.studio_connect_private_youtube_qa(uuid,text,text,text,text) from public,anon,authenticated;
grant execute on function public.studio_connect_private_youtube_qa(uuid,text,text,text,text) to service_role;

-- Backend-only lookup for the existing verified professional account connection.
create function public.studio_private_youtube_source_key(p_owner uuid)
returns text language plpgsql security definer set search_path='' as $$
declare result text;
begin
  if auth.role() is distinct from 'service_role' then raise exception 'not authorized'; end if;
  select v.decrypted_secret into result
  from public.studio_social_connections c
  join auth.users u on u.id=c.user_id
  join vault.decrypted_secrets v on v.id=c.vault_id
  where c.user_id=p_owner and u.email='conta@rabbitdesign.com.br'
    and u.email_confirmed_at is not null and 'youtube'=any(c.networks)
    and c.profile !~ '^rabbit-qa-private-';
  return result;
end $$;
revoke all on function public.studio_private_youtube_source_key(uuid) from public,anon,authenticated;
grant execute on function public.studio_private_youtube_source_key(uuid) to service_role;
