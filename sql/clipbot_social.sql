-- Only the backend can manage connections, read Vault or consume this outbox.
create table public.studio_social_connections (
  user_id uuid primary key references auth.users on delete cascade,
  id uuid unique not null default gen_random_uuid(),
  profile text not null, networks text[] not null, accounts jsonb not null, vault_id uuid not null
);
create table public.studio_social_posts (
  id uuid primary key default gen_random_uuid(), user_id uuid not null references auth.users on delete cascade,
  output_id uuid not null references public.video_outputs(id) on delete cascade, network text not null,
  connection_id uuid not null, status text not null default 'queued',
  attempts integer not null default 0, next_check timestamptz not null default now(),first_attempt timestamptz,
  created_at timestamptz not null default now(), unique(output_id,network)
);
create index studio_social_due on public.studio_social_posts(next_check) where status in ('queued','sending','submitted');
alter table public.studio_social_connections enable row level security;
alter table public.studio_social_posts enable row level security;
revoke all on public.studio_social_connections,public.studio_social_posts from public,anon,authenticated;
grant select,insert,update,delete on public.studio_social_connections,public.studio_social_posts to service_role;

create function public.studio_remove_social_secret() returns trigger language plpgsql security definer set search_path='' as $$
begin
  delete from vault.secrets where id=old.vault_id;
  update public.studio_social_posts set status='cancelled' where connection_id=old.id and status='queued';
  update public.studio_social_posts set status='unconfirmed' where connection_id=old.id and status in ('sending','submitted');
  return old;
end $$;
create trigger studio_remove_social_secret after delete on public.studio_social_connections
for each row execute function public.studio_remove_social_secret();

create function public.studio_connect_social(p_user uuid,p_profile text,p_networks text[],p_accounts jsonb,p_key text)
returns uuid language plpgsql security definer set search_path='' as $$
declare new_id uuid;
begin
  if auth.role() is distinct from 'service_role' then raise exception 'not authorized'; end if;
  if coalesce(array_length(p_networks,1),0) not between 1 and 3
     or not(p_networks <@ array['instagram','youtube','tiktok']) then raise exception 'invalid platforms'; end if;
  perform pg_advisory_xact_lock(hashtextextended(p_user::text,0));
  delete from public.studio_social_connections where user_id=p_user;
  insert into public.studio_social_connections(user_id,profile,networks,accounts,vault_id)
    values(p_user,p_profile,p_networks,p_accounts,vault.create_secret(p_key)) returning id into new_id;
  return new_id;
end $$;

create function public.studio_queue_social_outputs() returns trigger language plpgsql security definer set search_path='' as $$
begin
  insert into public.studio_social_posts(user_id,output_id,network,connection_id)
    select new.user_id,new.id,network,c.id from public.projects p
    join public.studio_social_connections c on c.user_id=p.user_id
    cross join lateral unnest(c.networks) as network
    where p.id=new.project_id and p.user_id=new.user_id and p.studio_settings->>'publication_connection'=c.id::text
    on conflict(output_id,network) do nothing;
  return new;
end $$;
create trigger studio_queue_social_outputs after insert on public.video_outputs
for each row execute function public.studio_queue_social_outputs();

create function public.studio_next_social_post() returns jsonb language plpgsql security definer set search_path='' as $$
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
    'attempt',job.attempts+1,'title',coalesce(artifact.editorial_report->>'title','Corte'),'path',artifact.storage_path);
end $$;

create function public.studio_schedule_post(p_user uuid,p_output uuid,p_connection uuid,p_at timestamptz)
returns integer language plpgsql security definer set search_path='' as $$
declare affected integer;
begin
  if auth.role() is distinct from 'service_role' then raise exception 'not authorized'; end if;
  insert into public.studio_social_posts(user_id,output_id,network,connection_id,next_check)
    select c.user_id,o.id,network,c.id,greatest(now(),p_at) from public.studio_social_connections c
      join public.video_outputs o on o.user_id=c.user_id cross join lateral unnest(c.networks) as network
    where c.id=p_connection and c.user_id=p_user and o.id=p_output
    on conflict(output_id,network) do update set status='queued',connection_id=excluded.connection_id,next_check=excluded.next_check
      where studio_social_posts.status='cancelled' and studio_social_posts.attempts=0;
  get diagnostics affected=row_count;
  return affected;
end $$;
revoke all on function public.studio_remove_social_secret(),public.studio_queue_social_outputs(),
  public.studio_connect_social(uuid,text,text[],jsonb,text),public.studio_next_social_post(),public.studio_schedule_post(uuid,uuid,uuid,timestamptz) from public,anon,authenticated;
grant execute on function public.studio_connect_social(uuid,text,text[],jsonb,text),public.studio_next_social_post(),public.studio_schedule_post(uuid,uuid,uuid,timestamptz) to service_role;
