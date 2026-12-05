-- Apply atomically before deploying the API and worker.
alter table public.projects
    add column source_size_bytes integer check (source_size_bytes between 1024 and 200000000),
    add column lower_size_bytes integer check (lower_size_bytes between 1 and 200000000);
insert into storage.buckets (id,name,public,file_size_limit,allowed_mime_types)
values ('project-upload-parts','project-upload-parts',false,32000000,array['application/octet-stream']);
create policy upload_declared_project_parts on storage.objects for insert to authenticated
with check (
    bucket_id='project-upload-parts' and exists (
        select 1 from public.projects p
        cross join lateral (values ('source.mp4',p.source_size_bytes),
                             ('bottom.'||p.lower_media_ext,p.lower_size_bytes)) as f(filename,bytes)
        cross join lateral generate_series(0,(f.bytes-1)/32000000) as i(part)
        where p.user_id=(select auth.uid()) and p.status='draft' and f.bytes>50000000
          and storage.objects.name=p.user_id::text||'/'||p.id::text||'/'||f.filename||'/part-'||i.part::text
    ) and exists (select 1 from public.subscriptions s where s.user_id=(select auth.uid())
                  and s.status='active' and s.period_end>now())
);

alter table public.edit_jobs add column unlimited_minutes boolean not null default false;
alter table public.plan_catalog alter column included_minutes drop not null;
alter table public.abacate_orders alter column included_minutes drop not null;
update public.plan_catalog set included_minutes=case code when 'essencial' then 320 when 'creator' then 430 end,
    display_name=case when code='studio' then 'Pro' else display_name end, updated_at=now()
    where code in ('essencial','creator','studio');
alter table public.plan_catalog add constraint only_pro_unlimited check ((code='studio')=(included_minutes is null));
-- Future payments on open subscriptions use the new allowance; closed records are historical.
update public.abacate_orders o set included_minutes=p.included_minutes from public.plan_catalog p
where o.plan_code=p.code and o.state in ('creating','pending','subscribed')
  and o.included_minutes is distinct from p.included_minutes;

CREATE OR REPLACE FUNCTION public.reserve_job_minutes(p_job_id uuid, p_minutes numeric)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO ''
AS $function$
declare j public.edit_jobs%rowtype;
declare wallet numeric;
begin
 if auth.role() is distinct from 'service_role' then raise exception 'not authorized';end if;
 if p_minutes is null or p_minutes<=0 or p_minutes>480 then raise exception 'invalid duration';end if;
 select * into j from public.edit_jobs where id=p_job_id for update;
 if not found then raise exception 'unknown job';end if;
 if j.status <> 'claimed' or coalesce(j.reserved_minutes,0) <> 0 then
 raise exception 'job already reserved or not claimed';end if;
 if exists(select 1 from public.subscriptions s where s.user_id=j.user_id
           and s.plan_code='studio' and s.status='active' and s.period_end>now()) then
   update public.edit_jobs set unlimited_minutes=true,status='processing',started_at=now(),progress=5 where id=j.id;
   return jsonb_build_object('status','reserved','minutes',0,'unlimited',true);
 end if;
 if not exists(select 1 from public.subscriptions s where s.user_id=j.user_id
               and s.status='active' and s.period_end>now()) then
   raise exception 'inactive subscription';
 end if;
 perform 1 from public.credit_wallets where user_id=j.user_id for update;
 select available_minutes into wallet from public.credit_wallets where user_id=j.user_id;
 if wallet is null or wallet < p_minutes then raise exception 'insufficient minutes';end if;
 update public.credit_wallets set available_minutes=available_minutes-p_minutes,updated_at=now() where user_id=j.user_id;
 insert into public.credit_ledger(user_id,delta_minutes,reason)
 values(j.user_id,-p_minutes,'Reserva do job '||p_job_id::text);
 update public.edit_jobs set reserved_minutes=p_minutes,status='processing',started_at=now(),progress=5 where id=p_job_id;
 return jsonb_build_object('status','reserved','minutes',p_minutes);
