"""Hosted recurring checkout. Test payments never affect production entitlements."""
import base64
import hashlib
import hmac
import json
import os
import re
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from urllib.parse import urlencode, urlsplit

from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel, Field

from .commerce import db, jsonrequest

router = APIRouter(prefix="/api/abacatepay")
BASE = "https://api.abacatepay.com/v2"
PLANS = {"essencial", "creator", "studio"}
PAID_EVENTS = {"subscription.completed", "subscription.renewed"}
EVENTS = PAID_EVENTS | {"subscription.cancelled", "subscription.payment_failed"}
PUBLIC_HMAC = (
    "t9dXRhHHo3yDEj5pVDYz0frf7q6bMKyMRmxxCPIPp3RCplBfXRxqlC6ZpiWmOqj4L63qEaeUOtrCI8P0VMUgo6iIga2ri9ogaHFs"
    "0WIIywSMg0q7RmBfybe1E5XJcfC4IW3alNqym0tXoAKkzvfEjZxV6bE0oG2zJrNNYmUCKZyV0KZ3JS8Votf9EAWWYdiDkMkpbMd"
    "Pggfh1EqHlVkMiTady6jOR3hyzGEHrIz2Ret0xHKMbiqkr9HS1JhNHDX9"
)

class CheckoutPlan(BaseModel):
    plan_code: str = Field(min_length=1, max_length=32)

def mode():
    return os.getenv("RABBIT_ABACATEPAY_MODE", "disabled").strip().lower()

def sandbox_users():
    return {v.strip().lower() for v in os.getenv("RABBIT_ABACATEPAY_TEST_USER_IDS", "").split(",") if v.strip()}

def required_id(value, pattern):
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        raise HTTPException(422, "Identificador de pagamento inválido")
    return value

def provider(path, *, query=None, payload=None):
    key = os.getenv("ABACATEPAY_API_KEY", "").strip()
    if not key:
        raise HTTPException(503, "Credencial da AbacatePay ausente")
    result = jsonrequest(BASE + path + ("?" + urlencode(query) if query else ""), payload,
                         {"Authorization": "Bearer " + key}, method="POST" if payload is not None else "GET")
    if not isinstance(result, dict) or result.get("success") is not True or not isinstance(result.get("data"), dict):
        raise HTTPException(502, "Resposta da AbacatePay não confirmada")
    return result["data"]

def amount_eq(value, expected):
    return type(value) is int and value == expected

def safe_link(value, bill):
    if not isinstance(value, str) or len(value) > 800:
        raise HTTPException(502, "Link de checkout inválido")
    u = urlsplit(value)
    if u.scheme != "https" or u.netloc != "app.abacatepay.com" or u.path != "/pay/" + bill or u.query or u.fragment:
        raise HTTPException(502, "Link de checkout inesperado")
    return value

def checkout_item(checkout, product_id):
    return checkout.get("items") == [{"id": product_id, "quantity": 1}] or (
        isinstance(checkout.get("items"), list) and len(checkout["items"]) == 1
        and isinstance(checkout["items"][0], dict) and checkout["items"][0].get("id") == product_id
        and type(checkout["items"][0].get("quantity")) is int and checkout["items"][0]["quantity"] == 1)

def validate_checkout(remote, order, is_test, states):
    bill = required_id(remote.get("id"), r"bill_[A-Za-z0-9_-]{6,140}")
    if (remote.get("externalId") != order["external_id"] or remote.get("devMode") is not is_test
            or not amount_eq(remote.get("amount"), order["amount_cents"])
            or remote.get("status") not in states or not checkout_item(remote, order["product_id"])
            or (order.get("checkout_id") is not None and bill != order["checkout_id"])):
        raise HTTPException(409, "Checkout incompatível com o pedido Rabbit")
    return bill

