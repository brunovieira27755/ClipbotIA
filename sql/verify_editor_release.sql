-- Run AFTER queue_failure_recovery.sql and BEFORE deploying the new worker.
-- Read-only. Expect 3 rows and all ok=true; never execute an RPC to test a grant.
with expected(signature) as (
  values ('public.record_editorial_job_failure(uuid,text)'),
         ('public.repair_editorial_job_refunds()'),
         ('public.complete_editorial_job(uuid,jsonb)')
), funcs as (
  select e.signature, p.oid, p.prosecdef, p.proconfig, p.proacl, p.proowner
  from expected e left join pg_catalog.pg_proc p
    on p.oid=pg_catalog.to_regprocedure(e.signature) and p.prokind='f'
)
select signature, coalesce(
  oid is not null and prosecdef and 'search_path=""'=any(proconfig)
  and pg_catalog.has_function_privilege('service_role',oid,'EXECUTE')
  and not pg_catalog.has_function_privilege('anon',oid,'EXECUTE')
  and not pg_catalog.has_function_privilege('authenticated',oid,'EXECUTE')
  and not exists (
    select 1 from pg_catalog.aclexplode(coalesce(proacl,pg_catalog.acldefault('f',proowner))) a
    where a.grantee=0 and a.privilege_type='EXECUTE'
  ), false) as ok
from funcs order by signature;