end $function$;

CREATE OR REPLACE FUNCTION public.complete_editorial_job(p_job_id uuid, p_outputs jsonb)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO ''
AS $function$
declare j public.edit_jobs%rowtype;
declare item jsonb;
declare n integer := 0;
declare seconds numeric;
declare object_path text;
begin
  if auth.role() is distinct from 'service_role' then
    raise exception 'not authorized' using errcode='42501';
  end if;
  select * into j from public.edit_jobs where id=p_job_id for update;
  if not found then return jsonb_build_object('status','not_found'); end if;
  if j.status = 'completed' then return jsonb_build_object('status','completed'); end if;
  if j.status <> 'processing' or (not j.unlimited_minutes and coalesce(j.reserved_minutes,0) <= 0) then
    return jsonb_build_object('status','not_active');
  end if;
  if jsonb_typeof(p_outputs) is distinct from 'array' then
    raise exception 'invalid outputs';
  end if;
  if jsonb_array_length(p_outputs) < 1 or jsonb_array_length(p_outputs) > least(3,j.requested_clips) then
    raise exception 'invalid output count';
  end if;
  perform 1 from public.projects
    where id=j.project_id and user_id=j.user_id and status='processing' for update;
  if not found then return jsonb_build_object('status','not_active'); end if;
  for item in select value from jsonb_array_elements(p_outputs) loop
    n := n+1;
    if jsonb_typeof(item->'duration_seconds') is distinct from 'number' then
      raise exception 'invalid output duration';
    end if;
    seconds := (item->>'duration_seconds')::numeric;
    object_path := j.user_id::text||'/'||j.project_id::text||'/'||j.id::text||'/cut_'||n::text||'.mp4';
    if seconds < 69.99 or seconds > 90.01 or item->>'storage_path' is distinct from object_path then
      raise exception 'invalid output';
    end if;
    insert into public.video_outputs(project_id,user_id,job_id,storage_path,duration_seconds)
      values(j.project_id,j.user_id,j.id,object_path,seconds);
  end loop;
  update public.edit_jobs set status='completed',progress=100,finished_at=now() where id=j.id;
  update public.projects set status='completed',updated_at=now() where id=j.project_id and user_id=j.user_id;
  return jsonb_build_object('status','completed');
end;
$function$;

CREATE OR REPLACE FUNCTION public.activate_verified_checkout(p_order_id uuid, p_transaction_nsu text, p_amount_cents integer)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO ''
AS $function$
declare o public.checkout_orders%rowtype;
        mins integer;
        newsub uuid;
begin
  if p_transaction_nsu is null or length(trim(p_transaction_nsu)) < 8 then
    raise exception 'invalid transaction id';
  end if;
  select * into o from public.checkout_orders where id=p_order_id for update;
  if not found then raise exception 'unknown checkout order'; end if;
  if o.status='paid' and o.transaction_nsu=p_transaction_nsu then
     return jsonb_build_object('status','already_processed','user_id',o.user_id);
  end if;
  if o.status <> 'pending' or o.expected_amount_cents <> p_amount_cents then
     raise exception 'order status or amount mismatch';
  end if;
  select included_minutes into mins from public.plan_catalog where code=o.plan_code and active=true;
  if not found then raise exception 'inactive plan'; end if;
  insert into public.subscriptions(user_id,provider,provider_subscription_id,plan_code,status,period_end)
  values(o.user_id,'infinitepay',p_transaction_nsu,o.plan_code,'active',now()+ interval '30 days')
  returning id into newsub;
  if mins is not null then
    insert into public.credit_wallets(user_id,available_minutes)
    values(o.user_id,mins)
    on conflict(user_id) do update
       set available_minutes=public.credit_wallets.available_minutes+excluded.available_minutes,
           updated_at=now();
    insert into public.credit_ledger(user_id,delta_minutes,reason)
    values(o.user_id,mins,'InfinitePay verified checkout '||o.order_nsu);
  end if;
  update public.checkout_orders
     set status='paid',paid_at=now(),transaction_nsu=p_transaction_nsu
     where id=o.id;
  insert into public.billing_events(provider,provider_event_id,subscription_id,status,processed_at)
  values('infinitepay',p_transaction_nsu,newsub,'processed',now())
  on conflict(provider,provider_event_id) do nothing;
  return jsonb_build_object('status','activated','user_id',o.user_id,'minutes',mins);
