/* Isolated ledger acceptance: no live worker, subscription, provider or storage. */
import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import {pathToFileURL} from "node:url";
const {PGlite}=await import(pathToFileURL(process.env.RABBIT_PGLITE_MODULE));
const db=new PGlite();
const id=n=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0");
try {
 await db.exec(`create role anon; create role authenticated; create role service_role; create schema auth;
   create function auth.role() returns text language sql as $$select current_setting('req.role',true)$$;
   create table public.edit_jobs(id uuid primary key,user_id uuid not null,status text not null,
     reserved_minutes numeric default 0,unlimited_minutes boolean default false);`);
 for (const f of ["infinitepay_oneoff_campaign.sql","infinitepay_oneoff_studio_ledger.sql"])
   await db.exec(await readFile(new URL("../sql/"+f,import.meta.url),"utf8"));
 const rpc=async(name,args)=>(await db.query(
  `select public.infinitepay_oneoff_${name}(${args.map((_,i)=>"$"+(i+1)).join(",")}) as r`,args)).rows[0].r;
 await db.exec("select set_config('req.role','service_role',false); insert into public.infinitepay_oneoff_terms values ('fixture-30',30)");
 const mint=async (user,offer,n)=>{
  const o=await rpc("reserve",[user,offer,"rabbit-pj-fixture","fixture-30"]);
  assert.equal(await rpc("claim_issue",[o.id,user]),true);
  assert.equal(await rpc("bind_link",[o.id,user,"https://buy.infinitepay.io/test/fixture-"+n]),true);
  assert.equal((await rpc("settle",[o.order_ref,o.handle,"fixture-txn-"+n,"fixture-inv-"+n,o.amount_cents])).granted,true);
  return o;
 };
 const a=await mint(id(1),"essencial",1), b=await mint(id(2),"creator",2);
 const job=async(n,u,status="claimed",reserved=0)=>db.query("insert into public.edit_jobs(id,user_id,status,reserved_minutes) values($1,$2,$3,$4)",[id(n),id(u),status,reserved]);
 const state=async(n,s)=>db.query("update public.edit_jobs set status=$1 where id=$2",[s,id(n)]);
 const lot=async o=>(await db.query("select remaining_minutes::float8 as balance,expires_at::text,suspended_at::text from public.infinitepay_oneoff_credit_lots where order_id=$1",[o.id])).rows[0];
 const debit=(i,m)=>rpc("debit_job",[id(i),m]);
 const done=i=>rpc("finalize_job_debit",[id(i)]);
 await job(10,1);await job(11,1);await job(12,9);await job(13,1,"claimed",3);await job(14,2);
 await job(15,1,"queued");
 await db.exec("set role authenticated");
 await assert.rejects(debit(10,2),/permission denied/);
 await db.exec("reset role");
 assert.deepEqual(await debit(10,1.371),{status:"invalid_minutes"});
 assert.deepEqual(await debit(10,"NaN"),{status:"invalid_minutes"});
 assert.deepEqual(await debit(10,1.37),{status:"reserved",replayed:false});
 assert.deepEqual(await debit(10,1.37),{status:"reserved",replayed:true});
 assert.deepEqual(await debit(10,1.38),{status:"conflict"});
 assert.equal((await lot(a)).balance,818.63);
 assert.equal((await lot(b)).balance,1630);
 assert.deepEqual(await debit(11,820),{status:"insufficient"});
 assert.deepEqual(await debit(12,1),{status:"no_active_lot"});
 assert.deepEqual(await debit(13,1),{status:"not_eligible"});
 assert.deepEqual(await debit(15,1),{status:"not_eligible"});
 assert.equal((await done(10)).status,"unresolved");
 await state(10,"completed");
 assert.deepEqual(await done(10),{status:"consumed",replayed:false});
 assert.deepEqual(await done(10),{status:"consumed",replayed:true});
 assert.equal((await lot(a)).balance,818.63);
 assert.deepEqual(await debit(14,71),{status:"reserved",replayed:false});
 await db.query("update public.infinitepay_oneoff_credit_lots set expires_at=now()-interval '1 day',suspended_at=now() where order_id=$1",[b.id]);
 const before=await lot(b);
 await state(14,"failed");
 assert.deepEqual(await done(14),{status:"returned",replayed:false});
 assert.deepEqual(await done(14),{status:"returned",replayed:true});
 assert.deepEqual(await lot(b),{...before,balance:1630});
 await job(16,2);
 assert.deepEqual(await debit(16,1),{status:"no_active_lot"});
 assert.equal((await lot(a)).balance,818.63);
 console.log("PASS: once-only debit, lot isolation, expiration/suspension, no legacy wallet, idempotent return");
} finally{await db.close();}
