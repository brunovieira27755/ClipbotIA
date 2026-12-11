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
  await assert.rejects(rpc("reserve",[id(1),"essencial",merchant]),/not authorized/);
  await db.exec("select set_config('req.role','service_role',false)");
  await assert.rejects(rpc("reserve",[id(1),"studio",merchant]),/invalid one-off offer/);
  const a=await rpc("reserve",[id(1),"essencial",merchant]);
  const b=await rpc("reserve",[id(2),"creator",merchant]);
  assert.deepEqual([a.amount_cents,a.minutes,b.amount_cents,b.minutes],[10000,820,15000,1630]);
  assert.deepEqual(await rpc("reserve",[id(1),"essencial","other-pj"]),{conflict:true});
  assert.equal(await rpc("claim_issue",[a.id,id(2)]),false);
  assert.equal(await rpc("claim_issue",[a.id,id(1)]),true);
  assert.equal(await rpc("claim_issue",[a.id,id(1)]),false);
  assert.equal((await rpc("reserve",[id(1),"essencial",merchant])).valid_until,a.valid_until);
  await assert.rejects(rpc("bind_link",[a.id,id(1),"https://buy.infinitepay.io.evil.example/xx"]),/invalid checkout/);
  assert.equal(await rpc("bind_link",[a.id,id(1),"https://buy.infinitepay.io/test/offer"]),true);
  assert.equal(await rpc("claim_issue",[b.id,id(2)]),true);
  assert.equal(await rpc("bind_link",[b.id,id(2),"https://buy.infinitepay.io/test/other"]),true);
  assert.deepEqual(await rpc("settle",[a.order_ref,merchant,"txn-001","inv-001",10001,30]),{ignored:true});
  assert.deepEqual(await rpc("settle",[a.order_ref,merchant,"txn-001","inv-001",10000,30]),{granted:true,minutes:820});
  assert.deepEqual(await rpc("settle",[a.order_ref,merchant,"txn-001","inv-001",10000,30]),{duplicate:true});
  await assert.rejects(rpc("settle",[b.order_ref,merchant,"txn-001","inv-001",15000,30]),/duplicate key/);
  assert.deepEqual(await rpc("settle",[b.order_ref,merchant,"txn-002","inv-002",15000,30]),{granted:true,minutes:1630});
  for(let u=3;u<=20;u++)await rpc("reserve",[id(u),u%2?"creator":"essencial",merchant]);
  assert.deepEqual(await rpc("reserve",[id(21),"creator",merchant]),{sold_out:true});
  assert.deepEqual(await rpc("reserve",[id(21),"essencial",merchant]),{sold_out:true});
  console.log("PASS: immutable merchant and expiry; once-only links; shared cap; proof and replay; independent credit lots");
} finally {await db.close();}