end $function$;

CREATE OR REPLACE FUNCTION public.approve_verified_recurring_claim(p_claim_id uuid, p_admin_user_id uuid, p_payment_id text, p_amount_cents integer, p_confirmed_email text)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO ''
AS $function$
declare c public.payment_claims%rowtype;
declare p public.plan_catalog%rowtype;
declare actual_email text;
declare subscription_id uuid;
declare current_end timestamptz;
declare new_end timestamptz;
declare old_event uuid;
begin
 if auth.role()<>'service_role' then raise exception 'not authorized';end if;
 if p_payment_id is null or length(trim(p_payment_id))<8 or length(p_payment_id)>160 then raise exception 'invalid transaction ID';end if;
 select * into c from public.payment_claims where id=p_claim_id for update;
 if not found then raise exception 'claim not found';end if;
 if c.status <> 'pending' then raise exception 'claim already reviewed';end if;
 select * into p from public.plan_catalog where code=c.plan_code and active=true;
 if not found then raise exception 'plan inactive';end if;
 if p_amount_cents<>(p.price_brl*100)::integer then raise exception 'verified amount mismatch';end if;
 select email into actual_email from auth.users where id=c.user_id;
 if actual_email is null or lower(trim(actual_email))<>lower(trim(p_confirmed_email)) then raise exception 'customer email mismatch';end if;
 if p_admin_user_id is null or not exists(select 1 from auth.users where id=p_admin_user_id) then raise exception 'invalid administrator';end if;
 select id into old_event from public.billing_events
 where provider='infinitepay_recorrencia' and provider_event_id=trim(p_payment_id);
 if found then raise exception 'duplicate provider transaction';end if;
 select id,period_end into subscription_id,current_end from public.subscriptions
 where user_id=c.user_id and provider='infinitepay_recorrencia'
 and plan_code=c.plan_code and status='active'
 order by period_end desc limit 1 for update;
 new_end=greatest(coalesce(current_end,now()),now())+interval '1 month';
 if subscription_id is null then
   insert into public.subscriptions(user_id,provider,provider_subscription_id,plan_code,status,period_end)
   values(c.user_id,'infinitepay_recorrencia','rabbit-recurring-'||c.id::text,c.plan_code,'active',new_end)
   returning id into subscription_id;
 else
   update public.subscriptions set period_end=new_end where id=subscription_id;
 end if;
 insert into public.recurring_payment_reviews(claim_id,admin_user_id,user_id,provider_transaction_id,amount_cents)
 values(p_claim_id,p_admin_user_id,c.user_id,trim(p_payment_id),p_amount_cents);
 insert into public.billing_events(provider,provider_event_id,subscription_id,status,processed_at)
 values('infinitepay_recorrencia',trim(p_payment_id),subscription_id,'processed',now());
 if p.included_minutes is not null then
   insert into public.credit_wallets(user_id,available_minutes)
   values(c.user_id,p.included_minutes)
   on conflict(user_id) do update set available_minutes=public.credit_wallets.available_minutes+excluded.available_minutes,
   updated_at=now();
   insert into public.credit_ledger(user_id,delta_minutes,reason)
   values(c.user_id,p.included_minutes,'Recorrência confirmada: '||left(p_payment_id,100));
 end if;
 update public.payment_claims set status='approved',reviewed_at=now(),
 review_note='Pagamento verificado manualmente no painel InfinitePay'
 where id=c.id;
 return jsonb_build_object('status','approved','user_id',c.user_id,'plan',c.plan_code,
 'minutes',p.included_minutes,'period_end',new_end);
