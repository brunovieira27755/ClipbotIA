"""Production Asaas checkout and canonical payment reconciliation."""
import hmac
import json
import os
import re
import uuid
from datetime import date, datetime, timedelta, timezone
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request as URLRequest, build_opener
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Header, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from .checkout_models import CheckoutPlan
from .asaas_sandbox import cents
from .commerce import db

router = APIRouter(prefix="/api/asaas/production")
ORIGIN = "https://api.asaas.com/v3"
APP = "https://app.rabbitdesign.com.br"
PLAN_PRICES = {"essencial":10000, "creator":15000, "studio":25000}
EVENTS = frozenset({"PAYMENT_CONFIRMED","PAYMENT_RECEIVED","PAYMENT_REFUNDED",
                    "PAYMENT_PARTIALLY_REFUNDED","PAYMENT_CHARGEBACK_REQUESTED",
                    "PAYMENT_CHARGEBACK_DISPUTE","PAYMENT_AWAITING_CHARGEBACK_REVERSAL",
                    "PAYMENT_OVERDUE","PAYMENT_DELETED"})
REVIEW_STATES = frozenset({"REFUNDED","REFUND_REQUESTED","REFUND_IN_PROGRESS","CHARGEBACK_REQUESTED",
                           "CHARGEBACK_DISPUTE","AWAITING_CHARGEBACK_REVERSAL"})
PAID_STATES = frozenset({"CONFIRMED","RECEIVED"})


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        raise URLError("redirecionamento não autorizado")


def production_key():
    key=os.getenv("ASAAS_PRODUCTION_API_KEY","").strip()
    if not key.startswith("$aact_prod_") or len(key)<30:
        raise HTTPException(503,"Chave de produção do Asaas não configurada")
    return key


def webhook_token():
    key=os.getenv("ASAAS_PRODUCTION_WEBHOOK_TOKEN","")
    if not 32<=len(key)<=255 or key.startswith("$aact_") or key==os.getenv("ASAAS_SANDBOX_WEBHOOK_TOKEN"):
        raise HTTPException(503,"Token de produção do webhook não configurado")
    return key


def asaas(path, payload=None, *, filters=None):
    if not re.fullmatch(r"(?:myAccount/status|myAccount/commercialInfo/|checkouts|payments|payments/pay_[A-Za-z0-9_-]{4,90}|subscriptions/sub_[A-Za-z0-9_-]{4,90})",path):
        raise ValueError("Rota Asaas não autorizada")
    if path=="myAccount/commercialInfo/" and payload is not None:
        raise ValueError("Consulta comercial deve ser somente leitura")
    if path=="payments":
        if payload is not None or not isinstance(filters,dict) or set(filters) not in (
                {"checkoutSession","subscription","customer","billingType","limit"},
                {"checkoutSession","billingType","limit"}):
            raise ValueError("Consulta de conciliação inválida")
        for name,prefix in (("checkoutSession",""),("subscription","sub_"),("customer","cus_")):
            if name in filters:
                safe_id(filters[name],prefix)
        if filters["billingType"]!="CREDIT_CARD" or filters["limit"]!=100:
            raise ValueError("Consulta de conciliação inválida")
        path+="?"+urlencode(filters)
    elif filters is not None:
        raise ValueError("Filtros não autorizados")
    body=json.dumps(payload).encode() if payload is not None else None
    request=URLRequest(ORIGIN+"/"+path,data=body,headers={"access_token":production_key(),
        "Accept":"application/json","Content-Type":"application/json","User-Agent":"RabbitDesignProduction/1.0"},
        method="POST" if body is not None else "GET")
    try:
        with build_opener(NoRedirect()).open(request,timeout=12) as response:
            blob=response.read(1024*1024+1)
        if len(blob)>1024*1024:
            raise ValueError("resposta grande")
        out=json.loads(blob)
        if not isinstance(out,dict):
            raise ValueError("resposta inválida")
        return out
    except (OSError,ValueError):
        raise HTTPException(502,"Não foi possível consultar o Asaas de produção") from None


