"""Confirm a one-off payment without trusting browser/webhook claims or legacy orders."""
import asyncio
import json
import logging
import os
import uuid
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from fastapi import APIRouter, Header, HTTPException, Request as HTTPRequest
from starlette.concurrency import run_in_threadpool

from .infinitepay_oneoff import (
    API, HANDLE, IDENTIFIER, OFFERS, REFERENCE, CABRAL_CODE, CABRAL_TERMS,
    CURRENT_TERMS, PJ_TERMS, PJ_CABRAL_TERMS, LEGACY_OFFERS, STARTER_CODE,
    offer_values, SealedQuote, provider_headers, validate_link_url, verify_once, stage_checkout,
)
from .projects import service, worker_available
from .conversion import checkout_milestone

router = APIRouter(prefix="/api/checkout/infinitepay/avulso")
MAX_NOTICE_BYTES = 32_768


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def configured_merchants():
    # Keep credentials for issued orders independent of the profile selected
    # for new sales. Never substitute a different merchant on a missing key.
    if os.getenv("RABBIT_INFINITEPAY_ONEOFF_CONFIRMATIONS") != "1":
        raise HTTPException(503, "Confirmação avulsa não está configurada")
    merchants = {}
    for kind in ("PF", "PJ"):
        handle = os.getenv("RABBIT_INFINITEPAY_" + kind + "_HANDLE", "")
        key = os.getenv("RABBIT_INFINITEPAY_" + kind + "_KEY", "")
        if not handle and not key:
            continue
        try:
            if not HANDLE.fullmatch(handle) or handle in merchants or any(c[1] == key for c in merchants.values()):
                raise ValueError
            provider_headers(key)
        except ValueError:
            raise HTTPException(503, "Confirmação avulsa não está configurada") from None
        merchants[handle] = (kind,key)
    if not merchants:
        raise HTTPException(503, "Confirmação avulsa não está configurada")
    return merchants


def new_merchant_credentials():
    """Selection for future integration; does not enable sales or issue links."""
    selected = os.getenv("RABBIT_INFINITEPAY_ONEOFF_NEW_MERCHANT")
    for handle,(kind,key) in configured_merchants().items():
        if kind == selected:
            return handle,key
    raise HTTPException(503,"Perfil emissor do avulso não configurado")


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


def create_link(url, payload, headers):
    if url != API + "/links":
        raise ValueError("Endpoint de checkout inesperado")
    req = Request(url, method="POST", data=json.dumps(payload).encode(),
                  headers={**headers, "Accept":"application/json", "Content-Type":"application/json"})
    with build_opener(NoRedirect()).open(req, timeout=8) as response:
        raw = response.read(16_385)
        if len(raw) > 16_384:
            raise ValueError("Resposta do checkout excedeu o limite")
        return json.loads(raw)


def starter_checkout_ready():
    """Adding Starter is optional and fails closed without affecting old offers."""
    if (os.getenv("RABBIT_INFINITEPAY_STARTER_ENABLED") != "1"
            or os.getenv("RABBIT_INFINITEPAY_ONEOFF_NEW_MERCHANT") != "PJ"
            or os.getenv("RABBIT_INFINITEPAY_TERMS_VERSION") != PJ_TERMS):
        return False
    try:
        return service("/rest/v1/rpc/rabbit_starter_checkout_ready", payload={}, method="POST") is True
    except HTTPException:
        return False


def public_offer_codes():
    return ((STARTER_CODE,) + LEGACY_OFFERS if starter_checkout_ready() else LEGACY_OFFERS)


def offers_for_user(user_id, *, include_starter=True):
    mode = os.getenv("RABBIT_INFINITEPAY_ONEOFF_SALES")
    if mode not in ("pilot","public") or os.getenv("RABBIT_INFINITEPAY_STUDIO_ENABLED") != "1" or os.getenv("RABBIT_INFINITEPAY_ONEOFF_SUMMARIES") != "1":
        raise HTTPException(404, "Compras avulsas ainda fechadas")
    if mode == "pilot" and str(user_id) not in {x.strip() for x in os.getenv("RABBIT_INFINITEPAY_PILOT_USERS","").split(",") if x.strip()}:
        raise HTTPException(404, "Compras avulsas ainda fechadas")
    return (["essencial"] if mode == "pilot" else
            list(public_offer_codes() if include_starter else LEGACY_OFFERS))