end $function$;

CREATE OR REPLACE FUNCTION public.reconcile_abacate_subscription(p_order uuid, p_event text, p_kind text, p_subscription text, p_payment text, p_start timestamp with time zone, p_end timestamp with time zone, p_remote_updated timestamp with time zone, p_cancel_now boolean)
 RETURNS text
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO ''
AS $function$
declare
    o public.abacate_orders%rowtype;
    paid boolean := p_kind in ('subscription.completed','subscription.renewed');
    receipt text;
    existing_user uuid;
begin
    if p_kind is null or p_kind not in ('subscription.completed','subscription.renewed','subscription.cancelled','subscription.payment_failed')
      or p_event is null or p_subscription is null or p_remote_updated is null or p_cancel_now is null then
      raise exception 'invalid AbacatePay event';
    end if;
    select * into strict o from public.abacate_orders where id=p_order for update;
    if o.checkout_id is null or (o.subscription_id is not null and o.subscription_id<>p_subscription) then
        raise exception 'subscription does not match order';
    end if;
    if paid and (p_payment is null or p_start is null or p_end is null or p_end<=p_start
        or p_end < now() or p_end>now()+interval '35 days' or p_start>now()+interval '5 minutes') then
        raise exception 'invalid paid period';
    end if;
    if paid and o.cancelled_at is not null then
        return 'cancelled';
    end if;
    insert into public.abacate_receipts(dev_mode,event_id,order_id,kind,subscription_id,payment_id,cycle_start,cycle_end)
    values(o.dev_mode,p_event,o.id,p_kind,p_subscription,
        case when paid then p_payment end,case when paid then p_start end,case when paid then p_end end)
    on conflict do nothing returning event_id into receipt;
    if receipt is null then return 'duplicate'; end if;

    if p_kind='subscription.cancelled' then
        update public.abacate_orders set subscription_id=p_subscription, state='closed',
            cancelled_at=p_remote_updated where id=o.id;
        if p_cancel_now and not o.dev_mode then
            update public.subscriptions set status='cancelled',period_end=least(period_end,now())
              where provider='abacatepay' and provider_subscription_id=p_subscription and user_id=o.user_id;
        end if;
        return 'cancelled';
    end if;
    if not paid then return 'payment_failed_no_grant'; end if;
    update public.abacate_orders set subscription_id=p_subscription,state='subscribed' where id=o.id;
    if o.dev_mode then return 'sandbox_recorded'; end if;
    select user_id into existing_user from public.subscriptions where provider_subscription_id=p_subscription;
    if existing_user is not null and existing_user<>o.user_id then
        raise exception 'AbacatePay subscription user mismatch';
    end if;
    insert into public.subscriptions(user_id,provider,provider_subscription_id,plan_code,status,period_end)
    values(o.user_id,'abacatepay',p_subscription,o.plan_code,'active',p_end)
    on conflict(provider_subscription_id) do update set status='active',
        period_end=greatest(public.subscriptions.period_end,excluded.period_end)
        where public.subscriptions.user_id=excluded.user_id and public.subscriptions.provider='abacatepay';
    if not found then raise exception 'AbacatePay subscription provider mismatch'; end if;
    if o.included_minutes is not null then
      insert into public.credit_wallets(user_id,available_minutes) values(o.user_id,o.included_minutes)
          on conflict(user_id) do update set available_minutes=public.credit_wallets.available_minutes+excluded.available_minutes,updated_at=now();
      insert into public.credit_ledger(user_id,delta_minutes,reason)
          values(o.user_id,o.included_minutes,'abacatepay:'||p_payment);
    end if;
    return 'granted';
end $function$;