def account_check():
    row=asaas("myAccount/status")
    fields=("general","documentation","commercialInfo","bankAccountInfo")
    states={k:(row[k] if isinstance(row.get(k),str) and re.fullmatch("[A-Z_]{2,40}",row[k]) else "UNKNOWN") for k in fields}
    states["ready"]=states["general"]==states["documentation"]==states["commercialInfo"]=="APPROVED"
    return states


def company_account_matches(candidate):
    from .seller_identity import valid_numeric_cnpj
    commercial = asaas("myAccount/commercialInfo/")
    registered = valid_numeric_cnpj(commercial.get("cpfCnpj"))
    return bool(registered and registered == candidate["cnpj"])


def company_account_check():
    from .seller_identity import company_candidate
    candidate = company_candidate()
    states = account_check()
    matches = bool(candidate and states["ready"] and company_account_matches(candidate))
    return {"account": states, "company_saved": bool(candidate), "company_matches": matches}


def is_live():
    return os.getenv("RABBIT_ASAAS_LIVE_RECONCILE")=="1"


def public_checkout_ready():
    # Public Asaas is independent of the legacy acquisition flag. Refuse a
    # mixed configuration so direct legacy routes cannot open at the same time.
    if (not is_live() or os.getenv("RABBIT_ASAAS_PUBLIC_CHECKOUT")!="1"
            or os.getenv("RABBIT_SALES_ENABLED")=="1"
            or os.getenv("RABBIT_ASAAS_LIVE_PILOT")=="1"):
        return False
    try:
        production_key()
        webhook_token()
    except HTTPException:
        return False
    from .seller_identity import public_disclosure_ready
    return public_disclosure_ready()


def assert_private_pilot(user_id, plan, now=None):
    # This implementation intentionally cannot create public offers.
    now=now or datetime.now(timezone.utc)
    if (not is_live() or os.getenv("RABBIT_ASAAS_LIVE_PILOT")!="1"
            or os.getenv("RABBIT_SALES_ENABLED")=="1"
            or os.getenv("RABBIT_ASAAS_PUBLIC_CHECKOUT")=="1"):
        raise HTTPException(503,"Checkout piloto indisponível; vendas públicas fechadas")
    try:
        expiry=datetime.fromisoformat(os.getenv("RABBIT_ASAAS_LIVE_PILOT_UNTIL",""))
        if expiry.tzinfo is None or not now<expiry<=now+timedelta(hours=24):
            raise ValueError()
        chosen=str(uuid.UUID(os.getenv("RABBIT_ASAAS_LIVE_PILOT_USER_ID","")))
    except ValueError:
        raise HTTPException(503,"Janela do piloto não configurada") from None
    if chosen!=user_id or plan!=os.getenv("RABBIT_ASAAS_LIVE_PILOT_PLAN") or plan not in PLAN_PRICES:
        raise HTTPException(403,"Conta ou plano fora deste piloto")
    webhook_token()


def safe_id(value,prefix=""):
    if not isinstance(value,str) or not re.fullmatch(re.escape(prefix)+r"[A-Za-z0-9_-]{4,90}",value):
        raise HTTPException(422,"Identificador do Asaas inválido")
    return value


def hosted_link(cid):
    # Use the documented URL and only the returned ID, not a supplied destination.
    return "https://asaas.com/checkoutSession/show?id="+safe_id(cid)


def pilot_offer(user_id):
    """A private UI hint, never an entitlement or evidence of payment."""
    plan=os.getenv("RABBIT_ASAAS_LIVE_PILOT_PLAN","")
    try:
        assert_private_pilot(user_id,plan)
        production_key()
    except HTTPException:
        return None
    return {"code":plan,"amount_cents":PLAN_PRICES[plan]}