def checkout_setup(coupon=None):
    from .seller_identity import public_disclosure_ready
    if not public_disclosure_ready():
        raise HTTPException(503, "Dados do vendedor indisponíveis")
    handle, key = new_merchant_credentials()
    version = os.getenv("RABBIT_INFINITEPAY_TERMS_VERSION","")
    kind = os.getenv("RABBIT_INFINITEPAY_ONEOFF_NEW_MERCHANT")
    if ((kind == "PJ" and version != PJ_TERMS)
            or (kind == "PF" and version in (PJ_TERMS, PJ_CABRAL_TERMS))):
        raise HTTPException(503, "Condições da compra não correspondem ao recebedor")
    if coupon == CABRAL_CODE:
        version = {CURRENT_TERMS: CABRAL_TERMS, PJ_TERMS: PJ_CABRAL_TERMS}.get(version)
        if not version:
            raise HTTPException(422, "Cupom indisponível.")
    if not HANDLE.fullmatch(version):
        raise HTTPException(503, "Condições da compra indisponíveis")
    if not worker_available() or service("/rest/v1/rpc/infinitepay_studio_ready", payload={}, method="POST") is not True:
        raise HTTPException(503, "Compras temporariamente pausadas. Nenhuma cobrança iniciada.")
    rows = service("/rest/v1/infinitepay_oneoff_terms", {"version":"eq."+version,"limit":"1",
        "select":"version,credit_days,terms_text,post_expiry_text"})
    if not rows or rows[0]["version"] != version or rows[0]["credit_days"] != 0:
        raise HTTPException(503, "Condições da compra indisponíveis")
    return rows[0], handle, key


def public_sales_ready():
    if (os.getenv("RABBIT_INFINITEPAY_ONEOFF_SALES") != "public"
        or os.getenv("RABBIT_INFINITEPAY_STUDIO_ENABLED") != "1"
        or os.getenv("RABBIT_INFINITEPAY_ONEOFF_SUMMARIES") != "1"):
        return False
    try:
        checkout_setup()
    except HTTPException:
        return False
    return True


def current_offer(user, code, coupon=None):
    if code not in offers_for_user(user["id"], include_starter=code == STARTER_CODE):
        raise HTTPException(404, "Pacote indisponível")
    if code == STARTER_CODE and coupon is not None:
        raise HTTPException(422, "Cupons não se aplicam ao Starter.")
    terms, handle, key = checkout_setup(coupon) if coupon else checkout_setup()
    if code == STARTER_CODE and terms.get("version") != PJ_TERMS:
        raise HTTPException(404, "Pacote indisponível")
    amount,minutes,name = offer_values(code, terms["version"])
    return {"code":code,"amount_cents":amount,"minutes":minutes,"name":name,**terms}, handle, key


@router.get("/catalogo")
def public_oneoff_catalog():
    """Public display only; never issues an order or returns merchant credentials."""
    from fastapi.responses import JSONResponse
    if os.getenv("RABBIT_INFINITEPAY_ONEOFF_SALES") != "public" or any(
        os.getenv(key) != "1" for key in (
            "RABBIT_INFINITEPAY_STUDIO_ENABLED", "RABBIT_INFINITEPAY_ONEOFF_SUMMARIES",
        )
    ):
        raise HTTPException(503, "Compras temporariamente indisponíveis")
    terms, _, _ = checkout_setup()
    if terms.get("version") != PJ_TERMS or terms.get("credit_days") != 0:
        raise HTTPException(503, "Condições da oferta indisponíveis")
    packages = []
    for code in public_offer_codes():
        amount, minutes, name = offer_values(code, terms["version"])
        packages.append({"code": code, "name": name, "amount_cents": amount, "minutes": minutes})
    return JSONResponse({
        "packages": packages,
        "terms_version": terms["version"],
        "provider": "InfinitePay",
        "billing": "one_off",
        "credit_days": 0,
    }, headers={"Cache-Control": "no-store"})


