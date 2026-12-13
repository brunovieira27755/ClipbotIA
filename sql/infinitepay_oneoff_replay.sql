-- Rascunho. Depends on infinitepay_oneoff_campaign.sql. No legacy paths.
begin;
create table public.infinitepay_oneoff_notices (
 id uuid primary key default gen_random_uuid(),
 order_id uuid not null references public.infinitepay_oneoff_orders(id),
 transaction_nsu text not null check(transaction_nsu ~ '^[A-Za-z0-9_-]{3,160}$'),
 invoice_slug text not null check(invoice_slug ~ '^[A-Za-z0-9_-]{3,160}$'),
 received_at timestamptz not null default clock_timestamp(),
 next_attempt timestamptz not null default clock_timestamp(),
 lease_id uuid, lease_until timestamptz,
 attempts integer not null default 0 check(attempts between 0 and 8),
 state text not null default 'queued' check(state in ('queued','done','review')),
 unique(order_id,transaction_nsu,invoice_slug),
 check ((lease_id is null) = (lease_until is null))
);
create index infinitepay_notice_due on public.infinitepay_oneoff_notices(next_attempt,id) where state='queued';
alter table public.infinitepay_oneoff_notices enable row level security;
revoke all on public.infinitepay_oneoff_notices from public,anon,authenticated,service_role;
grant select on public.infinitepay_oneoff_notices to service_role;

create function public.infinitepay_record_notice(p_ref text,p_handle text,p_transaction text,p_invoice text)
returns text language plpgsql security definer set search_path='' as $$
declare o public.infinitepay_oneoff_orders%rowtype; old_state text;
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized' using errcode='42501'; end if;
 select * into o from public.infinitepay_oneoff_orders where order_ref=p_ref for update;
 if not found or o.handle is distinct from p_handle then return 'not_found'; end if;
 if o.state='settled' and o.transaction_nsu=p_transaction and o.invoice_slug=p_invoice then return 'done'; end if;
 if o.state<>'pending' then return 'review'; end if;
 select state into old_state from public.infinitepay_oneoff_notices
  where order_id=o.id and transaction_nsu=p_transaction and invoice_slug=p_invoice;
 if found then return old_state; end if;
 -- An unsigned callback cannot build an unbounded queue. Saturation requires
 -- operator reconciliation, never a fresh charge or a silent credit.
 if (select count(*) from public.infinitepay_oneoff_notices where order_id=o.id)>=8 then return 'review'; end if;
 insert into public.infinitepay_oneoff_notices(order_id,transaction_nsu,invoice_slug)
  values(o.id,p_transaction,p_invoice);
 return 'queued';
end $$;

create function public.infinitepay_claim_notice(p_handle text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare n public.infinitepay_oneoff_notices%rowtype; ref text;
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized' using errcode='42501'; end if;
 -- A worker can die after the last claim. Make that case visible as review.
 update public.infinitepay_oneoff_notices aged set state='review',lease_id=null,lease_until=null
  where aged.state='queued' and aged.attempts=8 and (aged.lease_until is null or aged.lease_until<=clock_timestamp())
    and exists (select 1 from public.infinitepay_oneoff_orders o where o.id=aged.order_id and o.handle=p_handle);
 select nn.* into n from public.infinitepay_oneoff_notices nn
 join public.infinitepay_oneoff_orders o on o.id=nn.order_id and o.handle=p_handle
 where nn.state='queued' and nn.attempts<8 and nn.next_attempt<=clock_timestamp()
 and (nn.lease_until is null or nn.lease_until<=clock_timestamp())
 order by nn.next_attempt,nn.id limit 1 for update of nn skip locked;
 if not found then return null; end if;
 update public.infinitepay_oneoff_notices
  set lease_id=gen_random_uuid(),lease_until=clock_timestamp()+interval '2 minutes',attempts=attempts+1
  where id=n.id returning * into n;
 select order_ref into ref from public.infinitepay_oneoff_orders where id=n.order_id;
 return jsonb_build_object('id',n.id,'lease_id',n.lease_id,'order_nsu',ref,
   'transaction_nsu',n.transaction_nsu,'invoice_slug',n.invoice_slug);
end $$;

create function public.infinitepay_finish_notice(p_id uuid,p_lease uuid,p_ok boolean)
returns boolean language plpgsql security definer set search_path='' as $$
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized' using errcode='42501'; end if;
 update public.infinitepay_oneoff_notices
  set lease_id=null,lease_until=null,
      state=case when p_ok then 'done' when attempts>=8 then 'review' else 'queued' end,
      next_attempt=clock_timestamp()+make_interval(secs => least(3600,15*2^(attempts-1)))
  where id=p_id and lease_id=p_lease and state='queued';
 return found;
end $$;
-- Operator-only, no customer fields or receipt payload. This is not a
-- negative payment proof and cannot release a held place.
create function public.infinitepay_notice_exceptions(p_handle text)
returns table(order_ref text, reason text) language plpgsql security definer set search_path='' as $$
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized' using errcode='42501'; end if;
 return query select o.order_ref,case when exists
  (select 1 from public.infinitepay_oneoff_notices n where n.order_id=o.id)
   then 'confirmation_unresolved'::text else 'notice_missing'::text end
 from public.infinitepay_oneoff_orders o
 where o.handle=p_handle and o.state='pending'
   and (o.valid_until<=clock_timestamp() or exists (
    select 1 from public.infinitepay_oneoff_notices n where n.order_id=o.id and n.state='review'))
   and not exists (select 1 from public.infinitepay_oneoff_notices n where n.order_id=o.id and n.state='queued')
 order by o.created_at,o.id limit 20;
end $$;
revoke all on function public.infinitepay_record_notice(text,text,text,text),public.infinitepay_claim_notice(text),
 public.infinitepay_finish_notice(uuid,uuid,boolean),public.infinitepay_notice_exceptions(text) from public,anon,authenticated,service_role;
grant execute on function public.infinitepay_record_notice(text,text,text,text),public.infinitepay_claim_notice(text),
 public.infinitepay_finish_notice(uuid,uuid,boolean),public.infinitepay_notice_exceptions(text) to service_role;
commit;