@router.post("/piloto/checkout")
def create_live_checkout(data:CheckoutPlan,authorization:str|None=Header(default=None)):
    from .main import verified_user
    if not is_live() or os.getenv("RABBIT_ASAAS_LIVE_PILOT")!="1":
        raise HTTPException(503,"Checkout piloto indisponível")
    user,_=verified_user(authorization)
    assert_private_pilot(user["id"],data.plan_code)
    return start_checkout(user["id"],data.plan_code,pilot=True)


@router.post("/checkout")
def create_public_checkout(data:CheckoutPlan,authorization:str|None=Header(default=None)):
    from .main import verified_user
    if not public_checkout_ready():
        raise HTTPException(503,"Checkout público oficial indisponível")
    user,_=verified_user(authorization)
    if data.plan_code not in PLAN_PRICES:
        raise HTTPException(422,"Plano inválido")
    return start_checkout(user["id"],data.plan_code,pilot=False)


def start_checkout(user_id,plan_code,*,pilot):
    if not account_check()["ready"]:
        raise HTTPException(503,"A aprovação da conta Asaas de produção ainda não foi confirmada")
    if not pilot:
        from .seller_identity import published_company, seller_kind
        kind = seller_kind()
        if kind == "company":
            company = published_company()
            if not company or not company_account_matches(company):
                raise HTTPException(503,"O CNPJ do vendedor ainda não foi confirmado no Asaas de produção")
        elif kind != "person":
            raise HTTPException(503,"Modalidade de vendedor indisponível")
    ref="rabbit-asaas-live-"+uuid.uuid4().hex
    amount=PLAN_PRICES[plan_code]
    order=db("rpc/asaas_live_begin" if pilot else "rpc/asaas_public_begin",body={"p_user":user_id,"p_plan":plan_code,
                                         "p_amount":amount,"p_external_ref":ref},method="POST")
    if not isinstance(order,dict) or order.get("user_id")!=user_id or order.get("plan_code")!=plan_code:
        raise HTTPException(409,"Já existe um pedido ou plano ativo nesta conta")
    if order.get("source","pilot")!=("pilot" if pilot else "public"):
        raise HTTPException(409,"Pedido anterior em análise. Não tente outro pagamento.")
    if order.get("external_ref")!=ref:
        # A lost provider response is not proof it did not create a checkout.
        try:
            valid_until=datetime.fromisoformat(order.get("valid_until",""))
            unexpired=datetime.now(timezone.utc)<valid_until
        except (TypeError,ValueError):
            unexpired=False
        if order.get("state")!="pending" or not order.get("checkout_id") or not unexpired:
            raise HTTPException(409,"Já existe um pedido; confira o Asaas antes de repetir")
        return {"checkout_url":hosted_link(order["checkout_id"]),"pilot":pilot,"sandbox":False,"reused":True}
    response=asaas("checkouts",checkout_payload(ref,plan_code,amount,pilot=pilot))
    cid=safe_id(response.get("id"))
    result=db("asaas_live_orders",{"external_ref":"eq."+ref,"state":"eq.creating"},
              {"checkout_id":cid,"state":"pending"},method="PATCH")
    if not isinstance(result,list) or len(result)!=1:
        raise HTTPException(502,"O pedido precisa de conciliação antes de tentar novamente")
    return {"checkout_url":hosted_link(cid),"pilot":pilot,"sandbox":False,"reused":False}


def checkout_payload(ref,plan_code,amount,*,pilot):
    """One canonical payload for checkout and the no-money contract check."""
    now=datetime.now(ZoneInfo("America/Sao_Paulo"))
    back=APP+"/dashboard"
    recurrence={"cycle":"MONTHLY","nextDueDate":now.strftime("%Y-%m-%d %H:%M:%S")}
    if pilot:
        recurrence["endDate"]=(now+timedelta(days=365)).strftime("%Y-%m-%d %H:%M:%S")
    return {
        "externalReference":ref,"billingTypes":["CREDIT_CARD"],"chargeTypes":["RECURRENT"],
        "minutesToExpire":30,
        "callback":{"successUrl":back+"?asaas_return=1","expiredUrl":back+"?asaas_return=expired",
                    "cancelUrl":back+"?asaas_return=cancelled"},
        "items":[{"name":"Rabbit Design · "+{"essencial":"Essencial","creator":"Creator","studio":"Pro"}[plan_code],
                  "description":"Assinatura mensal","quantity":1,"value":amount/100}],
        "subscription":recurrence,
    }


