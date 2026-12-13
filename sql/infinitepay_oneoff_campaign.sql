-- Staging only. No changes to legacy checkout, subscriptions or Studio wallets.
begin;
-- Seed only after the offer terms and output-download policy are approved.
-- Application roles can read the version; none can write or backfill it.
create table public.infinitepay_oneoff_terms (
 version text primary key check(version ~ '^[a-z0-9][a-z0-9-]{2,63}$'),
 credit_days integer not null check(credit_days between 0 and 365),
 terms_text text not null check(char_length(btrim(terms_text)) between 20 and 12000),
 post_expiry_text text not null check(char_length(btrim(post_expiry_text)) between 10 and 1500),
 constraint infinitepay_oneoff_terms_snapshot unique(version,credit_days)
);
-- Publish corrections as another version; never change what an order saw.
create function public.infinitepay_terms_append_only()
returns trigger language plpgsql set search_path='' as $$
begin
 raise exception 'create a new immutable checkout terms version' using errcode='23514';
end $$;
revoke all on function public.infinitepay_terms_append_only() from public,anon,authenticated,service_role;
create trigger infinitepay_terms_append_only before update or delete or truncate
 on public.infinitepay_oneoff_terms for each statement execute function public.infinitepay_terms_append_only();
create table public.infinitepay_oneoff_orders (
 id uuid primary key default gen_random_uuid(),
 user_id uuid not null,
 slot integer not null check(slot between 1 and 20),
 offer text not null,
 amount_cents integer not null,
 minutes integer not null,
 handle text not null check(handle ~ '^[a-z0-9][a-z0-9-]{2,63}$'),
 order_ref text not null unique check(order_ref ~ '^rabbit-infinite-oneoff-[a-f0-9]{32}$'),
 state text not null default 'reserved' check(state in ('reserved','issuing','pending','settled','expired_unissued')),
 created_at timestamptz not null default now(),
 valid_until timestamptz not null,
 terms_version text not null,
 credit_days integer not null,
 foreign key (terms_version,credit_days) references public.infinitepay_oneoff_terms(version,credit_days),
 link_url text,
 transaction_nsu text unique,
 invoice_slug text unique,
 confirmed_at timestamptz,
 check ((state='settled')=(confirmed_at is not null)),
 check ((offer='essencial' and amount_cents=10000 and minutes=820) or
        (offer='creator' and amount_cents=15000 and minutes=1630)),
 check(state not in ('pending','settled') or link_url is not null),
 check(state <> 'settled' or (transaction_nsu is not null and invoice_slug is not null)),
 check(state <> 'expired_unissued' or
       (link_url is null and transaction_nsu is null and invoice_slug is null))
);
-- Historical attempts may share a slot or user; potentially payable and settled
-- attempts may not. Only expired, never-issued holds can leave these indexes.
create unique index infinitepay_oneoff_active_user on public.infinitepay_oneoff_orders(user_id)
 where state <> 'expired_unissued';
create unique index infinitepay_oneoff_active_slot on public.infinitepay_oneoff_orders(slot)
 where state <> 'expired_unissued';
create table public.infinitepay_oneoff_credit_lots (
 order_id uuid primary key references public.infinitepay_oneoff_orders(id),
 user_id uuid not null unique,
 starting_minutes integer not null check(starting_minutes in (820,1630)),
 remaining_minutes numeric not null check(remaining_minutes between 0 and starting_minutes),
 expires_at timestamptz, -- NULL = no credit expiry; unrelated to the payment link
 suspended_at timestamptz
);
alter table public.infinitepay_oneoff_terms enable row level security;
alter table public.infinitepay_oneoff_orders enable row level security;
alter table public.infinitepay_oneoff_credit_lots enable row level security;
revoke all on public.infinitepay_oneoff_terms,public.infinitepay_oneoff_orders,public.infinitepay_oneoff_credit_lots
 from public,anon,authenticated,service_role;
grant select on public.infinitepay_oneoff_terms,public.infinitepay_oneoff_orders,public.infinitepay_oneoff_credit_lots to service_role;

create function public.infinitepay_oneoff_reserve(p_user uuid,p_offer text,p_handle text,p_terms_version text)
returns jsonb language plpgsql security definer set search_path='' as $$
declare o public.infinitepay_oneoff_orders%rowtype; slot_n integer; credit_days_n integer; at_lock timestamptz;
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized'; end if;
 if p_user is null or p_offer is null or p_offer not in ('essencial','creator')
   or p_handle is null or p_handle !~ '^[a-z0-9][a-z0-9-]{2,63}$'
 then raise exception 'invalid one-off offer'; end if;
 perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended('rabbit-infinite-oneoff-launch-v1',0));
 at_lock := pg_catalog.clock_timestamp();
 -- Same lock as claim_issue. Once a claim wins, even an unknown provider
 -- outcome survives expiry pending reconciliation.
 update public.infinitepay_oneoff_orders set state='expired_unissued'
  where state='reserved' and valid_until<=at_lock;
 select * into o from public.infinitepay_oneoff_orders
  where user_id=p_user and state<>'expired_unissued';
 if found then
  if o.offer is distinct from p_offer or o.handle is distinct from p_handle
    or o.terms_version is distinct from p_terms_version
  then return jsonb_build_object('conflict',true); end if;
  return to_jsonb(o);
 end if;
 select t.credit_days into credit_days_n from public.infinitepay_oneoff_terms t where t.version=p_terms_version;
 if not found then return jsonb_build_object('terms_unavailable',true); end if;
 select s into slot_n from pg_catalog.generate_series(1,20) s where not exists
   (select 1 from public.infinitepay_oneoff_orders os
    where os.slot=s and os.state<>'expired_unissued') order by s limit 1;
 if slot_n is null then
  if (select count(*) from public.infinitepay_oneoff_orders where state='settled')=20
  then return jsonb_build_object('sold_out',true); end if;
  return jsonb_build_object('capacity_held',true);
 end if;
 insert into public.infinitepay_oneoff_orders(user_id,slot,offer,amount_cents,minutes,handle,
  order_ref,created_at,valid_until,terms_version,credit_days)
 values(p_user,slot_n,p_offer,case p_offer when 'essencial' then 10000 else 15000 end,
  case p_offer when 'essencial' then 820 else 1630 end,p_handle,
  'rabbit-infinite-oneoff-'||pg_catalog.replace(pg_catalog.gen_random_uuid()::text,'-',''),at_lock,at_lock+interval '40 minutes',p_terms_version,credit_days_n)
 returning * into o;
 return to_jsonb(o);
