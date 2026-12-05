import {pathToFileURL} from "node:url";
const {PGlite} = await import(pathToFileURL(process.env.RABBIT_PGLITE_MODULE).href);
import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
const db = new PGlite();
await db.exec(`
create role anon; create role authenticated; create role service_role;
create schema auth;
create function auth.role() returns text language sql stable as $$select current_setting('request.jwt.claim.role', true)$$;
create table public.projects (
 id uuid primary key, user_id uuid not null, status text not null, updated_at timestamptz not null default now(),
 unique(id,user_id)
);
create table public.edit_jobs (
 id uuid primary key, user_id uuid not null, project_id uuid not null,
 status text not null, reserved_minutes numeric default 0, requested_clips int not null default 2,
 progress int not null default 0, error_message text, finished_at timestamptz,
 created_at timestamptz not null default now(), foreign key(project_id,user_id) references public.projects(id,user_id)
);
create table public.credit_wallets (user_id uuid primary key, available_minutes numeric not null, updated_at timestamptz not null default now());
create table public.credit_ledger (user_id uuid not null, delta_minutes numeric not null check (delta_minutes <> 0), reason text not null);
create table public.video_outputs (job_id uuid not null, user_id uuid not null, project_id uuid not null, storage_path text unique not null, duration_seconds numeric not null);
create function public.refund_failed_job(p_job_id uuid) returns jsonb language plpgsql security definer set search_path to '' as $$
declare j public.edit_jobs%rowtype;
begin
 select * into j from public.edit_jobs where id=p_job_id for update;
 if not found then raise exception 'unknown job'; end if;
 if j.reserved_minutes <= 0 or j.status <> 'failed' then return jsonb_build_object('status','nothing_to_refund'); end if;
 update public.credit_wallets set available_minutes=available_minutes+j.reserved_minutes,updated_at=now() where user_id=j.user_id;
 insert into public.credit_ledger(user_id,delta_minutes,reason) values(j.user_id,j.reserved_minutes,'Estorno do job falho '||p_job_id::text);
 update public.edit_jobs set reserved_minutes=0 where id=p_job_id;
 return jsonb_build_object('status','refunded');
end $$;
create function public.reject_test_refund() returns trigger language plpgsql as $$
begin
 if current_setting('test.reject_refund',true)='yes' then raise exception 'fixture ledger write failure'; end if;
 return new;
end $$;
create trigger fixture_failure before insert on public.credit_ledger for each row execute function public.reject_test_refund();
`);
const sql=readFileSync('sql/queue_failure_recovery.sql','utf8');
await db.exec(sql); await db.exec(sql);
const one = async(q,p=[]) => (await db.query(q,p)).rows[0];
assert.equal((await one("select has_function_privilege('authenticated','public.record_editorial_job_failure(uuid,text)','EXECUTE') as x")).x,false);
assert.equal((await one("select has_function_privilege('anon','public.repair_editorial_job_refunds()','EXECUTE') as x")).x,false);
assert.equal((await one("select has_function_privilege('authenticated','public.complete_editorial_job(uuid,jsonb)','EXECUTE') as x")).x,false);
assert.equal((await one("select has_function_privilege('service_role','public.complete_editorial_job(uuid,jsonb)','EXECUTE') as x")).x,true);
await assert.rejects(db.query("select public.repair_editorial_job_refunds()"),/not authorized/);
await db.exec("set request.jwt.claim.role='service_role'");
const uid = '00000000-0000-0000-0000-000000000001';
const pid = i => '00000000-0000-0000-0001-' + String(i).padStart(12,'0');
const jid = i => '00000000-0000-0000-0002-' + String(i).padStart(12,'0');
const add = async(i,state,reservation=2,projectState='processing',owner=uid) => {
 await db.query("insert into public.projects(id,user_id,status) values ($1,$2,$3)",[pid(i),owner,projectState]);
 await db.query("insert into public.edit_jobs(id,user_id,project_id,status,reserved_minutes) values ($1,$2,$3,$4,$5)",[jid(i),owner,pid(i),state,reservation]);
};
const state = i => one("select j.status,j.reserved_minutes,p.status project,j.error_message from edit_jobs j join projects p on p.id=j.project_id where j.id=$1",[jid(i)]);
const fail = (i,msg='processing') => one("select public.record_editorial_job_failure($1,$2) result",[jid(i),msg]);
const publish = (i,items) => one("select public.complete_editorial_job($1,$2) result",[jid(i),JSON.stringify(items)]);
const wallet = async () => Number((await one("select available_minutes from credit_wallets where user_id=$1",[uid])).available_minutes);
const count = async (name) => (await one("select count(*)::int n from "+name)).n;
const sweep = async () => (await one("select public.repair_editorial_job_refunds() n")).n;
await db.query("insert into credit_wallets(user_id,available_minutes) values ($1,10)",[uid]);
await add(1,'processing');
await db.exec("set test.reject_refund='yes'");
await assert.rejects(fail(1),/fixture ledger write failure/);
assert.deepEqual(await state(1),{status:'processing',reserved_minutes:'2',project:'processing',error_message:null});
assert.equal(await wallet(),10);
await db.exec("set test.reject_refund='no'");
assert.equal((await fail(1,'unexpected data not shown')).result.refund.status,'refunded');
assert.equal((await state(1)).error_message,'Não foi possível concluir a edição. Tente novamente.');
assert.equal((await state(1)).project,'failed');
assert.equal(await wallet(),12);
await fail(1);
assert.equal(await wallet(),12);
assert.equal(await count('credit_ledger'),1);
await add(2,'completed',3,'completed');
assert.equal((await fail(2)).result.status,'not_active');
assert.equal((await state(2)).reserved_minutes,'3');
await add(3,'processing');
const refs=[1,2].map(n=>({storage_path:`${uid}/${pid(3)}/${jid(3)}/cut_${n}.mp4`,duration_seconds:80}));
await assert.rejects(publish(3,[refs[0],{...refs[1],storage_path:'fixture/path/invalid.mp4'}]),/invalid output/);
assert.equal(await count('video_outputs'),0);
assert.equal((await state(3)).status,'processing');
assert.equal((await publish(3,refs)).result.status,'completed');
assert.equal((await publish(3,refs)).result.status,'completed');
assert.equal(await count('video_outputs'),2);
assert.equal((await state(3)).project,'completed');
assert.equal((await fail(3)).result.status,'not_active');
assert.equal((await publish(1,refs)).result.status,'not_active');
await add(4,'failed',2,'processing','00000000-0000-0000-0000-000000000004');
for(let i=5;i<31;i++) await add(i,'failed');
assert.equal(await sweep(),25);
assert.equal(await sweep(),1);
assert.equal(await sweep(),0);
assert.equal(await wallet(),64);
assert.equal((await state(4)).reserved_minutes,'2');
console.log('PASS: repeat migration, grants/role, ledger failure rollback, safe error category, retry idempotency, no terminal rewrite, all-or-nothing outputs, bounded legacy sweep, preserve missing-wallet reservation.');
await db.exec(`
create schema storage;
create table storage.buckets(id text primary key,name text,public boolean,file_size_limit bigint,allowed_mime_types text[]);
create table storage.objects(bucket_id text,name text);
create function auth.uid() returns uuid language sql stable as $$select null::uuid$$;
alter table projects add lower_media_ext text;
alter table edit_jobs add started_at timestamptz;
create table subscriptions(user_id uuid,plan_code text,status text,period_end timestamptz);
create table plan_catalog(code text primary key,display_name text,included_minutes numeric not null,updated_at timestamptz);
create table abacate_orders(id uuid,plan_code text,state text,included_minutes numeric not null);
create table payment_claims(id uuid);
create table checkout_orders(id uuid);
insert into plan_catalog values('essencial','Essencial',120,now()),('creator','Creator',230,now()),('studio','Studio',480,now());
`);
await db.exec(readFileSync('sql/pro_minutes_and_large_uploads.sql','utf8'));
assert.deepEqual((await db.query('select included_minutes::int as mins from plan_catalog order by code')).rows.map(x=>x.mins),[430,320,null]);
await add(40,'claimed',0);
await db.query("insert into subscriptions values($1,'studio','active',now()+interval '1 day')",[uid]);
const reserve = (i,minutes) => one("select reserve_job_minutes($1,$2) result",[jid(i),minutes]);
const before = await wallet();
assert.equal((await reserve(40,479)).result.unlimited,true);
assert.equal((await publish(40,[{storage_path:`${uid}/${pid(40)}/${jid(40)}/cut_1.mp4`,duration_seconds:80}])).result.status,'completed');
await add(41,'claimed',0);
await reserve(41,479);
await fail(41);
assert.equal(await wallet(),before);
await add(42,'claimed',0);
await db.exec("update subscriptions set period_end=now()-interval '1 day'");
await assert.rejects(reserve(42,4),/inactive subscription/);
await db.query("insert into subscriptions values($1,'creator','active',now()+interval '1 day')",[uid]);
await assert.rejects(reserve(42,479),/insufficient minutes/);
await reserve(42,4);
assert.equal(await wallet(),before-4);
await fail(42);
assert.equal(await wallet(),before);
console.log('PASS current allowances, unlimited reservations and completion, expiry, metered debits and refunds.');
await db.close();
