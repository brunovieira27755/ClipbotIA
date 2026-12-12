import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import {pathToFileURL} from "node:url";
const {PGlite}=await import(pathToFileURL(process.env.RABBIT_PGLITE_MODULE));
const db=new PGlite();
const id=n=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0");
try {
 await db.exec(`create role anon; create role authenticated; create role service_role; create schema auth;
 create function auth.role() returns text language sql as $$select current_setting('req.role',true)$$;`);
 for (const f of ["infinitepay_oneoff_campaign.sql","infinitepay_oneoff_replay.sql"])
   await db.exec(await readFile(new URL("../sql/"+f,import.meta.url),"utf8"));
 await db.exec("select set_config('req.role','service_role',false); insert into public.infinitepay_oneoff_terms values ('fixture-30',30,'Condições fictícias da oferta V1.','Política fictícia de download V1.')");
 const rpc=async(name,args)=>(await db.query(
  `select public.infinitepay_${name}(${args.map((_,i)=>"$"+(i+1)).join(",")}) as r`,args)).rows[0].r;
 const merchant="rabbit-pj";
 const bind=async(n)=>{
   const o=await rpc("oneoff_reserve",[id(n),"creator",merchant,"fixture-30"]);
   assert.equal(await rpc("oneoff_claim_issue",[o.id,id(n)]),true);
   assert.equal(await rpc("oneoff_bind_link",[o.id,id(n),"https://buy.infinitepay.io/demo-"+n]),true);
   return o;
 };
 const o=await bind(1);
 const refs=[o.order_ref,merchant,"test-transaction","test-invoice"];
 assert.equal(await rpc("claim_notice",[merchant]),null);
 assert.equal(await rpc("record_notice",refs), "queued");
 assert.equal(await rpc("record_notice",refs), "queued");
 assert.equal(await rpc("claim_notice",["another-pj"]),null);
 let lease=await rpc("claim_notice",[merchant]);
 assert.equal(lease.order_nsu,o.order_ref);
 assert.equal(await rpc("claim_notice",[merchant]),null);
 assert.equal(await rpc("finish_notice",[lease.id,lease.lease_id,false]),true);
 assert.equal(await rpc("claim_notice",[merchant]),null);  // retry backoff
 await db.exec("update public.infinitepay_oneoff_notices set next_attempt=now()-interval '1 second'");
 lease=await rpc("claim_notice",[merchant]);
 // Simulated process death before confirmation; a different lease can recover.
 await db.exec("update public.infinitepay_oneoff_notices set lease_until=now()-interval '1 second'");
 const latest=await rpc("claim_notice",[merchant]);
 assert.notEqual(latest.lease_id,lease.lease_id);
 assert.equal(await rpc("finish_notice",[lease.id,lease.lease_id,true]),false);
 const proof=[...refs,15000];
 assert.deepEqual(await rpc("oneoff_settle",proof),{granted:true,minutes:1630});
 // Simulated second interruption after grant and before marking complete.
 await db.exec("update public.infinitepay_oneoff_notices set lease_until=now()-interval '1 second'");
 const replay=await rpc("claim_notice",[merchant]);
 assert.deepEqual(await rpc("oneoff_settle",proof),{duplicate:true});
 assert.equal(await rpc("finish_notice",[replay.id,replay.lease_id,true]),true);
 assert.equal(await rpc("record_notice",refs),"done");
 assert.equal((await db.query("select count(*)::int n from public.infinitepay_oneoff_credit_lots")).rows[0].n,1);

 const o2=await bind(2);
 for(let n=1;n<=8;n++)assert.equal(await rpc("record_notice",[o2.order_ref,merchant,"test-txn-"+n,"test-invoice-"+n]),"queued");
 assert.equal(await rpc("record_notice",[o2.order_ref,merchant,"test-txn-9","test-invoice-9"]),"review");
 await db.query("update public.infinitepay_oneoff_notices set attempts=8 where order_id=$1",[o2.id]);
 assert.equal(await rpc("claim_notice",[merchant]),null);
 assert.equal((await db.query("select count(*)::int n from public.infinitepay_oneoff_notices where state='review'")).rows[0].n,8);
 const o3=await bind(3);
 await db.query("update public.infinitepay_oneoff_orders set valid_until=now()-interval '1 second' where id=$1",[o3.id]);
 const review=(await db.query("select * from public.infinitepay_notice_exceptions($1)",[merchant])).rows;
 assert.deepEqual(review,[{order_ref:o2.order_ref,reason:"confirmation_unresolved"},{order_ref:o3.order_ref,reason:"notice_missing"}]);
 assert.deepEqual((await db.query("select * from public.infinitepay_notice_exceptions($1)",["another-pj"])).rows,[]);
 await db.exec("set role authenticated");
 await assert.rejects(rpc("claim_notice",[merchant]),/permission denied/);
 console.log("PASS: durable accept, lease recovery, retry, stale worker denied, exact credit once, bounded review");
} finally {await db.close();}
