-- Defense in depth: retain existing RLS, owner SELECT access and server-only writes.
-- Run after the base schema exists; no records are changed.
begin;
revoke all privileges on table public.checkout_orders from public, anon, authenticated;
revoke insert, update, delete, truncate, trigger on table
  public.credit_wallets, public.credit_ledger, public.subscriptions
  from public, anon, authenticated;
-- A historical explicit column grant can survive a table-level REVOKE.
do $$
declare rel regclass;
declare cols text;
begin
  foreach rel in array array[
    'public.checkout_orders'::regclass, 'public.credit_wallets'::regclass,
    'public.credit_ledger'::regclass, 'public.subscriptions'::regclass
  ] loop
    select string_agg(quote_ident(attname), ', ' order by attnum) into cols
    from pg_catalog.pg_attribute where attrelid=rel and attnum>0 and not attisdropped;
    if cols is null then raise exception 'Missing release grant columns for %', rel; end if;
    if rel='public.checkout_orders'::regclass then
      execute format('revoke select (%s), insert (%s), update (%s), references (%s) on table %s from public, anon, authenticated',
                     cols, cols, cols, cols, rel);
    else
      execute format('revoke insert (%s), update (%s) on table %s from public, anon, authenticated', cols, cols, rel);
    end if;
  end loop;
end
$$;
commit;
