"""Isolated Asaas checkout probe. This module cannot grant production entitlements."""
import hmac
import json
import os
import re
import uuid
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Header, HTTPException, Request

from .checkout_models import CheckoutPlan
from .asaas_qa_cycles import PAYMENT_EVENTS, accept_payment_event
from .commerce import db, jsonrequest

router = APIRouter(prefix="/api/asaas/sandbox")
ORIGIN = "https://api-sandbox.asaas.com"
CHECKOUT_HOST = "sandbox.asaas.com"
APP = "https://rabbit-design-cloud-production.up.railway.app"
EVENT_STATES = {"CHECKOUT_PAID": "PAID", "CHECKOUT_EXPIRED": "EXPIRED", "CHECKOUT_CANCELED": "CANCELED"}

def enabled():
    return os.getenv("RABBIT_ASAAS_SANDBOX") == "1"

def key():
    candidate = os.getenv("ASAAS_SANDBOX_API_KEY", "").strip()
    if not candidate.startswith("$aact_hmlg_"):
        raise HTTPException(503, "Chave de Sandbox do Asaas não configurada")
    return candidate

def cents(amount):
    if isinstance(amount, bool) or not isinstance(amount, (str, int, float, Decimal)):
        return None
    try:
        raw = Decimal(str(amount)) * 100
        if raw.is_finite() and 0 < raw < 100000000 and raw == raw.to_integral_value():
            return int(raw)
    except (InvalidOperation, ValueError, OverflowError):
        pass
    return None

def checkout_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,120}", value):
        raise HTTPException(422, "Identificador de checkout inválido")
    return value

def checkout_link(chk, supplied=None):
    path = "/000/checkoutSession/show/" + checkout_id(chk)
    result = "https://" + CHECKOUT_HOST + path
    if supplied:
        if not isinstance(supplied, str) or len(supplied) > 800:
            raise HTTPException(502, "Link Sandbox inválido")
        u = urlsplit(supplied)
        if (u.scheme, u.netloc, u.path, u.query, u.fragment) != (
            "https", CHECKOUT_HOST, path, "", ""):
            raise HTTPException(502, "Link Sandbox inesperado")
    return result

@router.post("/checkout")
def create_checkout(data: CheckoutPlan, authorization: str | None = Header(default=None)):
    from .main import verified_user
    if not enabled():
        raise HTTPException(404, "Sandbox desativado")
    user, _ = verified_user(authorization)
    allowed = {v.strip().lower() for v in os.getenv("RABBIT_ASAAS_TEST_USER_IDS", "").split(",") if v.strip()}
    if user["id"].lower() not in allowed:
        raise HTTPException(403, "Acesso restrito à conta de teste")
    api_key = key()
    secret = os.getenv("ASAAS_SANDBOX_WEBHOOK_TOKEN", "")
    if len(secret) < 32:
        raise HTTPException(503, "Webhook de teste não configurado")
    plans = db("plan_catalog", {"code": "eq." + data.plan_code, "active": "eq.true",
                                "select": "code,display_name,price_brl"})
    if len(plans) != 1 or data.plan_code not in {"essencial", "creator", "studio"}:
        raise HTTPException(422, "Plano de teste inválido")
    price = cents(plans[0]["price_brl"])
    if price is None:
        raise HTTPException(503, "Preço de teste inválido")
    ref = "rabbit-asaas-qa-" + uuid.uuid4().hex
    db("asaas_qa_orders", body={"external_ref": ref, "user_id": user["id"], "plan_code": data.plan_code,
                               "amount_cents": price}, method="POST")
    now = datetime.now(ZoneInfo("America/Sao_Paulo"))
    stamp = "%Y-%m-%d %H:%M:%S"
    payload = {
        "externalReference": ref, "billingTypes": ["CREDIT_CARD"], "chargeTypes": ["RECURRENT"],
        "minutesToExpire": 30,
        "callback": {name: APP + "/dashboard" for name in ("cancelUrl", "expiredUrl", "successUrl")},
        "items": [{"name": "Rabbit QA " + plans[0]["display_name"][:20], "quantity": 1,
                   "description": "Assinatura mensal de teste, sem valor real", "value": price / 100}],
        "subscription": {"cycle": "MONTHLY",
                         "nextDueDate": now.strftime(stamp),
                         "endDate": (now + timedelta(days=365)).strftime(stamp)},
    }
    reply = jsonrequest(ORIGIN + "/v3/checkouts", payload, {"access_token": api_key, "User-Agent": "RabbitDesignSandbox/1.0"}, method="POST")
    if not isinstance(reply, dict):
        raise HTTPException(502, "Checkout Sandbox não confirmado")
    chk = checkout_id(reply.get("id"))
    link = checkout_link(chk, reply.get("link"))
    updated = db("asaas_qa_orders", {"external_ref": "eq." + ref, "state": "eq.creating"},
                 {"checkout_id": chk, "state": "pending"}, method="PATCH")
    if not isinstance(updated, list) or len(updated) != 1:
        raise HTTPException(502, "Pedido Sandbox não registrado")
    return {"checkout_url": link, "sandbox": True}

def accept_event(body):
    kind, event_id = body.get("event"), body.get("id")
    if not isinstance(kind, str) or (kind not in EVENT_STATES and kind not in PAYMENT_EVENTS):
        return {"ignored": True}
    if not isinstance(event_id, str) or not re.fullmatch(r"[A-Za-z0-9_&.:-]{6,160}", event_id):
        raise HTTPException(422, "Identificador de evento inválido")
    if kind in PAYMENT_EVENTS:
        return accept_payment_event(body)
    checkout = body.get("checkout")
    if not isinstance(checkout, dict) or checkout.get("status") != EVENT_STATES[kind]:
        raise HTTPException(422, "Notificação incompatível com o checkout")
    chk = checkout_id(checkout.get("id"))
    orders = db("asaas_qa_orders", {"checkout_id": "eq." + chk, "select": "external_ref,amount_cents"})
    if not orders:
        return {"ignored": True}
    order = orders[0]
    if checkout.get("externalReference") not in (None, order["external_ref"]):
        raise HTTPException(409, "Referência de checkout divergente")
    if kind == "CHECKOUT_PAID":
        items = checkout.get("items")
        if (not isinstance(items, list) or len(items) != 1 or not isinstance(items[0], dict)
                or type(items[0].get("quantity")) is not int or items[0]["quantity"] != 1
                or cents(items[0].get("value")) != order["amount_cents"]
                or checkout.get("chargeTypes") != ["RECURRENT"]):
            raise HTTPException(409, "Pagamento não corresponde ao pedido de teste")
    return db("rpc/record_asaas_qa_event", body={"p_checkout": chk, "p_event": event_id, "p_kind": kind}, method="POST")

@router.post("/webhook")
async def webhook(request: Request, asaas_access_token: str | None = Header(default=None)):
    if not enabled():
        raise HTTPException(404, "Sandbox desativado")
    expected = os.getenv("ASAAS_SANDBOX_WEBHOOK_TOKEN", "")
    if len(expected) < 32 or not asaas_access_token or not hmac.compare_digest(
            expected.encode(), asaas_access_token.encode()):
        raise HTTPException(401, "Evento Asaas não autenticado")
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > 65536:
            raise HTTPException(413, "Evento Asaas excede o limite")
    try:
        event = json.loads(body)
    except (ValueError, UnicodeError):
        raise HTTPException(422, "Evento Asaas inválido") from None
    if not isinstance(event, dict):
        raise HTTPException(422, "Evento Asaas inválido")
    from starlette.concurrency import run_in_threadpool
    return await run_in_threadpool(accept_event, event)