@router.post("/checkout")
def create_checkout(data: CheckoutPlan, authorization: str | None = Header(default=None)):
    from .main import verified_user, me
    user, _ = verified_user(authorization)
    current = mode()
    test = current == "sandbox"
    if not ((test and user["id"].lower() in sandbox_users())
            or (current == "live" and os.getenv("RABBIT_SALES_ENABLED") == "1"
                and os.getenv("RABBIT_ASAAS_PUBLIC_CHECKOUT") != "1")):
        raise HTTPException(503, "Checkout indisponível")
    if not test and me(authorization)["subscription_active"]:
        raise HTTPException(409, "Já existe uma assinatura ativa nesta conta")
    code = data.plan_code
    if code not in PLANS:
        raise HTTPException(422, "Plano não encontrado")
    product_id = os.getenv("ABACATEPAY_PRODUCT_" + code.upper(), "").strip()
    if not re.fullmatch(r"prod_[A-Za-z0-9_-]{6,140}", product_id):
        raise HTTPException(503, "Produto ainda não configurado")
    if not os.getenv("ABACATEPAY_API_KEY", "").strip():
        raise HTTPException(503, "Credencial da AbacatePay ausente")
    plans = db("plan_catalog", {"select": "code,price_brl", "code": "eq." + code, "active": "eq.true"})
    if len(plans) != 1:
        raise HTTPException(422, "Plano indisponível")
    cents = int(Decimal(str(plans[0]["price_brl"])) * 100)
    ext = "rabbit-" + uuid.uuid4().hex
    opened = db("rpc/begin_abacate_checkout", body={"p_user": user["id"], "p_plan": code,
                "p_product": product_id, "p_amount": cents, "p_dev": test, "p_external_id": ext}, method="POST")
    if not isinstance(opened, list) or len(opened) != 1:
        raise HTTPException(503, "Não foi possível reservar o checkout")
    order = opened[0]
    # Never replace an already pending order with a different plan or send a second POST
    # after a provider timeout. A retry first checks the original external ID.
    if order.get("external_id") != ext:
        remote = provider("/subscriptions/checkouts/get", query={"externalId": order["external_id"]})
        if remote.get("status") in {"CANCELLED", "EXPIRED", "REFUNDED"}:
            validate_checkout(remote, order, test, {"CANCELLED", "EXPIRED", "REFUNDED"})
            db("abacate_orders", {"id": "eq." + order["id"], "state": "in.(creating,pending)"},
               {"state": "closed"}, method="PATCH")
            raise HTTPException(409, "Checkout anterior encerrado. Selecione o plano novamente.")
        if order.get("plan_code") != code:
            raise HTTPException(409, "Já há um checkout de outro plano aguardando pagamento")
    else:
        app_url = os.getenv("PUBLIC_APP_URL", "").rstrip("/")
        host = urlsplit(app_url)
        if host.scheme != "https" or not host.hostname or host.path or host.query or host.username:
            raise HTTPException(503, "URL pública do Rabbit não configurada")
        remote = provider("/subscriptions/create", payload={
            "externalId": ext, "items": [{"id": product_id, "quantity": 1}],
            "methods": ["CARD"], "returnUrl": app_url + "/dashboard",
            "completionUrl": app_url + "/dashboard?abacate_return=1",
        })
    bill = validate_checkout(remote, order, test, {"PENDING"})
    link = safe_link(remote.get("url"), bill)
    saved = db("abacate_orders", {"id": "eq." + order["id"], "state": "in.(creating,pending)"},
               {"checkout_id": bill, "state": "pending"}, method="PATCH")
    if not isinstance(saved, list) or len(saved) != 1:
        raise HTTPException(409, "Checkout não pode mais ser aberto")
    return {"checkout_url": link, "status": "pending", "sandbox": test}

def signed_body(raw, supplied, signature, expected):
    if len(expected) < 32 or not supplied or not signature:
        return False
    expected_sig = base64.b64encode(hmac.new(PUBLIC_HMAC.encode(), raw, hashlib.sha256).digest()).decode()
    return hmac.compare_digest(supplied.encode(), expected.encode()) and hmac.compare_digest(signature.encode(), expected_sig.encode())

def parse_time(value):
    if not isinstance(value, str) or len(value) > 45:
        raise HTTPException(502, "Período não confirmado pela AbacatePay")
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            raise ValueError()
        return dt.astimezone(timezone.utc)
    except ValueError:
        raise HTTPException(502, "Período inválido na AbacatePay") from None

