import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
const { PGlite } = await import(pathToFileURL(process.env.RABBIT_PGLITE_MODULE).href);
const db = new PGlite();
const owner='11111111-1111-4111-8111-111111111111';
const other='22222222-2222-4222-8222-222222222222';
const draft='33333333-3333-4333-8333-333333333333';
const old='44444444-4444-4444-8444-444444444444';
const base=owner+'/'+draft+'/source.mp4/part-';
try {
  await db.exec(`
    CREATE ROLE authenticated;
    CREATE SCHEMA auth; CREATE SCHEMA storage;
    CREATE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql STABLE AS
      $$SELECT nullif(current_setting('test.owner_id',true),'')::uuid$$;
    CREATE TABLE public.projects(id uuid PRIMARY KEY,user_id uuid,status text,lower_media_ext text,
      source_size_bytes integer CHECK(source_size_bytes BETWEEN 1024 AND 200000000),
      lower_size_bytes integer CHECK(lower_size_bytes BETWEEN 1 AND 200000000));
    CREATE TABLE public.subscriptions (user_id uuid,status text,period_end timestamptz);
    CREATE TABLE storage.objects(bucket_id text,name text);
    ALTER TABLE storage.objects ENABLE ROW LEVEL SECURITY;
    GRANT USAGE ON SCHEMA storage, auth TO authenticated;
    GRANT SELECT ON public.projects, public.subscriptions TO authenticated;
    GRANT INSERT ON storage.objects TO authenticated;
    INSERT INTO public.projects VALUES('${old}','${owner}','draft',NULL,200000000,NULL);
    INSERT INTO public.subscriptions VALUES('${owner}','active',now()+interval '1 day'),('${other}','active',now()+interval '1 day');
  `);
  const prior=readFileSync('sql/pro_minutes_and_large_uploads.sql','utf8');
  await db.exec(prior.slice(prior.indexOf('create policy upload_declared_project_parts'),prior.indexOf('alter table public.edit_jobs')));
  await db.exec(readFileSync('sql/studio_original_2gb.sql','utf8'));
  assert.deepEqual((await db.query(`SELECT source_size_bytes::text AS n FROM public.projects WHERE id='${old}'`)).rows,[{n:'200000000'}]);
  await db.query('INSERT INTO public.projects VALUES ($1,$2,$3,$4,$5,$6)',[draft,owner,'draft','mp4',2000000000,200000000]);
  for (const [column,value] of [['source_size_bytes',2000000001],['lower_size_bytes',200000001]]) {
    await assert.rejects(db.query(`UPDATE public.projects SET ${column}=$1 WHERE id=$2`,[value,draft]), /check constraint/);
  }
  const asUser=async who=>db.exec(`RESET ROLE; SET ROLE authenticated; SET test.owner_id='${who}';`);
  const put=(name,bucket='project-upload-parts')=>db.query('INSERT INTO storage.objects VALUES ($1,$2)',[bucket,name]);
  await asUser(owner);
  for(let i=0;i<63;i++)await put(base+i);
  await assert.rejects(put(base+63), /row-level security/);
  await assert.rejects(put(base+'62-copy'), /row-level security/);
  await assert.rejects(put(base+'00'), /row-level security/);
  await assert.rejects(put(base+0,'other-bucket'), /row-level security/);
  await put(owner+'/'+draft+'/bottom.mp4/part-6');
  await assert.rejects(put(owner+'/'+draft+'/bottom.mp4/part-7'), /row-level security/);
  await asUser(other);
  await assert.rejects(put(base+0), /row-level security/);
  await db.exec(`RESET ROLE; UPDATE public.projects SET status='uploaded' WHERE id='${draft}'`);
  await asUser(owner);
  await assert.rejects(put(base+0), /row-level security/);
  console.log('2 GB integer and existing metadata preserved; 63 parts accepted and isolation verified.');
} finally {
  await db.close();
}
