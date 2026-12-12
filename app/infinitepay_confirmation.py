"""Confirm a one-off payment without trusting browser/webhook claims or legacy orders."""
import asyncio
import json
import logging
import os
import uuid
from datetime import datetime
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from fastapi import APIRouter, Header, HTTPException, Request as HTTPRequest
from starlette.concurrency import run_in_threadpool

from .infinitepay_oneoff import API, HANDLE, IDENTIFIER, OFFERS, REFERENCE, SealedQuote, provider_headers, verify_once
from .projects import service

router = APIRouter(prefix="/api/checkout/infinitepay/avulso")
MAX_NOTICE_BYTES = 32_768


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def verified_merchant():
    # Independent of checkout issuance. In a rollback, stop new links first,
    # but keep accepting notices for previously issued, persisted orders.
    if os.getenv("RABBIT_INFINITEPAY_ONEOFF_CONFIRMATIONS") != "1":
        raise HTTPException(503, "Confirmação avulsa não está configurada")
    merchant = os.getenv("RABBIT_INFINITEPAY_PJ_HANDLE", "")
    key = os.getenv("RABBIT_INFINITEPAY_PJ_KEY", "")
    try:
        if not HANDLE.fullmatch(merchant):
            raise ValueError
        provider_headers(key)
    except ValueError:
        raise HTTPException(503, "Confirmação avulsa não está configurada") from None
    return merchant, key


def payment_check(url, payload, headers):
    if url != API + "/payment_check":
        raise ValueError("Endpoint de confirmação inesperado")
    req = Request(url, method="POST", data=json.dumps(payload).encode(),
                  headers={**headers, "Accept":"application/json", "Content-Type":"application/json"})
    try:
        with build_opener(NoRedirect()).open(req, timeout=5) as response:
            raw = response.read(16_385)
            if len(raw) > 16_384:
                raise ValueError("Resposta de pagamento excedeu o limite")
            return json.loads(raw)
    except (HTTPError, URLError, TimeoutError, ValueError):
        raise HTTPException(502, "Não foi possível verificar o pagamento na InfinitePay") from None


def plain_ref(body):
    ref = body.get("order_nsu")
    if not isinstance(ref, str) or not REFERENCE.fullmatch(ref):
        raise HTTPException(400, "Pedido avulso inválido")
    return ref


def process_notice(body, *, user_id=None):
    merchant, key = verified_merchant()
    ref = plain_ref(body)
    slug = body.get("slug") if user_id is not None else body.get("invoice_slug")
    txn = body.get("transaction_nsu")
    if not all(isinstance(x,str) and IDENTIFIER.fullmatch(x) for x in (txn, slug)):
        raise HTTPException(400, "Identificadores da transação inválidos")
    query = {"select":"user_id,state,handle,offer,order_ref,valid_until,created_at,amount_cents,minutes,transaction_nsu,invoice_slug",
             "order_ref":"eq."+ref, "limit":"1"}
    if user_id is not None:
        query["user_id"] = "eq."+str(uuid.UUID(str(user_id)))
    rows = service("/rest/v1/infinitepay_oneoff_orders", query)
    if not rows:
        raise HTTPException(404, "Pedido não encontrado")
    order = rows[0]
    if order["handle"] != merchant or order["order_ref"] != ref:
        raise HTTPException(409, "Pedido precisa de conferência")
    if order["state"] == "settled":
        if order["transaction_nsu"] == txn and order["invoice_slug"] == slug:
            return {"status":"credited"}
        raise HTTPException(409, "Pedido precisa de conferência")
    if order["state"] != "pending":
        raise HTTPException(409, "Pedido ainda não pode ser confirmado")
    quote = SealedQuote(ref, merchant, order["offer"], datetime.fromisoformat(order["valid_until"]),
                        datetime.fromisoformat(order["created_at"]))
    amount, minutes, _ = OFFERS[quote.offer]
    if order["amount_cents"] != amount or order["minutes"] != minutes:
        raise HTTPException(409, "Pedido precisa de conferência")

    # Even if a notice is delayed, a bound and independently confirmed payment
    # belongs to the buyer. Checkout URL expiry is not credit expiry.
    proof = verify_once(quote, order_nsu=ref, transaction_nsu=txn, invoice_slug=slug,
                        key=key, provider_post=payment_check)
    if not proof:
        # Do not acknowledge as processed: a genuine but early notice can retry.
        raise HTTPException(409, "Pagamento ainda não confirmado")
    settlement = service("/rest/v1/rpc/infinitepay_oneoff_settle", payload={
        "p_ref":ref, "p_handle":merchant, "p_transaction":proof["transaction_nsu"],
        "p_invoice":proof["invoice_slug"], "p_amount":proof["amount_cents"],
    }, method="POST")
    if not isinstance(settlement, dict) or not (
        settlement.get("duplicate") is True or
        (settlement.get("granted") is True and settlement.get("minutes") == minutes)
    ):
        raise HTTPException(409, "Crédito precisa de conferência")
    return {"status":"credited"}


