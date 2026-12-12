import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import {pathToFileURL} from "node:url";
const {PGlite} = await import(pathToFileURL(process.env.RABBIT_PGLITE_MODULE));
const db=new PGlite();
const id=n=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0");
const merchant="rabbit-pj-fixture";
try {
  await db.exec(`create role anon; create role authenticated; create role service_role; create schema auth;
    create function auth.role() returns text language sql as $$select current_setting('req.role',true)$$;`);
  await db.exec(await readFile(new URL("../sql/infinitepay_oneoff_campaign.sql",import.meta.url),"utf8"));
  const rpc=async(name,args)=>(await db.query(
    `select public.infinitepay_oneoff_${name}(${args.map((_,i)=>"$"+(i+1)).join(",")}) as r`,args)).rows[0].r;
  await db.exec("select set_config('req.role','authenticated',false)");
  await assert.rejects(rpc("reserve",[id(1),"essencial",merchant,"fixture-30"]),/not authorized/);
  await db.exec("select set_config('req.role','service_role',false)");
  await assert.rejects(rpc("reserve",[id(1),"studio",merchant,"fixture-30"]),/invalid one-off offer/);
  assert.deepEqual(await rpc("reserve",[id(1),"essencial",merchant,"fixture-30"]),{terms_unavailable:true});
  await db.exec("insert into public.infinitepay_oneoff_terms values ('fixture-30',30,'Condições fictícias da oferta V1.','Política fictícia de download V1.'),('fixture-60',60,'Condições fictícias da oferta V2.','Política fictícia de download V2.')");
  const a=await rpc("reserve",[id(1),"essencial",merchant,"fixture-30"]);
  const b=await rpc("reserve",[id(2),"creator",merchant,"fixture-30"]);
  assert.deepEqual([a.amount_cents,a.minutes,b.amount_cents,b.minutes],[10000,820,15000,1630]);
  assert.deepEqual(await rpc("reserve",[id(1),"essencial","other-pj","fixture-30"]),{conflict:true});
  assert.equal(a.credit_days,30);
  assert.deepEqual(await rpc("reserve",[id(1),"essencial",merchant,"fixture-60"]),{conflict:true});
  await assert.rejects(db.exec("update public.infinitepay_oneoff_terms set credit_days=60 where version='fixture-30'"),/immutable checkout terms/);
  assert.equal(await rpc("claim_issue",[a.id,id(2)]),false);
  assert.equal(await rpc("claim_issue",[a.id,id(1)]),true);
  assert.equal(await rpc("claim_issue",[a.id,id(1)]),false);
  assert.equal((await rpc("reserve",[id(1),"essencial",merchant,"fixture-30"])).valid_until,a.valid_until);
  await assert.rejects(rpc("bind_link",[a.id,id(1),"https://buy.infinitepay.io.evil.example/xx"]),/invalid checkout/);
  assert.equal(await rpc("bind_link",[a.id,id(1),"https://buy.infinitepay.io/test/offer"]),true);
  assert.equal(await rpc("claim_issue",[b.id,id(2)]),true);
  assert.equal(await rpc("bind_link",[b.id,id(2),"https://buy.infinitepay.io/test/other"]),true);
  assert.deepEqual(await rpc("settle",[a.order_ref,merchant,"txn-001","inv-001",10001]),{ignored:true});
  assert.deepEqual(await rpc("settle",[a.order_ref,merchant,"txn-001","inv-001",10000]),{granted:true,minutes:820});
  const lot=async()=> (await db.query("select expires_at::text as expiry, extract(epoch from expires_at-now())::int as seconds from public.infinitepay_oneoff_credit_lots where order_id=$1",[a.id])).rows[0];
  const first=await lot();
  assert.ok(Math.abs(first.seconds-30*86400)<5);
  assert.deepEqual(await rpc("settle",[a.order_ref,merchant,"txn-001","inv-001",10000]),{duplicate:true});
  assert.equal((await lot()).expiry,first.expiry);
  await assert.rejects(rpc("settle",[b.order_ref,merchant,"txn-001","inv-001",15000]),/duplicate key/);
  assert.deepEqual(await rpc("settle",[b.order_ref,merchant,"txn-002","inv-002",15000]),{granted:true,minutes:1630});
  const reserve=(n, offer="essencial")=>rpc("reserve",[id(n),offer,merchant,"fixture-30"]);
  const state=async n=>(await db.query("select state from public.infinitepay_oneoff_orders where id=$1",[n])).rows[0].state;
  const rows=async (where)=>(await db.query("select count(*)::int as n from public.infinitepay_oneoff_orders where "+where)).rows[0].n;
  const pending=[];
  for(let u=3;u<=20;u++) pending.push(await reserve(u,u%2?"creator":"essencial"));
  assert.deepEqual(await reserve(21),{capacity_held:true});
  assert.equal(await rows("state='settled'"),2);
  const [unknown, late, old]=pending;
  assert.equal(await rpc("claim_issue",[unknown.id,id(3)]),true);
  assert.equal(await rpc("claim_issue",[late.id,id(4)]),true);
  assert.equal(await rpc("bind_link",[late.id,id(4),"https://buy.infinitepay.io/test/late"]),true);
  // Test-only DBA step models clock passage without sleeping or altering app permissions.
  await db.exec("update public.infinitepay_oneoff_orders set valid_until=clock_timestamp()-interval '1 minute' where state<>'settled'");
  const scarce=await Promise.all([reserve(21),reserve(22)]);
  assert.notEqual(scarce[0].slot,scarce[1].slot);
  assert.equal(await state(unknown.id),"issuing");
  assert.equal(await state(late.id),"pending");
  assert.equal(await state(old.id),"expired_unissued");
  // Expire/claim orderings resolve in favor of whichever permanent transition
  // already occurred. No claim/bind/credit is possible for the old order.
  assert.equal(await rpc("claim_issue",[old.id,id(5)]),false);
  assert.equal(await rpc("bind_link",[old.id,id(5),"https://buy.infinitepay.io/test/obsolete"]),false);
  assert.deepEqual(await rpc("settle",[old.order_ref,merchant,"txn-005","inv-005",15000]),{ignored:true});
  const fresh=await reserve(5,"essencial");
  assert.notEqual(fresh.id,old.id);
  assert.notEqual(fresh.order_ref,old.order_ref);
  assert.equal(fresh.offer,"essencial");
  assert.deepEqual(await rpc("settle",[late.order_ref,merchant,"txn-004","inv-004",10000]),{granted:true,minutes:820});
  assert.deepEqual(await rpc("settle",[late.order_ref,merchant,"txn-004","inv-004",10000]),{duplicate:true});

  // A fully abandoned cohort is not a fully paid cohort.
  await db.exec("truncate public.infinitepay_oneoff_credit_lots,public.infinitepay_oneoff_orders");
  const abandoned=await Promise.all(Array.from({length:20},(_,i)=>reserve(i+30)));
  assert.deepEqual(await reserve(50),{capacity_held:true});
  assert.equal(await rows("state='settled'"),0);
  await db.exec("update public.infinitepay_oneoff_orders set valid_until=clock_timestamp()-interval '1 minute'");
  assert.equal((await reserve(50)).slot,1);
  assert.notEqual((await reserve(30)).order_ref,abandoned[0].order_ref);
  assert.equal(await rows("state='expired_unissued'"),20);
  assert.equal(await rows("state<>'expired_unissued'"),2);

  // Fill to the penultimate place and simulate overlapping callers. PGlite
  // serializes requests on one connection; separate sessions are a staging gate.
  for(let u=51;u<=67;u++) await reserve(u);
  const contenders=await Promise.all([reserve(68),reserve(69)]);
  assert.equal(contenders.filter(row=>row.capacity_held===true).length,1);
  assert.equal(contenders.filter(row=>row.slot===20).length,1);
  const openRows=(await db.query("select user_id,id,order_ref from public.infinitepay_oneoff_orders where state='reserved'")).rows;
  for(let i=0;i<openRows.length;i++){
    const o=openRows[i];
    assert.equal(await rpc("claim_issue",[o.id,o.user_id]),true);
    assert.equal(await rpc("bind_link",[o.id,o.user_id,"https://buy.infinitepay.io/test/slot"+i]),true);
    assert.deepEqual(await rpc("settle",[o.order_ref,merchant,"fixture-txn-"+i,"fixture-inv-"+i,10000]),{granted:true,minutes:820});
  }
  assert.equal(await rows("state='settled'"),20);
  assert.deepEqual(await reserve(70,"creator"),{sold_out:true});
  assert.equal(await rows("state='expired_unissued'"),20);
  console.log("PASS: expired unissued slots recycle; late proof grants once; held is not sold out; 20 paid closes");
} finally {await db.close();}
