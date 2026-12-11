import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { pathToFileURL } from "node:url";
const { PGlite } = await import(pathToFileURL(process.env.RABBIT_PGLITE_MODULE));
const db = new PGlite();
try {
  await db.exec(`create role anon; create role authenticated; create role service_role;
    create schema auth;
    create function auth.role() returns text language sql as
      $$select current_setting('request.jwt.claim.role',true)$$;`);
  await db.exec(await readFile(new URL("../sql/asaas_detached_promo_reservations.sql",import.meta.url),"utf8"));
  const key = i => "00000000-0000-4000-8000-"+String(i).padStart(12,"0");
  const reserve = async (i, code) => (await db.query(
    "select public.asaas_detached_promo_reserve($1,$2) as order",[key(i),code])).rows[0].order;
  await db.exec("select set_config('request.jwt.claim.role','authenticated',false)");
  await assert.rejects(reserve(1,"essencial"),/not authorized/);
  const {rows:[acl]} = await db.query(`select has_function_privilege('authenticated',
      'public.asaas_detached_promo_reserve(uuid,text)','execute') as can_reserve,
      has_table_privilege('authenticated','public.asaas_detached_promo_orders','select') as can_read`);
  assert.deepEqual(acl,{can_reserve:false,can_read:false});
  await db.exec("select set_config('request.jwt.claim.role','service_role',false)");
  await assert.rejects(reserve(1,"studio"),/invalid one-off offer/);
  const first=await reserve(1,"essencial");
  assert.deepEqual([first.amount_cents,first.granted_minutes,first.slot],[10000,820,1]);
  assert.deepEqual(await reserve(1,"creator"),{conflict:true});
  assert.equal((await reserve(1,"essencial")).external_ref,first.external_ref);
  const others=await Promise.all(Array.from({length:19},(_,i)=>reserve(i+2,"creator")));
  assert.equal(new Set([first.slot,...others.map(i=>i.slot)]).size,20);
  assert.ok(others.every(i=>i.amount_cents===15000&&i.granted_minutes===1630));
  assert.deepEqual(await reserve(21,"essencial"),{sold_out:true});
  assert.deepEqual(await reserve(21,"creator"),{sold_out:true});
  assert.equal((await reserve(1,"essencial")).external_ref,first.external_ref);
  await db.exec(await readFile(new URL("../sql/asaas_detached_promo_fulfillment.sql",import.meta.url),"utf8"));
  const rpc = async (name, args) => (await db.query(
    `select public.asaas_detached_promo_${name}(${args.map((_,i)=>"$"+(i+1)).join(",")}) as result`, args)).rows[0].result;
  const bind = (o, c) => rpc("bind",[o.id,o.external_ref,c]);
  const settle = (o,c,p,v=o.amount_cents) => rpc("settle",[o.id,o.external_ref,c,p,v,30]);
  assert.deepEqual(await settle(first,"chk_first","pay_verify01"),{ignored:true});
  assert.deepEqual(await bind(first,"chk_first"),{bound:true});
  assert.deepEqual(await bind(first,"chk_wrong"),{bound:false,reused:true});
  assert.deepEqual(await settle(first,"chk_first","pay_verify01",1),{ignored:true});
  assert.equal((await settle(first,"chk_first","pay_verify01")).minutes,820);
  assert.deepEqual(await settle(first,"chk_first","pay_verify01"),{duplicate:true});
  assert.deepEqual(await settle(first,"chk_first","pay_other11"),{review:true});
  const creator=others[0];
  assert.deepEqual(await bind(creator,"chk_creator"),{bound:true});
  await assert.rejects(settle(creator,"chk_creator","pay_verify01"),/duplicate key/);
  const afterReplay=await db.query("select count(*)::int as n from public.asaas_detached_promo_lots");
  assert.equal(afterReplay.rows[0].n,1);
  assert.equal((await settle(creator,"chk_creator","pay_verify02")).minutes,1630);
  assert.deepEqual(await rpc("hold",["chk_creator","pay_verify01"]),{ignored:true});
  assert.deepEqual(await rpc("hold",["chk_first","pay_verify01"]),{held:true});
  const result=await db.query("select user_id,starting_minutes,suspended_at from public.asaas_detached_promo_lots order by user_id");
  assert.deepEqual(result.rows.map(x=>[x.user_id,x.starting_minutes,!!x.suspended_at]),[
    [first.user_id,820,true],[creator.user_id,1630,false],
  ]);
  console.log("PASS: canonical binding, once-only settlement, amount and payment-identity checks, two scoped lots and targeted hold");
  console.log("PASS: restricted writes, stable ticket, two fixed prices, cap shared across tiers, Pro blocked");
} finally { await db.close(); }