@router.get("/oferta/{code}")
def read_offer(code: str, authorization: str | None = Header(default=None), coupon: str | None = None):
    from .main import verified_user
    from fastapi.responses import JSONResponse
    user, _ = verified_user(authorization)
    from .partners import normalize_coupon
    coupon = normalize_coupon(coupon) if coupon else None
    offer, _, _ = current_offer(user, code, coupon) if coupon else current_offer(user, code)
    return JSONResponse(offer, headers={"Cache-Control":"private, no-store"})


@router.post("/checkout")
async def issue_checkout(request: HTTPRequest, authorization: str | None = Header(default=None)):
    return await issue_order(request, authorization)


@router.post("/rapido")
async def issue_quick_checkout(request: HTTPRequest, authorization: str | None = Header(default=None)):
    return await issue_order(request, authorization, quick=True)


async def issue_order(request, authorization, *, quick=False):
    from .main import verified_user
    from fastapi.responses import JSONResponse
    user, _ = await run_in_threadpool(verified_user, authorization)
    # Fail closed for unlisted accounts before parsing input or touching DB.
    codes = offers_for_user(user["id"], include_starter=False)
    body = await notice_json(request)
    code = body.get("offer")
    # current_offer checks the separate Starter readiness only when selected.
    known_package = type(code) is str and (code in codes or (code == STARTER_CODE and
                                      os.getenv("RABBIT_INFINITEPAY_ONEOFF_SALES") == "public"))
    required = {"offer","terms_version","accepted","attempt"}
    accepted_fields = (set(body) == required if quick else required <= set(body) <= required | {"coupon"})
    if not accepted_fields or not known_package or body.get("accepted") is not True:
        raise HTTPException(422, "Confira o pacote e aceite as condições da compra")
    try:
        attempt = uuid.UUID(body["attempt"]) if type(body["attempt"]) is str else None
    except ValueError:
        attempt = None
    if not attempt or attempt.version != 4 or str(attempt) != body["attempt"]:
        raise HTTPException(422, "Atualize a página para iniciar uma nova compra.")
    from .partners import normalize_coupon
    coupon = normalize_coupon(body["coupon"]) if "coupon" in body else None
    if code == STARTER_CODE and coupon is not None:
        raise HTTPException(422, "Cupons não se aplicam ao Starter.")
    offer, handle, key = await run_in_threadpool(current_offer, user, code, coupon) if coupon == CABRAL_CODE else await run_in_threadpool(current_offer, user, code)
    if body.get("terms_version") != offer["version"] or (quick and offer["version"] != PJ_TERMS):
        raise HTTPException(409, "As condições foram atualizadas. Confira o novo resumo antes de confirmar.")
    def rpc(name, data):
        if quick and name == "rabbit_repeat_topup_reserve":
            name = "rabbit_fast_checkout_reserve"
        return service("/rest/v1/rpc/"+name, payload=data, method="POST")
    def issue():
        return stage_checkout(user_id=user["id"], offer=code, terms_version=offer["version"],
                              merchant=handle, key=key, now=datetime.now(timezone.utc),
                              studio_ready=True, db_rpc=rpc, provider_post=create_link, attempt=str(attempt),
                              **({"coupon":coupon} if coupon is not None else {}))
    ret = await run_in_threadpool(issue)
    return JSONResponse(ret, headers={"Cache-Control":"private, no-store"})


def coupon_result(authorization, ref, code=None):
    from .main import verified_user
    from fastapi.responses import JSONResponse
    user, _ = verified_user(authorization)
    plain_ref({"order_nsu": ref})
    result = service("/rest/v1/rpc/rabbit_fast_checkout_coupon", method="POST", payload={
        "p_user": user["id"], "p_ref": ref, "p_code": code,
    })
    if not isinstance(result, dict) or result.get("status") == "not_found":
        raise HTTPException(404, "Pedido não encontrado")
    return JSONResponse(result, headers={"Cache-Control":"private, no-store"})


