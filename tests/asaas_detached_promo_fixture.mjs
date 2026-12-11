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
  console.log("PASS: restricted writes, stable ticket, two fixed prices, cap shared across tiers, Pro blocked");
} finally { await db.close(); }