ORDER_FIELDS="id,checkout_id,amount_cents,customer_id"

def reconcile_candidates(pay_id,sid,customer,amount,reference):
    # One short private pilot, not a broad scan over merchant payments or public orders.
    params={"state":"eq.pending","subscription_id":"is.null","checkout_id":"not.is.null",
            "amount_cents":"eq."+str(amount),"select":ORDER_FIELDS,"limit":"2"}
    if reference:
        params["external_ref"]="eq."+reference
    candidates=db("asaas_live_orders",params)
    if not isinstance(candidates,list):
        raise HTTPException(502,"Não foi possível consultar pedidos pendentes")
    if len(candidates)!=1:
        return []
    order=candidates[0]
    cid=safe_id(order["checkout_id"])
    page=asaas("payments",filters={"checkoutSession":cid,"subscription":sid,"customer":customer,
                                    "billingType":"CREDIT_CARD","limit":100})
    rows=page.get("data")
    if not isinstance(rows,list) or not isinstance(page.get("hasMore"),bool):
        raise HTTPException(502,"Lista de cobranças do Asaas inválida")
    matched=[r for r in rows if isinstance(r,dict) and r.get("id")==pay_id
             and r.get("subscription")==sid and r.get("customer")==customer
             and r.get("billingType")=="CREDIT_CARD" and cents(r.get("value"))==amount
             and r.get("checkoutSession") in (None,cid)]
    return [order] if len(matched)==1 else []

def needs_review(pay_id,kind,reason,order=None):
    result=db("rpc/asaas_live_queue_review",body={"p_payment":pay_id,"p_event":kind,
              "p_reason":reason,"p_order":order},method="POST")
    if not isinstance(result,dict) or result.get("queued") is not True:
        raise HTTPException(503,"Não foi possível registrar a cobrança para conciliação")
    return {"review":True,"queued":True}

def reconcile_checkout_paid(event):
    """Reconcile checkout-first without guessing among orders of equal value."""
    checkout=event.get("checkout")
    if not isinstance(checkout,dict) or checkout.get("status")!="PAID":
        raise HTTPException(422,"Checkout não confirmado")
    cid=safe_id(checkout.get("id"))
    orders=db("asaas_live_orders",{"checkout_id":"eq."+cid,"select":ORDER_FIELDS+",state,external_ref","limit":"1"})
    if not isinstance(orders,list) or len(orders)>1:
        raise HTTPException(502,"Pedido indisponível para conciliação")
    if not orders or orders[0]["state"]=="active":
        return {"ignored":True}
    order=orders[0]
    if order["state"] not in ("pending","review") or checkout.get("externalReference") not in (None,order["external_ref"]):
        raise HTTPException(409,"Checkout incompatível com pedido pendente")
    payments=asaas("payments",filters={"checkoutSession":cid,"billingType":"CREDIT_CARD","limit":100})
    rows=payments.get("data")
    if not isinstance(rows,list) or payments.get("hasMore") is not False:
        raise HTTPException(503,"Lista de cobranças incompleta")
    matched=[p for p in rows if isinstance(p,dict) and isinstance(p.get("status"),str) and p.get("status") in PAID_STATES
             and p.get("subscription") and p.get("billingType")=="CREDIT_CARD"
             and p.get("checkoutSession") in (None,cid) and cents(p.get("value"))==order["amount_cents"]]
    if len(matched)!=1:
        raise HTTPException(503,"Aguarde uma única cobrança confirmada do checkout")
    payment=safe_id(matched[0].get("id"),"pay_")
    # Re-fetch canonical records and require exact ID, subscription, customer, and
    # price within the checkout-filtered list before any quota can be granted.
    result=handle_event({"event":"PAYMENT_CONFIRMED","payment":{"id":payment}},checkout_hint=cid)
    if result.get("ignored"):
        raise HTTPException(503,"Confirmação da cobrança ainda não disponível")
    return result