@router.get("/pedidos/{ref}/cupom")
def read_order_coupon(ref: str, authorization: str | None = Header(default=None)):
    return coupon_result(authorization, ref)


@router.post("/pedidos/{ref}/cupom")
async def redeem_order_coupon(ref: str, request: HTTPRequest, authorization: str | None = Header(default=None)):
    from .partners import normalize_coupon
    body = await notice_json(request)
    if set(body) != {"coupon"}:
        raise HTTPException(422, "Informe um cupom válido.")
    return await run_in_threadpool(coupon_result, authorization, ref, normalize_coupon(body["coupon"]))


def plain_ref(body):
    ref = body.get("order_nsu")
    if not isinstance(ref, str) or not REFERENCE.fullmatch(ref):
        raise HTTPException(400, "Pedido avulso inválido")
    return ref


def process_notice(body, *, user_id=None):
    merchants = configured_merchants()
    ref = plain_ref(body)
    slug = body.get("slug") if user_id is not None else body.get("invoice_slug")
    txn = body.get("transaction_nsu")
    if not all(isinstance(x,str) and IDENTIFIER.fullmatch(x) for x in (txn, slug)):
        raise HTTPException(400, "Identificadores da transação inválidos")
    query = {"select":"user_id,state,handle,offer,order_ref,valid_until,created_at,terms_version,amount_cents,minutes,transaction_nsu,invoice_slug",
             "order_ref":"eq."+ref, "limit":"1"}
    if user_id is not None:
        query["user_id"] = "eq."+str(uuid.UUID(str(user_id)))
    rows = service("/rest/v1/infinitepay_oneoff_orders", query)
    if not rows:
        raise HTTPException(404, "Pedido não encontrado")
    order = rows[0]
    merchant = order["handle"]
    if merchant not in merchants or order["order_ref"] != ref:
        raise HTTPException(409, "Pedido precisa de conferência")
    _, key = merchants[merchant]
    if order["state"] == "settled":
        if order["transaction_nsu"] == txn and order["invoice_slug"] == slug:
            return {"status":"credited"}
        raise HTTPException(409, "Pedido precisa de conferência")
    if order["state"] != "pending":
        raise HTTPException(409, "Pedido ainda não pode ser confirmado")
    quote = SealedQuote(ref, merchant, order["offer"], datetime.fromisoformat(order["valid_until"]),
                        datetime.fromisoformat(order["created_at"]), order.get("terms_version"))
    amount, minutes, _ = offer_values(quote.offer, quote.terms_version)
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
    if settlement.get("granted") is True and settlement.get("duplicate") is not True:
        checkout_milestone("purchase_confirmed", quote.offer)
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
    merchants = configured_merchants()
    ref = plain_ref(body)
    txn, slug = body.get("transaction_nsu"), body.get("invoice_slug")
    if not all(isinstance(x,str) and IDENTIFIER.fullmatch(x) for x in (txn, slug)):
        raise HTTPException(400, "Identificadores da transação inválidos")
    rows = service("/rest/v1/infinitepay_oneoff_orders",{
        "select":"handle","order_ref":"eq."+ref,"limit":"1",
    })
    if not rows or rows[0]["handle"] not in merchants:
        raise HTTPException(404,"Pedido não encontrado")
    merchant = rows[0]["handle"]
    state = notice_rpc("record", {"p_ref":ref, "p_handle":merchant, "p_transaction":txn, "p_invoice":slug})
    if state == "done":
        return {"status":"credited"}
    if state == "queued":
        return {"status":"received"}
    if state == "not_found":
        raise HTTPException(404, "Pedido não encontrado")
    raise HTTPException(409, "Pagamento precisa de conferência")


def replay_one_notice():
    for merchant in configured_merchants():
        notice = notice_rpc("claim", {"p_handle":merchant})
        if notice:
            reconcile_leased_notice(notice)
            return True
    return False