end $$;

-- Claim once. A timeout is not evidence that InfinitePay did not create a link.
create function public.infinitepay_oneoff_claim_issue(p_order uuid,p_user uuid)
returns boolean language plpgsql security definer set search_path='' as $$
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized'; end if;
 perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended('rabbit-infinite-oneoff-launch-v1',0));
 update public.infinitepay_oneoff_orders set state='issuing'
 where id=p_order and user_id=p_user and state='reserved' and valid_until>pg_catalog.clock_timestamp()+interval '5 minutes';
 return found;
end $$;

create function public.infinitepay_oneoff_bind_link(p_order uuid,p_user uuid,p_url text)
returns boolean language plpgsql security definer set search_path='' as $$
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized'; end if;
 if p_url is null or length(p_url)>1000 or p_url !~ '^https://buy\.infinitepay\.io/[^[:space:]]+$'
    or pg_catalog.strpos(p_url,pg_catalog.chr(92))>0 or pg_catalog.strpos(p_url,'#')>0
 then raise exception 'invalid checkout URL'; end if;
 update public.infinitepay_oneoff_orders set link_url=p_url,state='pending'
 where id=p_order and user_id=p_user and state='issuing';
 return found;
end $$;

create function public.infinitepay_oneoff_settle(p_ref text,p_handle text,p_transaction text,
  p_invoice text,p_amount integer)
returns jsonb language plpgsql security definer set search_path='' as $$
declare o public.infinitepay_oneoff_orders%rowtype; verified_at timestamptz;
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized'; end if;
 if p_transaction is null or p_transaction !~ '^[A-Za-z0-9_-]{3,160}$'
  or p_invoice is null or p_invoice !~ '^[A-Za-z0-9_-]{3,160}$' then raise exception 'invalid payment proof'; end if;
 select * into o from public.infinitepay_oneoff_orders where order_ref=p_ref for update;
 if not found or o.handle is distinct from p_handle or o.amount_cents is distinct from p_amount
 then return jsonb_build_object('ignored',true); end if;
 if o.state='settled' then
   if o.transaction_nsu=p_transaction and o.invoice_slug=p_invoice then return jsonb_build_object('duplicate',true); end if;
   return jsonb_build_object('review',true);
 end if;
 if o.state='expired_unissued' then return jsonb_build_object('ignored',true); end if;
 if o.state<>'pending' then return jsonb_build_object('review',true); end if;
 verified_at := pg_catalog.clock_timestamp();
 update public.infinitepay_oneoff_orders set state='settled',transaction_nsu=p_transaction,
  invoice_slug=p_invoice,confirmed_at=verified_at where id=o.id;
 insert into public.infinitepay_oneoff_credit_lots(order_id,user_id,starting_minutes,remaining_minutes,expires_at)
 values(o.id,o.user_id,o.minutes,o.minutes,verified_at+nullif(o.credit_days,0)*interval '24 hours');
 return jsonb_build_object('granted',true,'minutes',o.minutes);
end $$;
-- An owner's copy remains retrievable after the checkout link or credits
-- expire. Never emit provider tokens, URLs, identifiers or other buyer data.
create function public.infinitepay_oneoff_summary(p_user uuid,p_ref text)
returns jsonb language plpgsql stable security definer set search_path='' as $$
declare summary jsonb;
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized' using errcode='42501'; end if;
 select jsonb_build_object('order_ref',o.order_ref,'offer',o.offer,'state',o.state,
  'price_cents',o.amount_cents,'minutes',o.minutes,'terms_version',o.terms_version,
  'terms_text',t.terms_text,'post_expiry_text',t.post_expiry_text,'credit_days',o.credit_days,
  'confirmed_at',o.confirmed_at,'expires_at',o.confirmed_at+nullif(o.credit_days,0)*interval '24 hours')
 into summary from public.infinitepay_oneoff_orders o
 join public.infinitepay_oneoff_terms t on t.version=o.terms_version
 where o.user_id=p_user and o.order_ref=p_ref;
 return summary;
end $$;
revoke execute on function public.infinitepay_oneoff_reserve(uuid,text,text,text),
 public.infinitepay_oneoff_claim_issue(uuid,uuid),public.infinitepay_oneoff_bind_link(uuid,uuid,text),
 public.infinitepay_oneoff_settle(text,text,text,text,integer),
 public.infinitepay_oneoff_summary(uuid,text) from public,anon,authenticated,service_role;
grant execute on function public.infinitepay_oneoff_reserve(uuid,text,text,text),
 public.infinitepay_oneoff_claim_issue(uuid,uuid),public.infinitepay_oneoff_bind_link(uuid,uuid,text),
 public.infinitepay_oneoff_settle(text,text,text,text,integer),
 public.infinitepay_oneoff_summary(uuid,text) to service_role;
commit;
