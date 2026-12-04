-- Rabbit Design restore contract. Run after restoring the schema in isolated staging.
-- Read-only: emits one pass/fail row per check; never returns records, secrets, or policy bodies.
-- A passing catalog check does not replace two-account and job-recovery integration tests.
-- Run against a Supabase-compatible restore which has the managed storage schema; a missing
-- storage.buckets relation is a hard failure. Fail the gate on SQL errors or any ok=false.
WITH
expected_roles(role_name) AS (
    VALUES ('anon'), ('authenticated'), ('service_role')
),
roles AS (
    SELECT e.role_name, r.oid, r.rolsuper, r.rolbypassrls
    FROM expected_roles e
    LEFT JOIN pg_catalog.pg_roles r ON r.rolname = e.role_name
),
expected_relations(schema_name, rel_name, server_only) AS (
    VALUES
      ('auth',    'users',                       FALSE),
      ('storage', 'objects',                     FALSE),
      ('storage', 'buckets',                     FALSE),
      ('public',  'plan_catalog',                FALSE),
      ('public',  'projects',                    FALSE),
      ('public',  'edit_jobs',                   FALSE),
      ('public',  'video_outputs',              FALSE),
      ('public',  'credit_wallets',             FALSE),
      ('public',  'credit_ledger',              FALSE),
      ('public',  'subscriptions',             FALSE),
      ('public',  'payment_claims',             FALSE),
      ('public',  'studio_conversations',       FALSE),
      ('public',  'studio_messages',            FALSE),
      ('public',  'worker_heartbeats',           TRUE),
      ('public',  'checkout_orders',             TRUE),
      ('public',  'abacate_orders',              TRUE),
      ('public',  'abacate_receipts',            TRUE),
      ('public',  'asaas_qa_orders',             TRUE),
      ('public',  'asaas_qa_receipts',           TRUE),
      ('public',  'asaas_qa_subscription_links', TRUE),
      ('public',  'asaas_qa_cycles',             TRUE)
),
relations AS (
    SELECT e.*, c.oid, c.relrowsecurity
    FROM expected_relations e
    LEFT JOIN pg_catalog.pg_namespace n ON n.nspname = e.schema_name
    LEFT JOIN pg_catalog.pg_class c
      ON c.relname = e.rel_name AND c.relnamespace = n.oid AND c.relkind IN ('r','p')
),
-- Test by signature, not only name; a different overload is not a substitute.
expected_rpc(signature, security_definer) AS (
    VALUES
      ('public.enqueue_editorial_job(uuid,uuid,integer,integer)', TRUE),
      ('public.claim_next_edit_job()', TRUE),
      ('public.reserve_job_minutes(uuid,numeric)', TRUE),
      ('public.refund_failed_job(uuid)', TRUE),
      ('public.fail_stale_edit_jobs()', TRUE),
      ('public.record_asaas_qa_event(text,text,text)', TRUE),
      ('public.record_asaas_qa_cycle(text,text,text,integer,date,text,boolean)', TRUE),
      ('public.begin_abacate_checkout(uuid,text,text,integer,boolean,text)', FALSE),
      ('public.reconcile_abacate_subscription(uuid,text,text,text,text,timestamptz,timestamptz,timestamptz,boolean)', TRUE)
),
rpcs AS (
    SELECT e.signature, e.security_definer, p.oid, p.prosecdef, p.proconfig
    FROM expected_rpc e
    LEFT JOIN pg_catalog.pg_proc p
      ON p.oid = pg_catalog.to_regprocedure(e.signature) AND p.prokind = 'f'
),
expected_storage_policies (policy_name, operation, bucket_id) AS (
    VALUES
      ('originals_insert', 'INSERT', 'videos-originais'),
      ('originals_read',   'SELECT', 'videos-originais'),
      ('originals_delete', 'DELETE', 'videos-originais'),
      ('outputs_storage_read', 'SELECT', 'videos-editados')
),
checks AS (
    SELECT 'role exists: ' || role_name AS check_name,
           oid IS NOT NULL AS ok
    FROM roles
    UNION ALL
    SELECT 'client role constrained: ' || role_name,
           COALESCE(NOT rolsuper AND NOT rolbypassrls, FALSE)
    FROM roles
    WHERE role_name IN ('anon','authenticated')
    UNION ALL
    SELECT 'table exists: ' || schema_name || '.' || rel_name, oid IS NOT NULL
    FROM relations
    UNION ALL
    -- Hosted auth.users is managed by Supabase; this verifies RLS on app and storage tables.
    SELECT 'RLS active: ' || schema_name || '.' || rel_name, COALESCE(relrowsecurity, FALSE)
    FROM relations
    WHERE schema_name IN ('public','storage')
    UNION ALL
    SELECT 'no client table grants: ' || t.schema_name || '.' || t.rel_name,
           COALESCE(t.oid IS NOT NULL AND COUNT(r.oid) = 2 AND NOT BOOL_OR(
             pg_catalog.has_table_privilege(r.oid,t.oid,
               'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER')
             OR pg_catalog.has_any_column_privilege(r.oid,t.oid,
               'SELECT, INSERT, UPDATE, REFERENCES')
           ), FALSE)
    FROM relations t
    CROSS JOIN roles r
    WHERE t.server_only AND r.role_name IN ('anon','authenticated')
    GROUP BY t.schema_name,t.rel_name,t.oid
    UNION ALL
    SELECT 'wallet/ledger not writable by clients: ' || t.rel_name,
           COALESCE(t.oid IS NOT NULL AND COUNT(r.oid) = 2 AND NOT BOOL_OR(
             pg_catalog.has_table_privilege(r.oid,t.oid,
               'INSERT, UPDATE, DELETE, TRUNCATE, TRIGGER')
             OR pg_catalog.has_any_column_privilege(r.oid,t.oid,'INSERT, UPDATE')
           ), FALSE)
    FROM relations t
    CROSS JOIN roles r
    WHERE t.schema_name = 'public' AND t.rel_name IN ('credit_wallets','credit_ledger','subscriptions')
      AND r.role_name IN ('anon','authenticated')
    GROUP BY t.rel_name,t.oid
    UNION ALL
    SELECT 'private bucket with finite positive object limit: ' || e.bucket_id,
           COALESCE(NOT b.public AND b.file_size_limit > 0, FALSE)
    FROM (VALUES ('videos-originais'), ('videos-editados')) e(bucket_id)
    LEFT JOIN storage.buckets b ON b.id = e.bucket_id
    UNION ALL
    -- Presence/shape check only. SQL text matching does not establish authorization semantics.
    SELECT 'storage owner policy shape: ' || e.policy_name,
           EXISTS(
             SELECT 1 FROM pg_catalog.pg_policies p
             CROSS JOIN LATERAL (
                 SELECT lower(CASE WHEN e.operation = 'INSERT' THEN p.with_check ELSE p.qual END) AS predicate
             ) shape
             WHERE p.schemaname = 'storage' AND p.tablename = 'objects'
               AND p.policyname = e.policy_name AND p.cmd = e.operation
               AND p.roles = ARRAY['authenticated'::name]
               AND position('auth.uid()' IN shape.predicate) > 0
               AND position('storage.foldername(' IN shape.predicate) > 0
               AND position(quote_literal(e.bucket_id) IN shape.predicate) > 0
           )
    FROM expected_storage_policies e
    UNION ALL
    SELECT 'server-only RPC: ' || x.signature,
           COALESCE(
             x.oid IS NOT NULL AND x.prosecdef = x.security_definer
               AND 'search_path=""' = ANY(x.proconfig)
               AND COUNT(r.oid) = 3
               AND BOOL_AND(COALESCE(
                 pg_catalog.has_function_privilege(r.oid,x.oid,'EXECUTE') = (r.role_name = 'service_role'),
                 FALSE
               )),
             FALSE
           )
    FROM rpcs x
    CROSS JOIN roles r
    GROUP BY x.signature,x.security_definer,x.oid,x.prosecdef,x.proconfig
)
SELECT check_name, ok FROM checks ORDER BY check_name;
