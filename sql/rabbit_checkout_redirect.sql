begin;
alter table public.infinitepay_oneoff_orders
 add column checkout_recovery text check (checkout_recovery in ('authorized','used'));

create function public.rabbit_checkout_claim_recovery(p_order uuid,p_user uuid)
returns boolean language plpgsql security definer set search_path='' as $$
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized'; end if;
 perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended('rabbit-infinite-oneoff-launch-v1',0));
 update public.infinitepay_oneoff_orders set checkout_recovery='used'
 where id=p_order and user_id=p_user and checkout_attempt is not null
   and state='issuing' and checkout_recovery='authorized' and link_url is null
   and transaction_nsu is null and invoice_slug is null
   and valid_until>pg_catalog.clock_timestamp()+interval '5 minutes';
 return found;
end $$;
revoke all on function public.rabbit_checkout_claim_recovery(uuid,uuid) from public,anon,authenticated,service_role;
grant execute on function public.rabbit_checkout_claim_recovery(uuid,uuid) to service_role;

create or replace function public.infinitepay_oneoff_bind_link(p_order uuid,p_user uuid,p_url text)
returns boolean language plpgsql security definer set search_path='' as $$
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized'; end if;
 if p_url is null or length(p_url)>1000 or p_url !~ '^https://(buy|checkout)\.infinitepay\.io/[^[:space:]]+$'
    or pg_catalog.strpos(p_url,pg_catalog.chr(92))>0 or pg_catalog.strpos(p_url,'#')>0
 then raise exception 'invalid checkout URL'; end if;
 update public.infinitepay_oneoff_orders set link_url=p_url,state='pending'
 where id=p_order and user_id=p_user and state='issuing';
 return found;
end $$;

commit;