async def notice_json(request):
    if request.headers.get("content-type", "").partition(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "Formato de aviso inválido")
    raw = bytearray()
    async for part in request.stream():
        if len(raw)+len(part) > MAX_NOTICE_BYTES:
            raise HTTPException(413, "Aviso excedeu o limite")
        raw.extend(part)
    try:
        body = json.loads(raw)
    except (ValueError, RecursionError):
        raise HTTPException(400, "Aviso inválido") from None
    if not isinstance(body, dict):
        raise HTTPException(400, "Aviso inválido")
    return body


def notice_rpc(action, payload):
    return service("/rest/v1/rpc/infinitepay_" + action + "_notice", payload=payload, method="POST")


def record_notice(body):
    merchant, _ = verified_merchant()
    ref = plain_ref(body)
    txn, slug = body.get("transaction_nsu"), body.get("invoice_slug")
    if not all(isinstance(x,str) and IDENTIFIER.fullmatch(x) for x in (txn, slug)):
        raise HTTPException(400, "Identificadores da transação inválidos")
    state = notice_rpc("record", {"p_ref":ref, "p_handle":merchant, "p_transaction":txn, "p_invoice":slug})
    if state == "done":
        return {"status":"credited"}
    if state == "queued":
        return {"status":"received"}
    if state == "not_found":
        raise HTTPException(404, "Pedido não encontrado")
    raise HTTPException(409, "Pagamento precisa de conferência")


def replay_one_notice():
    merchant, _ = verified_merchant()
    notice = notice_rpc("claim", {"p_handle":merchant})
    if not notice:
        return False
    try:
        credited = process_notice(notice).get("status") == "credited"
    except HTTPException:
        credited = False
    # A transient failure here leaves the lease in place. After expiry the
    # successor checks the provider again or observes the already-settled order.
    finished = notice_rpc("finish", {"p_id":notice["id"],"p_lease":notice["lease_id"],"p_ok":credited})
    if finished is not True:
        logging.getLogger(__name__).warning("infinitepay_notice_stale_lease")
    return True


async def replay_loop():
    while True:
        try:
            handled = await run_in_threadpool(replay_one_notice)
            await asyncio.sleep(1 if handled else 3)
        except Exception as exc:
            # Never log callback bodies, provider responses or credentials.
            logging.getLogger(__name__).warning("infinitepay_notice_replay_deferred %s", type(exc).__name__)
            await asyncio.sleep(10)


@router.post("/webhook")
async def webhook(request: HTTPRequest):
    # Acknowledge only after durable acceptance. No payment or balance is
    # accepted on the strength of this unsigned notification.
    verified_merchant()
    body = await notice_json(request)
    return await run_in_threadpool(record_notice, body)


@router.post("/verify")
async def verify_from_return(request: HTTPRequest, authorization: str | None = Header(default=None)):
    from .main import verified_user
    verified_merchant()
    user, _ = await run_in_threadpool(verified_user, authorization)
    body = await notice_json(request)
    return await run_in_threadpool(process_notice, body, user_id=user["id"])