def reconcile_leased_notice(notice):
    try:
        credited = process_notice(notice).get("status") == "credited"
    except HTTPException:
        credited = False
    # A transient failure here leaves the lease in place. After expiry the
    # successor checks the provider again or observes the already-settled order.
    finished = notice_rpc("finish", {"p_id":notice["id"],"p_lease":notice["lease_id"],"p_ok":credited})
    if finished is not True:
        logging.getLogger(__name__).warning("infinitepay_notice_stale_lease")


def read_only_merchant_probe():
    """Observe the payment-check transport with a deliberately nonexistent payment.

    This does not generate a link, use a buyer order, or invoke settlement.
    A negative response is expected and cannot confirm contactless sales or capture.
    """
    log = logging.getLogger(__name__)
    try:
        merchant, key = new_merchant_credentials()
        probe = {"handle": merchant, "order_nsu": "rabbit-read-only-probe",
                 "transaction_nsu": str(uuid.uuid4()), "slug": uuid.uuid4().hex}
        req = Request(API+"/payment_check", method="POST", data=json.dumps(probe).encode(),
                      headers={**provider_headers(key),"Content-Type":"application/json","Accept":"application/json"})
        with build_opener(NoRedirect()).open(req, timeout=5) as response:
            payload = json.loads(response.read(16_385))
            expected = isinstance(payload,dict) and (payload.get("paid") is False or payload.get("success") is False)
            log.warning("infinitepay_merchant_probe http=%d negative=%s", response.status, expected)
    except HTTPError as exc:
        log.warning("infinitepay_merchant_probe http=%d", exc.code)
    except HTTPException:
        log.warning("infinitepay_merchant_probe configuration_unavailable")
    except Exception:
        log.warning("infinitepay_merchant_probe response_unavailable")


def recover_reviewed_checkout():
    """Resume one operator-reviewed, unexposed checkout using its stored quote."""
    if os.getenv("RABBIT_INFINITEPAY_ONEOFF_SALES") != "public":
        return
    from .seller_identity import public_disclosure_ready
    if not public_disclosure_ready():
        return
    handle, key = new_merchant_credentials()
    rows = service("/rest/v1/infinitepay_oneoff_orders", {
        "select":"user_id,offer,terms_version,checkout_coupon,checkout_attempt",
        "handle":"eq."+handle,"state":"eq.issuing","checkout_recovery":"eq.authorized",
        "link_url":"is.null","order":"created_at.asc","limit":"1",
    })
    if not rows:
        return
    row = rows[0]
    attempt = row["checkout_attempt"]
    if not attempt:
        return
    def rpc(name, data):
        return service("/rest/v1/rpc/"+name,payload=data,method="POST")
    result = stage_checkout(user_id=row["user_id"],offer=row["offer"],
        terms_version=row["terms_version"],merchant=handle,key=key,now=datetime.now(timezone.utc),
        studio_ready=True,db_rpc=rpc,provider_post=create_link,coupon=row["checkout_coupon"],attempt=attempt)
    logging.getLogger(__name__).info("infinitepay_checkout_review status=%s",result["status"])


async def replay_loop():
    if os.getenv("RABBIT_INFINITEPAY_READ_ONLY_PROBE") == "1" and os.getenv("RABBIT_INFINITEPAY_ONEOFF_SALES") == "off":
        await run_in_threadpool(read_only_merchant_probe)
    try:
        await run_in_threadpool(recover_reviewed_checkout)
    except Exception as exc:
        logging.getLogger(__name__).warning("infinitepay_checkout_review_deferred %s", type(exc).__name__)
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
    configured_merchants()
    body = await notice_json(request)
    return await run_in_threadpool(record_notice, body)


@router.post("/verify")
async def verify_from_return(request: HTTPRequest, authorization: str | None = Header(default=None)):
    from .main import verified_user
    configured_merchants()
    user, _ = await run_in_threadpool(verified_user, authorization)
    body = await notice_json(request)
    return await run_in_threadpool(process_notice, body, user_id=user["id"])