def handle_event(event, *, checkout_hint=None):
    kind=event.get("event")
    if kind=="CHECKOUT_PAID":
        return reconcile_checkout_paid(event)
    if kind in ("CHECKOUT_CANCELED","CHECKOUT_EXPIRED"):
        checkout=event.get("checkout")
        status=kind.removeprefix("CHECKOUT_")
        if not isinstance(checkout,dict) or checkout.get("status")!=status:
            raise HTTPException(422,"Estado final do checkout não confirmado")
        ref=checkout.get("externalReference")
        if ref is not None and (not isinstance(ref,str) or len(ref)>200):
            raise HTTPException(422,"Referência do checkout inválida")
        out=db("rpc/asaas_checkout_mark_unpaid",body={"p_checkout":safe_id(checkout.get("id")),
             "p_external_ref":ref,"p_status":status},method="POST")
        if not isinstance(out,dict) or not any(out.get(k) is True for k in ("closed_unpaid","duplicate","ignored")):
            raise HTTPException(503,"Estado do checkout indisponível")
        return out
    if not isinstance(kind,str) or kind not in EVENTS:
        return {"ignored":True}
    raw=event.get("payment")
    if not isinstance(raw,dict):
        raise HTTPException(422,"Evento sem cobrança")
    pay_id=safe_id(raw.get("id"),"pay_")
    p=asaas("payments/"+pay_id)
    if p.get("id")!=pay_id or p.get("billingType")!="CREDIT_CARD" or not p.get("subscription"):
        return {"ignored":True}
    sid=safe_id(p["subscription"],"sub_")
    customer=safe_id(p.get("customer"),"cus_")
    state=p.get("status")
    if not isinstance(state,str):
        raise HTTPException(422,"Estado da cobrança inválido")
    held=state in REVIEW_STATES or bool(p.get("refunds")) or p.get("deleted") is True
    paid=state in PAID_STATES and kind in {"PAYMENT_CONFIRMED","PAYMENT_RECEIVED"}
    if not held and not paid:
        return {"ignored":True}
    amount=cents(p.get("value"))
    if amount is None:
        raise HTTPException(422,"Valor da cobrança inválido")
    reference=p.get("externalReference")
    reference=reference if isinstance(reference,str) and re.fullmatch(r"rabbit-asaas-live-[a-f0-9]{32}",reference) else None
    checkout=p.get("checkoutSession")
    links=db("asaas_live_orders",{"subscription_id":"eq."+sid,"select":ORDER_FIELDS,"limit":"1"})
    if checkout_hint:
        if checkout not in (None,checkout_hint) or (links and links[0]["checkout_id"]!=checkout_hint):
            raise HTTPException(409,"Checkout e assinatura divergentes")
        orders=db("asaas_live_orders",{"checkout_id":"eq."+checkout_hint,"select":ORDER_FIELDS+",external_ref","limit":"1"})
        if orders and reference and reference!=orders[0]["external_ref"]:
            raise HTTPException(409,"Referência divergente")
        proof=asaas("payments",filters={"checkoutSession":checkout_hint,"subscription":sid,
            "customer":customer,"billingType":"CREDIT_CARD","limit":100})
        data=proof.get("data")
        if not isinstance(data,list) or proof.get("hasMore") is not False:
            raise HTTPException(503,"Lista de cobranças incompleta")
        matches=[row for row in data if isinstance(row,dict)
                 and row.get("id")==pay_id and row.get("subscription")==sid
                 and row.get("customer")==customer and row.get("billingType")=="CREDIT_CARD"
                 and row.get("checkoutSession") in (None,checkout_hint) and cents(row.get("value"))==amount]
        if len(matches)!=1:
            raise HTTPException(503,"Vínculo da cobrança não confirmado")
    elif checkout:
        checkout=safe_id(checkout)
        if links and links[0]["checkout_id"]!=checkout:
            raise HTTPException(409,"Checkout e assinatura divergentes")
        orders=db("asaas_live_orders",{"checkout_id":"eq."+checkout,"select":ORDER_FIELDS,"limit":"1"})
    else:
        orders=links or reconcile_candidates(pay_id,sid,customer,amount,reference)
    if not orders:
        return needs_review(pay_id,kind,"unlinked")
    order=orders[0]
    if amount!=order["amount_cents"] or order.get("customer_id") not in (None,customer):
        raise HTTPException(409,"Cobrança incompatível com o pedido")
    if held:
        return db("rpc/asaas_live_hold",body={"p_order":order["id"],"p_subscription":sid,
                   "p_payment":pay_id,"p_state":"refunded" if state=="REFUNDED" else "review"},method="POST")
    try:
        due=date.fromisoformat(p.get("originalDueDate") or p.get("dueDate"))
    except (TypeError,ValueError):
        raise HTTPException(422,"Ciclo da cobrança inválido") from None
    # An already granted cycle is not a new settlement or a reason to revoke
    # paid-through access just because recurring billing was later stopped.
    # The lookup is only for an exact, already bound subscription and order.
    if len(links)==1 and links[0]["id"]==order["id"]:
        cycles=db("asaas_live_cycles",{"payment_id":"eq."+pay_id,"order_id":"eq."+order["id"],
            "select":"cycle_due,state","limit":"1"})
        if not isinstance(cycles,list) or len(cycles)>1:
            raise HTTPException(502,"Histórico da cobrança indisponível")
        if cycles:
            c=cycles[0]
            if c.get("cycle_due")!=due.isoformat():
                return needs_review(pay_id,kind,"grant_held",order["id"])
            if c.get("state")=="paid":
                return {"duplicate":True}
            return needs_review(pay_id,kind,"grant_held",order["id"])
    sub=asaas("subscriptions/"+sid)
    if (sub.get("id")!=sid or sub.get("cycle")!="MONTHLY" or sub.get("billingType")!="CREDIT_CARD"
        or sub.get("customer")!=customer or cents(sub.get("value"))!=order["amount_cents"]):
        raise HTTPException(409,"Assinatura incompatível com a cobrança")
    if sub.get("status")!="ACTIVE" or sub.get("deleted") is True:
        # A first-time paid cycle that arrives after termination deserves a
        # durable review, not another grant or an assumption of reimbursement.
        return needs_review(pay_id,kind,"grant_held",order["id"])
    result=db("rpc/asaas_live_apply_payment",body={
        "p_order":order["id"],"p_checkout":order["checkout_id"],"p_subscription":sid,
        "p_customer":customer,"p_payment":pay_id,"p_amount":order["amount_cents"],"p_due":due.isoformat(),
    },method="POST")
    if not isinstance(result,dict):
        raise HTTPException(503,"Resultado da conciliação indisponível")
    if result.get("review") is True:
        return needs_review(pay_id,kind,"grant_held",order["id"])
    return result


@router.post("/webhook")
async def webhook(request:Request,asaas_access_token:str|None=Header(default=None)):
    # Independent of pilot expiration or acquisition; already-paid clients
    # retain incoming reconciliation with the public switch off.
    if not is_live():
        raise HTTPException(404,"Asaas de produção indisponível")
    expected=webhook_token()
    if not asaas_access_token or not hmac.compare_digest(expected.encode(),asaas_access_token.encode()):
        raise HTTPException(401,"Notificação Asaas não autenticada")
    body=bytearray()
    async for chunk in request.stream():
        if len(body)+len(chunk)>65536:
            raise HTTPException(413,"Notificação Asaas excede o limite")
        body.extend(chunk)
    try:
        event=json.loads(body)
    except (ValueError,UnicodeError):
        raise HTTPException(422,"Notificação inválida") from None
    if not isinstance(event,dict):
        raise HTTPException(422,"Notificação inválida")
    return await run_in_threadpool(handle_event,event)
