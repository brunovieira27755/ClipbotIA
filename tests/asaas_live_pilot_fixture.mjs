import assert from "node:assert/strict";
import fs from "node:fs";
const modulePath=process.env.RABBIT_PGLITE_MODULE;
if(!modulePath) throw Error("Set RABBIT_PGLITE_MODULE");
const {PGlite}=await import(modulePath);
const db=new PGlite();
await db.exec(`
create role anon;
create role authenticated;
create role service_role bypassrls;
create schema auth;
create function auth.role() returns text language sql as $$select current_setting('request.jwt.claim.role',true)$$;
create table auth.users(id uuid primary key);
create table public.plan_catalog(code text primary key, price_brl numeric, included_minutes numeric, active boolean);
insert into public.plan_catalog values ('essencial',100,320,true),('creator',150,430,true),('studio',250,null,true);
create table public.subscriptions(user_id uuid references auth.users, provider text,
 provider_subscription_id text unique, plan_code text, status text, period_end timestamptz);
create table public.credit_wallets(user_id uuid primary key references auth.users, available_minutes numeric, updated_at timestamptz);
create table public.credit_ledger(user_id uuid references auth.users,delta_minutes numeric,reason text);
insert into auth.users values ('11111111-1111-4111-8111-111111111111'),
 ('22222222-2222-4222-8222-222222222222'),('33333333-3333-4333-8333-333333333333');
`);
await db.exec(fs.readFileSync(new URL("../sql/asaas_live_pilot.sql",import.meta.url),"utf8"));
await db.exec("select set_config('request.jwt.claim.role','service_role',false); set role service_role");
const u="11111111-1111-4111-8111-111111111111", pro="22222222-2222-4222-8222-222222222222";
const call=async(fn,args)=>{
 const params=args.map((_,i)=>'$'+(i+1)).join(",");
 return (await db.query(`select public.${fn}(${params}) res`,args)).rows[0].res;
};
const ref=x=>"rabbit-asaas-live-"+x.repeat(32);
const first=await call("asaas_live_begin",[u,"essencial",10000,ref("a")]);
const second=await call("asaas_live_begin",[u,"essencial",10000,ref("b")]);
assert.equal(first.id,second.id);
assert.equal(second.external_ref,ref("a"));
await db.query("update public.asaas_live_orders set checkout_id='fake_checkout_a',state='pending' where id=$1",[first.id]);
const days=(await db.query("select ((now() at time zone 'America/Sao_Paulo')::date-25)::text old, ((now() at time zone 'America/Sao_Paulo')::date-12)::text mid, ((now() at time zone 'America/Sao_Paulo')::date)::text today")).rows[0];
const pay=(id,day,amount=10000,sub="sub_alfa_01",customer="cus_alfa_01",o=first,chk="fake_checkout_a")=>
 call("asaas_live_apply_payment",[o.id,chk,sub,customer,id,amount,day]);
await assert.rejects(pay("pay_wrong_01",days.old,15000),/different order/);
assert.equal((await pay("pay_first_01",days.old)).minutes,320);
assert.equal((await pay("pay_first_01",days.old)).duplicate,true);
assert.equal((await pay("pay_duplicate_day",days.old)).review,true);
assert.equal((await pay("pay_next_01",days.mid)).minutes,320);
await assert.rejects(pay("pay_new_user",days.today,10000,"sub_alfa_01","cus_other_01"),/different order/);
await call("asaas_live_hold",[first.id,"sub_alfa_01","pay_first_01","refunded"]);
await call("asaas_live_hold",[first.id,"sub_alfa_01","pay_first_01","refunded"]);
// A strictly later due date after the old receipt's full refund still grants.
const queue=(id,reason,oid)=>call("asaas_live_queue_review",[id,"PAYMENT_CONFIRMED",reason,oid]);
assert.equal((await queue("pay_post_refund", "unlinked", null)).queued,true);
assert.equal((await queue("pay_post_refund", "unlinked", null)).queued,true);
assert.equal((await pay("pay_post_refund",days.today)).minutes,320);
assert.equal((await pay("pay_post_refund",days.today)).duplicate,true);
assert.equal((await queue("pay_post_refund", "unlinked", null)).queued,true);
await call("asaas_live_hold",[first.id,"sub_alfa_01","pay_next_01","review"]);
assert.equal((await pay("pay_dispute_later",days.today)).review,true);
assert.equal((await queue("pay_dispute_later", "grant_held", first.id)).queued,true);
await db.exec("reset role");
const wallet=(await db.query("select available_minutes::int n from public.credit_wallets where user_id=$1",[u])).rows[0];
assert.equal(wallet.n,960);
assert.deepEqual((await db.query("select payment_id,resolved_at is not null resolved from public.asaas_live_review_queue order by payment_id")).rows,
   [{payment_id:"pay_dispute_later",resolved:false},{payment_id:"pay_post_refund",resolved:true}]);
assert.equal((await db.query("select status from public.subscriptions where user_id=$1",[u])).rows[0].status,"active");
assert.equal((await db.query("select count(*)::int n from public.credit_ledger where user_id=$1",[u])).rows[0].n,3);
await db.exec("set role service_role");
const o=await call("asaas_live_begin",[pro,"studio",25000,ref("c")]);
await db.query("update public.asaas_live_orders set checkout_id='fake_checkout_b',state='pending' where id=$1",[o.id]);
assert.equal((await pay("pay_pro_01",days.today,25000,"sub_beta_02","cus_beta_02",o,"fake_checkout_b")).minutes,0);
await db.exec("reset role");
assert.equal((await db.query("select count(*)::int n from public.credit_wallets where user_id=$1",[pro])).rows[0].n,0);
await db.exec("select set_config('request.jwt.claim.role','authenticated',false); set role authenticated");
await assert.rejects(queue("pay_forbidden","unlinked",null),/permission denied/);
await assert.rejects(call("asaas_live_begin",[u,"essencial",10000,ref("e")]),/permission denied/);
await db.close();
console.log("PASS Asaas production draft: paid initial and renewal, duplicate cycle, old refund review, scope, unlimited no wallet, authenticated deny");