def order_history_enabled():
    # Match the existing purchaser-summary rollout; retain a separate kill switch.
    return (os.getenv("RABBIT_INFINITEPAY_ONEOFF_ORDER_HISTORY", "1") == "1"
            and os.getenv("RABBIT_INFINITEPAY_ONEOFF_SUMMARIES") == "1")


@router.get("/pedidos")
def my_orders(authorization: str | None = Header(default=None)):
    """Recent own orders only; does not check, issue or settle a payment."""
    from .main import verified_user
    from fastapi.responses import JSONResponse

    if not order_history_enabled():
        raise HTTPException(404, "Histórico indisponível")
    user, _ = verified_user(authorization)
    owner = str(uuid.UUID(str(user["id"])))
    rows = service("/rest/v1/infinitepay_oneoff_orders", {
        "select": "user_id,order_ref,offer,amount_cents,minutes,state,created_at,valid_until,confirmed_at",
        "user_id": "eq." + owner, "order": "created_at.desc,id.desc", "limit": "20",
    })
    if not isinstance(rows, list):
        raise HTTPException(503, "Não foi possível consultar os pedidos")
    result = []
    now = datetime.now(timezone.utc)
    for row in rows[:20]:
        if not isinstance(row, dict) or row.get("user_id") != owner or row.get("offer") not in OFFERS:
            continue
        ref = row.get("order_ref")
        amount, minutes = row.get("amount_cents"), row.get("minutes")
        if (not isinstance(ref, str) or not REFERENCE.fullmatch(ref)
                or type(amount) is not int or type(minutes) is not int or min(amount, minutes) <= 0):
            continue
        try:
            created = datetime.fromisoformat(row["created_at"])
            expiry = datetime.fromisoformat(row["valid_until"])
            if created.tzinfo is None or expiry.tzinfo is None:
                continue
        except (KeyError, TypeError, ValueError):
            continue
        state = row.get("state")
        settled_at = row.get("confirmed_at")
        if state == "settled" and isinstance(settled_at, str):
            try:
                confirmed_at = datetime.fromisoformat(settled_at)
                state = "confirmed" if confirmed_at.tzinfo is not None else "checking"
            except ValueError:
                state = "checking"
        elif state == "pending":
            state = "expired_link" if expiry <= now else "pending"
        elif state in ("expired_unissued", "reserved", "issuing", "settled"):
            state = "checking"
        else:
            continue
        result.append({"order_ref": ref, "offer": row["offer"], "amount_cents": amount,
                       "minutes": minutes, "state": state, "created_at": created.isoformat()})
    return JSONResponse({"orders": result}, headers={"Cache-Control":"private, no-store"})


@router.get("/pedidos/{order_ref}/retomar")
def resume_order(order_ref: str, authorization: str | None = Header(default=None)):
    """Read an existing own link. Never reserve, issue or charge another order."""
    from .main import verified_user
    from fastapi.responses import JSONResponse

    if not order_history_enabled():
        raise HTTPException(404, "Histórico indisponível")
    user, _ = verified_user(authorization)
    owner = str(uuid.UUID(str(user["id"])))
    ref = plain_ref({"order_nsu":order_ref})
    response_headers = {"Cache-Control":"private, no-store", "Referrer-Policy":"no-referrer"}

    def reply(state, **details):
        return JSONResponse({"state":state, **details}, headers=response_headers)

    spec = {"select":"id,user_id,state,order_ref,handle,valid_until,link_url",
            "order_ref":"eq."+ref,"user_id":"eq."+owner,"limit":"1"}
    def own_order():
        rows = service("/rest/v1/infinitepay_oneoff_orders", spec)
        if not isinstance(rows, list):
            raise HTTPException(503, "Não foi possível consultar o pedido")
        if len(rows) != 1 or rows[0].get("user_id") != owner or rows[0].get("order_ref") != ref:
            raise HTTPException(404, "Pedido não encontrado")
        return rows[0]

    order = own_order()
    if order.get("state") == "settled":
        return reply("confirmed")
    if order.get("state") != "pending":
        return reply("checking")
    try:
        expires = datetime.fromisoformat(order["valid_until"])
        if expires.tzinfo is None:
            return reply("checking")
        if expires <= datetime.now(timezone.utc):
            return reply("expired_link")
        row_id = str(uuid.UUID(order["id"]))
        url = validate_link_url(order["link_url"])
    except (KeyError, TypeError, AttributeError, ValueError):
        return reply("checking")
    if order.get("handle") not in configured_merchants():
        return reply("checking")
    # Any known notice is reconciled by the existing worker, not by reissuing or
    # sending a customer back to pay. A missing notice is not payment proof.
    notices = service("/rest/v1/infinitepay_oneoff_notices", {
        "select":"state","order_id":"eq."+row_id,"limit":"1",
    })
    if not isinstance(notices, list):
        raise HTTPException(503, "Não foi possível consultar a confirmação")
    if notices:
        return reply("checking")
    # Re-read immediately before returning the immutable same single-payment
    # link to narrow the gap in which the asynchronous worker can settle it.
    current = own_order()
    if current.get("state") == "settled":
        return reply("confirmed")
    if current != order or expires <= datetime.now(timezone.utc):
        return reply("checking")
    return reply("pending", checkout_url=url)


