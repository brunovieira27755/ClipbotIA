/* Status audit of the unchanged Studio SQL, not a release acceptance pass.
 * Re-run before wiring one-off permissions; replace with positive tests when integrated. */
import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import {pathToFileURL} from "node:url";
const {PGlite}=await import(pathToFileURL(process.env.RABBIT_PGLITE_MODULE));
const read=name=>readFile(new URL("../sql/"+name,import.meta.url),"utf8");
const user="10000000-0000-4000-8000-000000000000";
const project="20000000-0000-4000-8000-000000000000";
const job="30000000-0000-4000-8000-000000000000";
const key=user+"/"+project+"/source.mp4/part-0";
const db=new PGlite();
try {
 await db.exec(`
 create role anon; create role authenticated; create role service_role;
 create schema auth; create schema storage;
 create function auth.role() returns text language sql as $$select current_setting('req.role',true)$$;
 create function auth.uid() returns uuid language sql as $$select current_setting('req.uid')::uuid$$;
 create table public.projects(id uuid,user_id uuid,status text,source_size_bytes integer,lower_size_bytes integer,lower_media_ext text);
 create table public.subscriptions(user_id uuid,status text,period_end timestamptz,plan_code text);
 create table public.credit_wallets(user_id uuid,available_minutes numeric,updated_at timestamptz);
 create table public.credit_ledger(user_id uuid,delta_minutes numeric,reason text);
 create table public.edit_jobs(id uuid,user_id uuid,status text,reserved_minutes numeric default 0,unlimited_minutes boolean default false,started_at timestamptz,progress integer);
 create table public.studio_edit_plans(job_id uuid, approved jsonb);
 create table storage.objects(bucket_id text,name text);
 grant usage on schema auth,storage to authenticated;
 grant select on public.projects, public.subscriptions to authenticated;
 grant insert on storage.objects to authenticated;
 alter table storage.objects enable row level security;
 select set_config('req.role','service_role',false),set_config('req.uid','${user}',false);
 insert into public.projects values ('${project}','${user}','draft',50500000,null,null);
 insert into public.edit_jobs(id,user_id,status) values('${job}','${user}','claimed');
 insert into public.studio_edit_plans values('${job}','[{}]');
 `);
 await db.exec(await read("infinitepay_oneoff_campaign.sql"));
 await db.exec("insert into public.infinitepay_oneoff_terms values ('fixture-30',30,'Condições fictícias da oferta V1.','Política fictícia de download V1.')");
 const sql=await read("pro_minutes_and_large_uploads.sql");
 const review=await read("clipbot_plan_review.sql");
 await db.exec(sql.match(/create policy upload_declared_project_parts[\s\S]*?\n\);/i)[0]);
 await db.exec(sql.match(/CREATE OR REPLACE FUNCTION public.reserve_job_minutes[\s\S]*?\$function\$;/)[0]);
 await db.exec(review.match(/create function public.studio_resume_plan[\s\S]*?end \$\$;/)[0]);
 const one=async(q,params=[])=>(await db.query(q,params)).rows[0].r;
 const o=await one("select public.infinitepay_oneoff_reserve($1,'essencial','rabbit-pj-fixture','fixture-30') as r",[user]);
 assert.equal(await one("select public.infinitepay_oneoff_claim_issue($1,$2) as r",[o.id,user]),true);
 assert.equal(await one("select public.infinitepay_oneoff_bind_link($1,$2,'https://buy.infinitepay.io/fixtures/only') as r",[o.id,user]),true);
 assert.deepEqual(await one("select public.infinitepay_oneoff_settle($1,'rabbit-pj-fixture','txn-only','inv-only',10000) as r",[o.order_ref]),{granted:true,minutes:820});
 await db.exec("set role authenticated");
 const part=()=>db.query("insert into storage.objects values ('project-upload-parts',$1)",[key]);
 await assert.rejects(part(),/row-level security/);
 await db.exec("reset role");
 await assert.rejects(one("select public.reserve_job_minutes($1,1.37) as r",[job]),/inactive subscription/);
 await db.query("update public.edit_jobs set reserved_minutes=1.37 where id=$1",[job]);
 assert.equal(await one("select public.studio_resume_plan($1) as r",[job]),false);
 assert.equal(await one("select remaining_minutes::int as r from public.infinitepay_oneoff_credit_lots where user_id=$1",[user]),820);
 assert.equal(await one("select count(*)::int as r from public.credit_wallets"),0);

 // Existing subscription is a positive control for the exact same owned part and RPCs.
 await db.query("insert into public.subscriptions values($1,'active',now()+interval '1 day','essencial')",[user]);
 await db.query("insert into public.credit_wallets values($1,320,now())",[user]);
 await db.exec("set role authenticated");
 await part();
 await db.exec("reset role");
 assert.equal(await one("select public.studio_resume_plan($1) as r",[job]),true);
 await db.query("update public.edit_jobs set status='claimed',reserved_minutes=0 where id=$1",[job]);
 assert.equal((await one("select public.reserve_job_minutes($1,1.37) as r",[job])).minutes,1.37);
 assert.equal(await one("select available_minutes::float as r from public.credit_wallets"),318.63);
 assert.equal(await one("select remaining_minutes::int as r from public.infinitepay_oneoff_credit_lots where user_id=$1",[user]),820);
 console.log("Verified baseline: only the subscription passes multipart, reserve and resume; one-off lot untouched.");
} finally {await db.close();}