def accept_event(event):
    current = mode()
    test = current == "sandbox"
    if not isinstance(event, dict) or event.get("apiVersion") != 2 or event.get("devMode") is not test:
        raise HTTPException(409, "Evento de ambiente incorreto")
    kind = event.get("event")
    if not isinstance(kind, str) or kind not in EVENTS:
        return {"status": "ignored"}
    event_id = required_id(event.get("id"), r"log_[A-Za-z0-9_-]{6,140}")
    data = event.get("data")
    if not isinstance(data, dict) or not all(isinstance(data.get(k), dict) for k in ("subscription", "checkout")):
        raise HTTPException(422, "Evento sem assinatura e checkout")
    sub, checkout_sent = data["subscription"], data["checkout"]
    sid = required_id(sub.get("id"), r"subs_[A-Za-z0-9_-]{6,140}")
    bid = required_id(checkout_sent.get("id"), r"bill_[A-Za-z0-9_-]{6,140}")
    orders = db("abacate_orders", {"select":"*", "checkout_id": "eq." + bid, "dev_mode": "eq." + str(test).lower()})
    if len(orders) != 1:
        return {"status": "unmatched"}
    order = orders[0]
    if test and order["user_id"].lower() not in sandbox_users():
        raise HTTPException(403, "Pedido de teste fora da conta autorizada")
    end = start = pay_at = payment_id = None
    if kind in PAID_EVENTS:
        payment = data.get("payment")
        if not isinstance(payment, dict) or payment.get("status") not in {"APPROVED", "PAID"} or not amount_eq(payment.get("paidAmount"), order["amount_cents"]):
            raise HTTPException(422, "Pagamento integral não confirmado")
        payment_id = required_id(payment.get("id"), r"[A-Za-z0-9_-]{8,160}")
        pay_at = parse_time(payment.get("updatedAt"))
        if sub.get("frequency") != "MONTHLY" or sub.get("currency") != "BRL":
            raise HTTPException(409, "Frequência ou moeda inesperada")
    remote = provider("/subscriptions/get", query={"id": sid})
    if remote.get("id") != sid or remote.get("checkoutId") != bid or remote.get("devMode") is not test:
        raise HTTPException(409, "Assinatura incompatível com o checkout")
    remote_updated = parse_time(remote.get("updatedAt"))
    if kind in PAID_EVENTS:
        if remote.get("status") != "ACTIVE":
            return {"status": "not_active"}
        if not amount_eq(remote.get("amount"), order["amount_cents"]):
            raise HTTPException(409, "Assinatura com valor diferente do pedido")
        checkout = provider("/subscriptions/checkouts/get", query={"id": bid})
        validate_checkout(checkout, order, test, {"PAID"})
        if checkout.get("customerId") != remote.get("customerId") or not remote.get("customerId"):
            raise HTTPException(409, "Titular do checkout não confirmado")
        start = parse_time(remote.get("currentPeriodStart"))
        end = parse_time(remote.get("currentPeriodEnd"))
        # A delayed delivery for an older cycle must not issue the current cycle's credit.
        if not start - timedelta(minutes=5) <= pay_at < end or not 25 <= (end - start).total_seconds() / 86400 <= 35:
            return {"status": "outside_current_cycle"}
    elif kind == "subscription.cancelled":
        if remote.get("status") != "CANCELLED":
            raise HTTPException(503, "Cancelamento ainda não confirmado")
        if sub.get("cancelPolicy") not in {"NOW", "NEXT_CYCLE"}:
            raise HTTPException(422, "Política de cancelamento não reconhecida")
    payload = {"p_order": order["id"], "p_event": event_id, "p_kind": kind, "p_subscription": sid,
               "p_payment": payment_id, "p_start": start.isoformat() if start else None,
               "p_end": end.isoformat() if end else None, "p_remote_updated": remote_updated.isoformat(),
               "p_cancel_now": kind == "subscription.cancelled" and sub["cancelPolicy"] == "NOW"}
    return {"status": db("rpc/reconcile_abacate_subscription", body=payload, method="POST")}

@router.post("/webhook")
async def webhook(request: Request):
    from starlette.concurrency import run_in_threadpool
    if mode() not in {"sandbox", "live"}:
        raise HTTPException(503, "Webhook desativado")
    buf = bytearray()
    async for chunk in request.stream():
        buf.extend(chunk)
        if len(buf) > 65536:
            raise HTTPException(413, "Evento grande demais")
    raw = bytes(buf)
    secret = request.headers.get("x-webhook-secret") or request.query_params.get("webhookSecret")
    if not signed_body(raw, secret, request.headers.get("x-webhook-signature"), os.getenv("ABACATEPAY_WEBHOOK_SECRET", "")):
        raise HTTPException(401, "Evento não autenticado")
    try:
        event = json.loads(raw)
    except (ValueError, UnicodeError):
        raise HTTPException(400, "Evento inválido") from None
    return await run_in_threadpool(accept_event, event)
