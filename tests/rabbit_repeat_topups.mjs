import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import {randomUUID} from "node:crypto";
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
 create table public.projects(id uuid,user_id uuid,status text,source_size_bytes integer,lower_size_bytes integer,lower_media_ext text,music_bytes integer,updated_at timestamptz);
 create table public.subscriptions(user_id uuid,status text,period_end timestamptz,plan_code text);
 create table public.credit_wallets(user_id uuid,available_minutes numeric,updated_at timestamptz);
 create table public.credit_ledger(user_id uuid,delta_minutes numeric,reason text);
 create table public.edit_jobs(id uuid,user_id uuid,status text,reserved_minutes numeric default 0,unlimited_minutes boolean default false,started_at timestamptz,progress integer,project_id uuid,requested_clips int default 1,finished_at timestamptz);
 create table public.studio_edit_plans(job_id uuid, user_id uuid, approved jsonb);
 create table public.video_outputs(project_id uuid,user_id uuid,job_id uuid,storage_path text,duration_seconds numeric,editorial_report jsonb);
 create table storage.objects(bucket_id text,name text);
 grant usage on schema auth,storage to authenticated;
 grant select on public.projects, public.subscriptions to authenticated;
 grant insert on storage.objects to authenticated;
 alter table storage.objects enable row level security;
 select set_config('req.role','service_role',false),set_config('req.uid','${user}',false);
 insert into public.projects values ('${project}','${user}','draft',50500000,null,null,null,now());
 insert into public.edit_jobs(id,user_id,status,project_id) values('${job}','${user}','claimed','${project}');
 insert into public.studio_edit_plans values('${job}','${user}','[{}]');
 `);
 await db.exec(await read("infinitepay_oneoff_campaign.sql"));
 await db.exec("insert into public.infinitepay_oneoff_terms values ('fixture-no-expiry',0,'Condições fictícias da oferta V1.','Política fictícia de download V1.')");
 const sql=await read("pro_minutes_and_large_uploads.sql");
 const review=await read("clipbot_plan_review.sql");
 await db.exec(sql.match(/create policy upload_declared_project_parts[\s\S]*?\n\);/i)[0]);
 await db.exec(sql.match(/CREATE OR REPLACE FUNCTION public.reserve_job_minutes[\s\S]*?\$function\$;/)[0]);
 await db.exec(await read("infinitepay_oneoff_studio_ledger.sql"));
 await db.exec(await read("infinitepay_oneoff_studio_enable.sql"));

 const rpc=async(name,...args)=>(await db.query("select public."+name+"("+args.map((_,i)=>"$"+(i+1)).join(",")+") as r",args)).rows[0].r;
 const uuid=n=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0");
 const other=uuid(99);
 await db.exec("create table auth.users(id uuid primary key,email text,email_confirmed_at timestamptz);");
 await db.exec(await read("rabbit_partner_coupons.sql"));
 await db.exec("insert into public.infinitepay_oneoff_terms values ('rabbit-avulso-pf-v1',0,'Condições fictícias da oferta de minutos.','Política fictícia de download.')");
 for(const name of ["rabbit_cabral30.sql","rabbit_cabral30_bonus.sql","rabbit_infinitepay_pj.sql"])await db.exec(await read(name));
 const pf=await rpc("rabbit_partner_reserve",user,"essencial","rabbit-pf-fixture","rabbit-avulso-pf-v2-cabral30","CABRAL30");
 assert.equal(await rpc("infinitepay_oneoff_claim_issue",pf.id,user),true);
 await db.query("update public.infinitepay_oneoff_orders set created_at=now()-interval '50 minutes',valid_until=now()-interval '10 minutes' where id=$1",[pf.id]);
 await db.exec(await read("rabbit_repeat_topups.sql"));
 await db.exec(await read("rabbit_checkout_redirect.sql"));
 await db.exec(await read("rabbit_independent_topup_checkout.sql"));
 await db.exec("insert into public.infinitepay_studio_rollout values (true,true)");
 await db.query("insert into auth.users values ($1,'partner@example.invalid',now())",[other]);
 assert.deepEqual(await rpc("rabbit_partner_manage","CABRAL30","partner@example.invalid",null),{result:"saved"});
 const reserve=(attempt,coupon=null,sku="essencial",who=user,handle="rabbit-pj-fixture")=>
   rpc("rabbit_repeat_topup_reserve",who,sku,handle,"rabbit-avulso-pj-v1"+(coupon==="CABRAL30"?"-cabral30-bonus":""),coupon,attempt);
 async function pay(o,i,who=user){
  assert.equal(await rpc("infinitepay_oneoff_claim_issue",o.id,who),true);
  assert.equal(await rpc("infinitepay_oneoff_claim_issue",o.id,who),false);
  assert.equal(await rpc("infinitepay_oneoff_bind_link",o.id,who,"https://buy.infinitepay.io/fixture/topup-"+i),true);
  assert.deepEqual(await rpc("infinitepay_oneoff_settle",o.order_ref,o.handle,"tx-"+i,"sl-"+i,1),{ignored:true});
  assert.deepEqual(await rpc("infinitepay_oneoff_settle",o.order_ref,o.handle,"tx-"+i,"sl-"+i,o.amount_cents),{granted:true,minutes:o.minutes});
  assert.deepEqual(await rpc("infinitepay_oneoff_settle",o.order_ref,o.handle,"tx-"+i,"sl-"+i,o.amount_cents),{duplicate:true});
 }
 const a=randomUUID(), b=randomUUID();
 const o=await reserve(a,"CABRAL30");
 assert.deepEqual([o.amount_cents,o.minutes,o.slot],[10000,533,null]);
 assert.equal((await reserve(a,"CABRAL30")).id,o.id);
 assert.deepEqual(await reserve(a),{attempt_conflict:true});

 assert.deepEqual(await reserve(randomUUID(),"CABRAL30","essencial",other),{coupon_invalid:true});
 const recoveryUser=uuid(98);
 const recovered=await reserve(randomUUID(),null,"creator",recoveryUser);
 assert.equal(await rpc("infinitepay_oneoff_claim_issue",recovered.id,recoveryUser),true);
 assert.equal(await rpc("rabbit_checkout_claim_recovery",recovered.id,recoveryUser),false);
 await db.query("update public.infinitepay_oneoff_orders set checkout_recovery='authorized' where id=$1",[recovered.id]);
 assert.equal(await rpc("rabbit_checkout_claim_recovery",recovered.id,user),false);
 assert.equal(await rpc("rabbit_checkout_claim_recovery",recovered.id,recoveryUser),true);
 assert.equal(await rpc("rabbit_checkout_claim_recovery",recovered.id,recoveryUser),false);
 await assert.rejects(rpc("infinitepay_oneoff_bind_link",recovered.id,recoveryUser,"https://checkout.infinitepay.io.evil.example/fixture"),/invalid checkout/);
 assert.equal(await rpc("infinitepay_oneoff_bind_link",recovered.id,recoveryUser,"https://checkout.infinitepay.io/fixture/reviewed"),true);

 const topups=[o];
 for(let i=1;i<=22;i++){
   const coupon=i%2?"CABRAL30":null,sku=i%2?"creator":"essencial";
   const x=await reserve(i===1?b:randomUUID(),coupon,sku);
   assert.deepEqual([x.amount_cents,x.minutes],i%2?[15000,1060]:[10000,410]);
   topups.push(x);
 }
 // Open two checkouts before either pays; leave every other order reserved.
 const [first,second]=topups;
 for(const [i,x] of [first,second].entries()){
   assert.equal(await rpc("infinitepay_oneoff_claim_issue",x.id,user),true);
   assert.equal(await rpc("infinitepay_oneoff_bind_link",x.id,user,"https://checkout.infinitepay.io/fixture/concurrent-"+i),true);
 }
 assert.equal((await reserve(a,"CABRAL30")).state,"pending");
 assert.equal((await reserve(b,"CABRAL30","creator")).id,second.id);
 const uncertain=await reserve(randomUUID());
 assert.equal(await rpc("infinitepay_oneoff_claim_issue",uncertain.id,user),true);
 assert.equal((await rpc("infinitepay_studio_balance",user))?.minutes??0,0);
 // Settle the second checkout first. A repeated transaction identifier,
 // even when presented under another order, cannot grant another credit.
 assert.deepEqual(await rpc("infinitepay_oneoff_settle",second.order_ref,second.handle,"tx-1","sl-1",second.amount_cents),{granted:true,minutes:1060});
 await assert.rejects(rpc("infinitepay_oneoff_settle",first.order_ref,first.handle,"tx-1","sl-1",first.amount_cents),/duplicate key/);
 assert.equal((await rpc("infinitepay_studio_balance",user)).minutes,1060);
 assert.deepEqual(await rpc("infinitepay_oneoff_settle",first.order_ref,first.handle,"tx-0","sl-0",first.amount_cents),{granted:true,minutes:533});
 assert.deepEqual(await rpc("infinitepay_oneoff_settle",first.order_ref,first.handle,"tx-0","sl-0",first.amount_cents),{duplicate:true});
 assert.equal((await rpc("infinitepay_studio_balance",user)).minutes,1593);
 assert.equal((await reserve(a,"CABRAL30")).state,"settled");
 for(let i=2;i<topups.length;i++)await pay(topups[i],i);
 const old=(await db.query("select state,link_url,amount_cents from public.infinitepay_oneoff_orders where id=$1",[pf.id])).rows[0];
 assert.deepEqual(old,{state:"issuing",link_url:null,amount_cents:7000});
 const totals=await rpc("infinitepay_studio_balance",user);
 assert.equal(totals.minutes,topups.reduce((s,x)=>s+x.minutes,0));
 assert.equal(totals.expires_at,null);
 const report=await rpc("rabbit_partner_report",other,false);
 assert.deepEqual([report.coupons[0].buyers,report.coupons[0].paid],[1,12]);
 await db.query("update public.infinitepay_oneoff_credit_lots set remaining_minutes=0 where order_id<>all($1::uuid[])",[[topups[0].id,topups[1].id]]);
 await db.query("update public.infinitepay_oneoff_credit_lots set remaining_minutes=40 where order_id=any($1::uuid[])",[[topups[0].id,topups[1].id]]);
 assert.equal((await rpc("infinitepay_studio_balance",user)).minutes,80);
 const reserveJob=async()=>rpc("reserve_studio_job_funding",job,50);
 assert.equal((await reserveJob()).status,"reserved");
 assert.equal((await reserveJob()).replayed,true);
 assert.equal((await rpc("infinitepay_studio_balance",user)).minutes,30);
 assert.equal((await db.query("select count(*)::integer as n from public.infinitepay_topup_debit_parts")).rows[0].n,2);
 const primary=(await db.query("select order_id from public.infinitepay_oneoff_job_debits where job_id=$1",[job])).rows[0].order_id;
 await db.query("update public.infinitepay_oneoff_credit_lots set suspended_at=now() where order_id=$1",[topups.slice(0,2).find(x=>x.id!==primary).id]);
 await db.query("update public.edit_jobs set status='claimed' where id=$1",[job]);
 await assert.rejects(rpc("studio_resume_plan",job),/funding is not active/);
 await db.query("update public.edit_jobs set status='failed' where id=$1",[job]);
 await db.query("update public.edit_jobs set status='cancelled' where id=$1",[job]);
 assert.equal((await rpc("infinitepay_studio_balance",user)).minutes,40);
 const rows=(await db.query("select remaining_minutes from public.infinitepay_oneoff_credit_lots where order_id=any($1::uuid[])",[[topups[0].id,topups[1].id]])).rows;
 assert.deepEqual(rows.map(x=>Number(x.remaining_minutes)),[40,40]);
 for(const role of ["anon","authenticated"]){
  await db.exec("set role "+role);
  await assert.rejects(reserve(randomUUID()),/permission denied/);
  await assert.rejects(db.query("select * from public.infinitepay_topup_debit_parts"),/permission denied/);
  await db.exec("reset role");
 }
 await db.exec(await read("rabbit_fast_postpay_coupon.sql"));
 const rapid=(who,sku,attempt=randomUUID())=>rpc("rabbit_fast_checkout_reserve",who,sku,"rabbit-pj-fixture","rabbit-avulso-pj-v1",null,attempt);
 const readCoupon=(who,ref)=>rpc("rabbit_fast_checkout_coupon",who,ref,null);
 const redeem=(who,ref,code="CABRAL30")=>rpc("rabbit_fast_checkout_coupon",who,ref,code);
 const fastA=await rapid(user,"essencial"), fastB=await rapid(user,"creator");
 assert.deepEqual([fastA.amount_cents,fastA.minutes,fastB.amount_cents,fastB.minutes],[10000,410,15000,815]);
 assert.equal((await rapid(user,"essencial",fastA.checkout_attempt)).id,fastA.id);
 assert.deepEqual(await readCoupon(user,fastA.order_ref),{status:"pending",eligible:false,bonus_minutes:0});
 assert.deepEqual(await redeem(user,fastA.order_ref),{status:"pending"});
 assert.deepEqual(await redeem(other,fastA.order_ref),{status:"not_found"});
 assert.deepEqual(await redeem(user,second.order_ref),{status:"unavailable"});
 await pay(fastB,83);
 await pay(fastA,82);
 const prior=(await rpc("infinitepay_studio_balance",user)).minutes;
 assert.deepEqual(await readCoupon(user,fastA.order_ref),{status:"paid",eligible:true,bonus_minutes:0});
 assert.deepEqual(await redeem(user,fastA.order_ref,"NOTVALID"),{status:"invalid"});
 await db.query("update public.infinitepay_oneoff_credit_lots set remaining_minutes=remaining_minutes-20 where order_id=$1",[fastA.id]);
 const replays=await Promise.all([redeem(user,fastA.order_ref),redeem(user,fastA.order_ref)]);
 assert.deepEqual(replays,[{status:"applied",bonus_minutes:123},{status:"applied",bonus_minutes:123}]);
 assert.deepEqual(await redeem(user,fastA.order_ref,"DIFFERENT"),{status:"already_used"});
 assert.deepEqual(await readCoupon(user,fastA.order_ref),{status:"paid",eligible:false,bonus_minutes:123});
 assert.deepEqual(await redeem(user,fastB.order_ref),{status:"applied",bonus_minutes:245});
 assert.equal((await rpc("infinitepay_studio_balance",user)).minutes,prior-20+123+245);
 assert.deepEqual((await db.query("select minutes,amount_cents from public.infinitepay_oneoff_orders where id=$1",[fastA.id])).rows[0],{minutes:410,amount_cents:10000});
 assert.equal((await rpc("rabbit_partner_report",other,false)).coupons[0].paid,14);
 const self=await rapid(other,"essencial");
 await pay(self,84,other);
 assert.deepEqual(await redeem(other,self.order_ref),{status:"invalid"});
 const suspended=await rapid(user,"essencial");
 await pay(suspended,85);
 await db.query("update public.infinitepay_oneoff_credit_lots set suspended_at=now() where order_id=$1",[suspended.id]);
 assert.deepEqual(await redeem(user,suspended.order_ref),{status:"unavailable"});
 for(const role of ["anon","authenticated"]){
  await db.exec("set role "+role);
  await assert.rejects(redeem(user,fastA.order_ref),/permission denied/);
  await assert.rejects(rapid(user,"creator"),/permission denied/);
  await assert.rejects(db.query("select * from public.rabbit_fast_checkout_coupons"),/permission denied/);
  await db.exec("reset role");
 }
 // Additive Starter migration is applied over historical paid orders and lots.
 await db.exec(await read("rabbit_starter_checkout.sql"));
 const starterUser=uuid(76);
 const newStarter=(attempt,who=starterUser)=>rpc("rabbit_starter_reserve",who,"starter","rabbit-pj-fixture","rabbit-avulso-pj-v1",attempt);
 assert.equal(await rpc("rabbit_starter_checkout_ready"),true);
 assert.deepEqual(await rpc("rabbit_starter_reserve",starterUser,"starter","rabbit-pj-fixture","rabbit-avulso-pj-v1-cabral30-bonus",randomUUID()),{terms_unavailable:true});
 assert.deepEqual(await rpc("rabbit_starter_reserve",starterUser,"creator","rabbit-pj-fixture","rabbit-avulso-pj-v1",randomUUID()),{terms_unavailable:true});
 const attempt1=randomUUID(),attempt2=randomUUID();
 const starter=await newStarter(attempt1), repeatStarter=await newStarter(attempt2);
 assert.deepEqual([starter.amount_cents,starter.minutes,starter.credit_days,starter.checkout_coupon,starter.slot],[3000,60,0,null,null]);
 assert.equal((await newStarter(attempt1)).id,starter.id);
 assert.notEqual(repeatStarter.id,starter.id);
 assert.deepEqual(await rapid(starterUser,"creator",attempt1),{attempt_conflict:true});
 assert.equal((await rpc("infinitepay_studio_balance",starterUser))?.minutes??0,0);
 await pay(starter,90,starterUser);
 assert.equal((await rpc("infinitepay_studio_balance",starterUser)).minutes,60);
 assert.deepEqual(await redeem(starterUser,starter.order_ref),{status:"unavailable"});
 assert.deepEqual(await readCoupon(starterUser,starter.order_ref),{status:"paid",eligible:false,bonus_minutes:0});
 assert.deepEqual(await readCoupon(other,starter.order_ref),{status:"not_found"});
 await pay(repeatStarter,91,starterUser);
 const starterBalance=await rpc("infinitepay_studio_balance",starterUser);
 assert.equal(starterBalance.minutes,120);
 assert.equal(starterBalance.expires_at,null);
 const snapshot=await rpc("infinitepay_oneoff_summary",starterUser,starter.order_ref);
 assert.deepEqual([snapshot.offer,snapshot.price_cents,snapshot.minutes,snapshot.credit_days],["starter",3000,60,0]);
 assert.equal(await rpc("infinitepay_oneoff_summary",other,starter.order_ref),null);
 assert.deepEqual(await redeem(user,fastB.order_ref),{status:"applied",bonus_minutes:245});
 for(const role of ["anon","authenticated"]){
  await db.exec("set role "+role);
  await assert.rejects(newStarter(randomUUID()),/permission denied/);
  await assert.rejects(rpc("rabbit_starter_checkout_ready"),/permission denied/);
  await db.exec("reset role");
 }
 console.log("Verified Starter PJ: two paid 60-minute non-expiring lots, no coupon, and replay-safe coexistence with legacy top-ups.");
 console.log("Verified independent simultaneous checkouts, 23 paid top-ups, replay safety, attribution and split-lot spend/rollback.");
} finally {await db.close();}