@router.get("/pedidos/{order_ref}/resumo.txt")
def order_summary(order_ref: str, authorization: str | None = Header(default=None)):
    from .main import verified_user
    from fastapi.responses import PlainTextResponse
    from zoneinfo import ZoneInfo

    # Access to a purchaser's copy is independent of whether new links or
    # incoming confirmations are enabled, and does not require Studio access.
    if os.getenv("RABBIT_INFINITEPAY_ONEOFF_SUMMARIES") != "1":
        raise HTTPException(404, "Resumo indisponível")
    user, _ = verified_user(authorization)
    ref = plain_ref({"order_nsu":order_ref})
    summary = service("/rest/v1/rpc/infinitepay_oneoff_summary", payload={
        "p_user":str(uuid.UUID(str(user["id"]))), "p_ref":ref,
    }, method="POST")
    if not summary:
        raise HTTPException(404, "Pedido não encontrado")

    def local_date(value):
        return datetime.fromisoformat(value).astimezone(ZoneInfo("America/Sao_Paulo")).strftime("%d/%m/%Y, %H:%M:%S %z")

    amount, minutes = summary["price_cents"], summary["minutes"]
    offer_details = OFFERS.get(summary["offer"])
    name = offer_details[2] if offer_details else None
    if not name or summary["order_ref"] != ref:
        raise HTTPException(409, "Resumo precisa de conferência")
    credits_expire = summary["credit_days"] != 0
    lines = ["RABBIT DESIGN | RESUMO DO PEDIDO AVULSO", f"Pedido: {ref}",
             f"{name} avulso: R$ {amount//100},{amount%100:02d} | " + f"{minutes:,}".replace(",",".") + " minutos",
             "Compra única, sem renovação.", "", f"Condições: versão {summary['terms_version']}",
             (f"Prazo: {summary['credit_days']} dias a partir do registro da confirmação no Rabbit."
              if credits_expire else "Os minutos comprados não têm prazo de validade.")]
    if summary["state"] == "settled":
        lines += [f"Confirmação registrada em {local_date(summary['confirmed_at'])}."]
        if credits_expire:
            lines += [f"Validade dos minutos até {local_date(summary['expires_at'])}."]
    else:
        lines += ["Pagamento não confirmado no Rabbit. Esta cópia não é um comprovante.",
                  "Se você já pagou, não faça outro pagamento enquanto o pedido estiver em conferência."]
    lines += ["", summary["terms_text"], "", ("Depois do vencimento: " if credits_expire else "Arquivos e exportações: ")+summary["post_expiry_text"], "",
              "Atendimento, reembolso ou arrependimento: https://app.rabbitdesign.com.br/ajuda#help-refund",
              "Este resumo não substitui o comprovante de pagamento da InfinitePay."]
    return PlainTextResponse("\n".join(lines)+"\n", headers={
        "Content-Disposition":'attachment; filename="rabbit-resumo-avulso.txt"',
        "Cache-Control":"private, no-store",
    })
