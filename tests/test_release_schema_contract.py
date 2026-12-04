"""Offline integration check for the read-only release-contract SQL.

Use Node and pinned @electric-sql/pglite@0.4.3. Set RABBIT_PGLITE_MODULE to the
absolute path of its dist/index.js. No database URLs, credentials or network
access are used by this test; it uses fabricated tables and PGlite memory.
"""
import os
from pathlib import Path
import shutil
import subprocess
import unittest


FIXTURE = r'''
import { pathToFileURL } from 'node:url';
const { PGlite } = await import(pathToFileURL(process.env.RABBIT_PGLITE_MODULE).href);
import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';
const db=new PGlite();
const sql=readFileSync('./sql/verify_release_schema.sql','utf8');
await db.exec(`
    CREATE ROLE anon;
    CREATE ROLE authenticated;
    CREATE ROLE service_role;
    CREATE SCHEMA auth;
    CREATE SCHEMA storage;
    CREATE TABLE auth.users(id UUID PRIMARY KEY);
    CREATE TABLE storage.objects(bucket_id TEXT,name TEXT);
    CREATE TABLE storage.buckets(id TEXT PRIMARY KEY, public BOOLEAN, file_size_limit BIGINT);
    ALTER TABLE storage.objects ENABLE ROW LEVEL SECURITY;
    ALTER TABLE storage.buckets ENABLE ROW LEVEL SECURITY;
    CREATE FUNCTION auth.uid() RETURNS UUID LANGUAGE SQL AS $$ SELECT NULL::UUID $$;
    CREATE FUNCTION storage.foldername(name TEXT) RETURNS TEXT[] LANGUAGE SQL AS $$ SELECT string_to_array(name, '/') $$;
    CREATE POLICY originals_insert ON storage.objects FOR INSERT TO authenticated WITH CHECK (bucket_id='videos-originais' AND (storage.foldername(name))[1]=auth.uid()::text);
    CREATE POLICY originals_read ON storage.objects FOR SELECT TO authenticated USING (bucket_id='videos-originais' AND (storage.foldername(name))[1]=auth.uid()::text);
    CREATE POLICY originals_delete ON storage.objects FOR DELETE TO authenticated USING (bucket_id='videos-originais' AND (storage.foldername(name))[1]=auth.uid()::text);
    CREATE POLICY outputs_storage_read ON storage.objects FOR SELECT TO authenticated USING (bucket_id='videos-editados' AND (storage.foldername(name))[1]=auth.uid()::text);
    INSERT INTO storage.buckets VALUES ('videos-originais',FALSE,52428800),('videos-editados',FALSE,52428800);
`);
const tables=['plan_catalog','projects','edit_jobs','video_outputs','credit_wallets','credit_ledger','subscriptions','payment_claims','studio_conversations','studio_messages','worker_heartbeats','checkout_orders','abacate_orders','abacate_receipts','asaas_qa_orders','asaas_qa_receipts','asaas_qa_subscription_links','asaas_qa_cycles'];
for(const table of tables) await db.exec(`CREATE TABLE public.${table}(id BIGINT); ALTER TABLE public.${table} ENABLE ROW LEVEL SECURITY;`);
const funcs=['enqueue_editorial_job(uuid,uuid,integer,integer)','claim_next_edit_job()','reserve_job_minutes(uuid,numeric)','refund_failed_job(uuid)','fail_stale_edit_jobs()','record_asaas_qa_event(text,text,text)','record_asaas_qa_cycle(text,text,text,integer,date,text,boolean)','begin_abacate_checkout(uuid,text,text,integer,boolean,text)','reconcile_abacate_subscription(uuid,text,text,text,text,timestamptz,timestamptz,timestamptz,boolean)'];
for(const f of funcs) await db.exec(`
  CREATE FUNCTION public.${f} RETURNS INT LANGUAGE SQL SECURITY ${f.startsWith('begin_abacate_checkout(')?'INVOKER':'DEFINER'} SET search_path TO '' AS $$ SELECT 1 $$;
  REVOKE EXECUTE ON FUNCTION public.${f} FROM PUBLIC;
  GRANT EXECUTE ON FUNCTION public.${f} TO service_role;
`);
const report = async()=> (await db.query(sql)).rows;
const pass = await report();
assert.equal(pass.filter(r=>!r.ok).length,0,JSON.stringify(pass.filter(r=>!r.ok)));
await db.exec(`
   UPDATE storage.buckets SET public=TRUE WHERE id='videos-editados';
   ALTER TABLE public.projects DISABLE ROW LEVEL SECURITY;
   GRANT SELECT(id) ON public.asaas_qa_orders TO authenticated;
   GRANT INSERT(id) ON public.credit_wallets TO authenticated;
   DROP TABLE public.studio_messages;
   GRANT EXECUTE ON FUNCTION public.claim_next_edit_job() TO PUBLIC;
   DROP POLICY originals_insert ON storage.objects;
   CREATE POLICY originals_insert ON storage.objects FOR INSERT TO authenticated WITH CHECK (true);
`);
const bad = (await report()).filter(r=>!r.ok).map(r=>r.check_name);
for(const expected of [
  'private bucket with finite positive object limit: videos-editados',
  'RLS active: public.projects',
  'no client table grants: public.asaas_qa_orders',
  'wallet/ledger not writable by clients: credit_wallets',
  'table exists: public.studio_messages',
  'server-only RPC: public.claim_next_edit_job()',
  'storage owner policy shape: originals_insert',
]) assert.ok(bad.includes(expected),expected);
await db.exec(`
   GRANT SELECT(id), UPDATE(id) ON public.checkout_orders TO authenticated;
   GRANT SELECT ON public.credit_wallets TO authenticated;
   GRANT ALL ON public.credit_wallets, public.checkout_orders TO service_role;
`);
const grants=readFileSync('./sql/launch_credit_grants.sql','utf8');
await db.exec(grants);
await db.exec(grants);
const fixed=(await report()).filter(r=>!r.ok).map(r=>r.check_name);
assert.ok(!fixed.includes('no client table grants: public.checkout_orders'));
assert.ok(!fixed.includes('wallet/ledger not writable by clients: credit_wallets'));
const proofs=(await db.query(`select
  has_table_privilege('authenticated','public.credit_wallets','SELECT') as owner_read,
  has_table_privilege('service_role','public.credit_wallets','UPDATE') as service_write,
  has_table_privilege('service_role','public.checkout_orders','INSERT') as service_checkout`)).rows[0];
assert.deepEqual(proofs,{owner_read:true, service_write:true, service_checkout:true});
console.log(JSON.stringify({passing_fixture_checks:pass.length,negative_fixture_failures:bad}));
await db.close();'''


@unittest.skipUnless(os.getenv("RABBIT_PGLITE_MODULE") and shutil.which("node"),
                     "offline fixture requires Node and RABBIT_PGLITE_MODULE")
class ReleaseSchemaContract(unittest.TestCase):
    def test_good_and_drifted_catalog(self):
        root = Path(__file__).resolve().parents[1]
        command = subprocess.run(
            ["node", "--input-type=module"], input=FIXTURE, cwd=root,
            encoding="utf-8", capture_output=True, timeout=60, check=False,
        )
        self.assertEqual(command.returncode, 0, command.stderr or command.stdout)
        self.assertIn('"passing_fixture_checks":72', command.stdout)

