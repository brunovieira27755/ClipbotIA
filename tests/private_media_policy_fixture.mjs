import {pathToFileURL} from 'node:url';
import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
const {PGlite}=await import(pathToFileURL(process.env.RABBIT_PGLITE_MODULE).href);
const db=new PGlite();
await db.exec(`
create role anon; create role authenticated; create role service_role bypassrls;
create schema auth; create schema storage;
create function auth.uid() returns uuid language sql stable as $$select nullif(current_setting('request.jwt.claim.sub', true),'')::uuid$$;
create function storage.foldername(name text) returns text[] language sql immutable as $$select (string_to_array(name,'/'))[:cardinality(string_to_array(name,'/'))-1]$$;
create table public.projects (id uuid primary key, user_id uuid not null, source_path text, status text not null);
alter table public.projects enable row level security;
create policy projects_read on public.projects for select to authenticated using (auth.uid()=user_id);
create table storage.objects (bucket_id text not null,name text not null,primary key(bucket_id,name));
alter table storage.objects enable row level security;
-- Simulates the existing permissive project/user draft insert boundaries.
create policy legacy_own on storage.objects for insert to authenticated with check (
  (storage.foldername(name))[1]=auth.uid()::text and exists (
    select 1 from public.projects p where p.user_id=auth.uid() and p.id::text=(storage.foldername(name))[2] and p.status='draft'
  )
);
grant usage on schema auth,storage to anon, authenticated,service_role;
grant select on public.projects to authenticated;
grant insert on storage.objects to authenticated,service_role,anon;
`);
const migration=readFileSync('sql/rabbit_private_media_v2_policy.sql','utf8');
await db.exec(migration);await db.exec(migration);
const owner='11111111-1111-4111-8111-111111111111',other='22222222-2222-4222-8222-222222222222';
const legacy='33333333-3333-4333-8333-333333333333',newId='44444444-4444-4444-8444-444444444444';
const p=(id,asset)=>`${owner}/${id}/${asset}`;
await db.query('insert into projects values ($1,$2,$3,$4),($5,$2,$6,$4)',[legacy,owner,p(legacy,'source.mp4'),'draft',newId,p(newId,'source-railway-v2.mp4')]);
await db.exec(`set role authenticated; set request.jwt.claim.sub='${owner}'`);
const insert=(bucket,path)=>db.query('insert into storage.objects(bucket_id,name) values ($1,$2)',[bucket,path]);
const media=[['videos-originais','source.mp4'],['project-upload-parts','source.mp4/part-0'],['project-lower-media','bottom.mp4'],['project-soundtracks','music.mp3']];
for(const [bucket,asset] of media){
  await insert(bucket,p(legacy,asset));
  await assert.rejects(insert(bucket,p(newId,asset)),/row-level security/);
}
await db.exec(`reset role; set role authenticated; set request.jwt.claim.sub='${other}'`);
await assert.rejects(insert('videos-originais',p(legacy,'another.mp4')),/row-level security/);
await assert.rejects(insert('videos-originais',p(newId,'another.mp4')),/row-level security/);
await db.exec('reset role; set role anon');
await assert.rejects(insert('videos-originais',p(legacy,'unauth.mp4')),/row-level security/);
await db.exec('reset role; set role service_role');
await insert('videos-originais',p(newId,'server-fixture.mp4'));
await db.close();
console.log('PASS: repeat policy migration; legacy owner insert allowed; all four S3-draft legacy insert paths denied; second user and anon denied; service_role unaffected.');
