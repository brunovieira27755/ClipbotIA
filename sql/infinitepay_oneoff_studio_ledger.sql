-- Draft only; depends on infinitepay_oneoff_campaign.sql. Never run standalone
-- in production. Does not wire the worker or mutate any existing balance.
begin;
create table public.infinitepay_oneoff_job_debits (
 job_id uuid primary key,
 order_id uuid not null references public.infinitepay_oneoff_credit_lots(order_id),
 minutes numeric(8,2) not null check(minutes>0 and minutes<=1630),
 state text not null default 'reserved' check(state in ('reserved','consumed','returned')),
 created_at timestamptz not null default now(),
 finalized_at timestamptz,
 check ((finalized_at is null) = (state='reserved'))
);
alter table public.infinitepay_oneoff_job_debits enable row level security;
revoke all on public.infinitepay_oneoff_job_debits from public,anon,authenticated,service_role;
grant select on public.infinitepay_oneoff_job_debits to service_role;

-- Legacy reserve uses the same job lock but unaware callers can reach it after
-- a review job is claimed again. Reject legacy wallet/unlimited markers when
-- the one-off ledger already pins the source. The legacy wallet and journal
-- writes are in the same transaction and roll back with this guard.
create function public.infinitepay_guard_job_funding()
returns trigger language plpgsql security definer set search_path='' as $$
begin
 if (new.unlimited_minutes is true or coalesce(new.reserved_minutes,0)<>0)
   and exists(select 1 from public.infinitepay_oneoff_job_debits d where d.job_id=new.id)
 then
  raise exception 'job funding already pinned to one-off credit' using errcode='23514';
 end if;
 return new;
end $$;
revoke all on function public.infinitepay_guard_job_funding() from public,anon,authenticated,service_role;
create trigger infinitepay_guard_job_funding
 before update of reserved_minutes,unlimited_minutes on public.edit_jobs
 for each row execute function public.infinitepay_guard_job_funding();

create function public.infinitepay_oneoff_debit_job(p_job uuid,p_minutes numeric)
returns jsonb language plpgsql security definer set search_path='' as $$
declare j public.edit_jobs%rowtype;
declare l public.infinitepay_oneoff_credit_lots%rowtype;
declare d public.infinitepay_oneoff_job_debits%rowtype;
begin
 if auth.role() is distinct from 'service_role' then
  raise exception 'not authorized' using errcode='42501';
 end if;
 if p_minutes is null or not (p_minutes>0 and p_minutes<=1630) or pg_catalog.scale(p_minutes)>2
 then return jsonb_build_object('status','invalid_minutes'); end if;
 select * into j from public.edit_jobs where id=p_job for update;
 if not found then return jsonb_build_object('status','not_found'); end if;
 select * into d from public.infinitepay_oneoff_job_debits where job_id=j.id;
 if found then
  if d.minutes<>p_minutes then return jsonb_build_object('status','conflict'); end if;
  return jsonb_build_object('status',d.state,'replayed',true);
 end if;
 -- Explicit worker-claim boundary; never auto-draw both kinds of credit.
 if j.status<>'claimed' or j.unlimited_minutes is true or coalesce(j.reserved_minutes,0)<>0
 then return jsonb_build_object('status','not_eligible'); end if;
 select * into l from public.infinitepay_oneoff_credit_lots where user_id=j.user_id for update;
 if not found or l.suspended_at is not null or (l.expires_at is not null and l.expires_at<=pg_catalog.clock_timestamp())
 then return jsonb_build_object('status','no_active_lot'); end if;
 if l.remaining_minutes<p_minutes then return jsonb_build_object('status','insufficient'); end if;
 update public.infinitepay_oneoff_credit_lots
  set remaining_minutes=remaining_minutes-p_minutes where order_id=l.order_id;
 insert into public.infinitepay_oneoff_job_debits(job_id,order_id,minutes)
  values (j.id,l.order_id,p_minutes);
 -- Match the legacy reserve's atomic claim-to-processing transition without
 -- touching the legacy markers (their refund path credits the monthly wallet).
 update public.edit_jobs set status='processing',started_at=now(),progress=5 where id=j.id;
 return jsonb_build_object('status','reserved','replayed',false);
end $$;

create function public.infinitepay_oneoff_finalize_job_debit(p_job uuid)
returns jsonb language plpgsql security definer set search_path='' as $$
declare j public.edit_jobs%rowtype;
declare d public.infinitepay_oneoff_job_debits%rowtype;
declare next_state text;
begin
 if auth.role() is distinct from 'service_role' then
  raise exception 'not authorized' using errcode='42501';
 end if;
 select * into j from public.edit_jobs where id=p_job for update;
 if not found then return jsonb_build_object('status','not_found'); end if;
 select * into d from public.infinitepay_oneoff_job_debits where job_id=j.id;
 if not found then return jsonb_build_object('status','not_found'); end if;
 if d.state<>'reserved' then return jsonb_build_object('status',d.state,'replayed',true); end if;
 if j.status='completed' then
  next_state:='consumed';
 elsif j.status in ('failed','cancelled') then
  -- Restore only the original lot; never reset expiration or suspension.
  update public.infinitepay_oneoff_credit_lots set remaining_minutes=remaining_minutes+d.minutes
   where order_id=d.order_id and user_id=j.user_id;
  if not found then raise exception 'debit does not belong to this job'; end if;
  next_state:='returned';
 else
  -- A partial render or active job needs the designed lifecycle integration.
  return jsonb_build_object('status','unresolved');
 end if;
 update public.infinitepay_oneoff_job_debits set state=next_state,finalized_at=clock_timestamp()
  where job_id=d.job_id;
 return jsonb_build_object('status',next_state,'replayed',false);
end $$;
revoke all on function public.infinitepay_oneoff_debit_job(uuid,numeric),
 public.infinitepay_oneoff_finalize_job_debit(uuid) from public,anon,authenticated,service_role;
grant execute on function public.infinitepay_oneoff_debit_job(uuid,numeric),
 public.infinitepay_oneoff_finalize_job_debit(uuid) to service_role;
commit;
