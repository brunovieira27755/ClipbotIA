"""Server-side adapter for Rabbit’s one-off campaign."""
from dataclasses import dataclass
from datetime import datetime, timedelta
import logging
import re
from urllib.error import HTTPError
from urllib.parse import urlsplit

STARTER_CODE = "starter"
LEGACY_OFFERS = ("essencial", "creator")
OFFERS = {STARTER_CODE: (3_000,60,"Starter"), "essencial": (10_000,820,"Essencial"), "creator": (15_000,1630,"Creator")}
CURRENT_TERMS = "rabbit-avulso-pf-v2"
LEGACY_CABRAL_TERMS = CURRENT_TERMS + "-cabral30"
CABRAL_TERMS = CURRENT_TERMS + "-cabral30-bonus"
CABRAL_CODE = "CABRAL30"
PJ_TERMS = "rabbit-avulso-pj-v1"
PJ_CABRAL_TERMS = PJ_TERMS + "-cabral30-bonus"
BONUS_TERMS = frozenset({CABRAL_TERMS, PJ_CABRAL_TERMS})
HALF_TERMS = BONUS_TERMS | {CURRENT_TERMS, LEGACY_CABRAL_TERMS, PJ_TERMS}



def offer_values(offer, terms_version):
    amount, minutes, name = OFFERS[offer]
    # Starter is already the final quote; do not apply historical conversion.
    if offer != STARTER_CODE and terms_version in HALF_TERMS:
        minutes //= 2
        if terms_version == LEGACY_CABRAL_TERMS:
            amount = amount * 70 // 100
        elif terms_version in BONUS_TERMS:
            # Half up: Creator gains 244.5 min, rounded to 245 for the buyer.
            minutes = (minutes * 13 + 5) // 10
    return amount, minutes, name


HANDLE = re.compile(r"[a-z0-9][a-z0-9-]{2,63}")
REFERENCE = re.compile(r"rabbit-infinite-oneoff-[0-9a-f]{32}")
IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{3,160}")
CHECKOUT_HOSTS = frozenset({"buy.infinitepay.io", "checkout.infinitepay.io"})
LINK_FIELDS = ("url", "checkout_url", "link")
API = "https://api.checkout.infinitepay.io"
DASHBOARD = "https://app.rabbitdesign.com.br/dashboard"
NOTIFY = "https://app.rabbitdesign.com.br/api/checkout/infinitepay/avulso/webhook"


@dataclass(frozen=True)
class SealedQuote:
    order_ref: str
    handle: str
    offer: str
    valid_until: datetime
    created_at: datetime
    terms_version: str | None = None

    def __post_init__(self):
        if (not REFERENCE.fullmatch(self.order_ref) or not HANDLE.fullmatch(self.handle)
                or self.offer not in OFFERS
                or (self.offer == STARTER_CODE and self.terms_version != PJ_TERMS)):
            raise ValueError("Pedido avulso inválido")
        if (self.created_at.utcoffset() is None or self.valid_until.utcoffset() is None
                or not timedelta(minutes=10) <= self.valid_until - self.created_at <= timedelta(hours=24)):
            raise ValueError("Vencimento inválido")
        # Caller seals this exact quote once before the first provider request.
        # On an uncertain response don't create another order or recompute dates.


def provider_headers(key):
    if not isinstance(key,str) or not key.startswith("inchk_") or len(key)<20 or any(c.isspace() for c in key):
        raise ValueError("Chave privada do Checkout Integrado não configurada")
    return {"X-Api-Key":key}


def request_payload(quote):
    amount, minutes, name = offer_values(quote.offer, quote.terms_version)
    label = f"Rabbit Design · {name} avulso · {minutes:,} min".replace(",",".")
    label += " · minutos sem vencimento"
    return {"handle":quote.handle,"order_nsu":quote.order_ref,
            "items":[{"description":label,"quantity":1,"price":amount}],
            "redirect_url":DASHBOARD+"?infinitepay_return=1","webhook_url":NOTIFY,
            "options":{"single_payment":True,"require_delivery_address":False,
                       "valid_until":quote.valid_until.isoformat()}}


def validate_link_url(value):
    if not isinstance(value,str) or not value or len(value)>1000 or any(c.isspace() for c in value):
        raise ValueError("Link de checkout inválido")
    url = urlsplit(value)
    if (url.scheme!="https" or url.netloc not in CHECKOUT_HOSTS or not url.path.startswith("/")
            or len(url.path)<=1 or url.fragment or "\\" in value):
        raise ValueError("Link de checkout inválido")
    return value


def provider_checkout_url(result):
    if not isinstance(result, dict) or result.get("success") is False:
        raise ValueError("Resposta de checkout inválida")
    links = [validate_link_url(result[field]) for field in LINK_FIELDS if result.get(field) is not None]
    if not links or any(link != links[0] for link in links[1:]):
        raise ValueError("Resposta de checkout sem uma URL inequívoca")
    return links[0]


def verify_once(quote, *, order_nsu, transaction_nsu, invoice_slug, key, provider_post):
    """Return proof for a server-only idempotent grant. Never trusts webhook amounts."""
    if (order_nsu != quote.order_ref or not isinstance(transaction_nsu,str)
            or not IDENTIFIER.fullmatch(transaction_nsu) or not isinstance(invoice_slug,str)
            or not IDENTIFIER.fullmatch(invoice_slug)):
        return None
    response = provider_post(API+"/payment_check", {
        "handle":quote.handle,"order_nsu":quote.order_ref,
        "transaction_nsu":transaction_nsu,"slug":invoice_slug,
    },provider_headers(key))
    amount, minutes, _ = offer_values(quote.offer, quote.terms_version)
    if (not isinstance(response,dict) or response.get("success") is not True
            or response.get("paid") is not True or type(response.get("amount")) is not int
            or response["amount"]!=amount or response.get("capture_method") not in ("pix","credit_card")):
        return None
    # The BR checkout API prices items in BRL cents. If the provider also
    # supplies a currency, reject conflicting metadata for Starter.
    if quote.offer == STARTER_CODE and "currency" in response and response["currency"] != "BRL":
        return None
    for field,expected in (("handle",quote.handle),("order_nsu",quote.order_ref),
                           ("transaction_nsu",transaction_nsu),("slug",invoice_slug)):
        if field in response and response[field]!=expected:
            return None
    # paid_amount is deliberately ignored; it can include issuer fees.
    return {"order_ref":quote.order_ref,"transaction_nsu":transaction_nsu,
            "invoice_slug":invoice_slug,"amount_cents":amount,"minutes":minutes}


def stage_checkout(*, user_id, offer, terms_version, merchant, key, now,
                   studio_ready, db_rpc, provider_post, coupon=None, attempt=None):
    """Server-only orchestration; not exposed as an HTTP route.

    Only call with an authenticated user and merchant binding from trusted
    server configuration. studio_ready must be set by the integration, never
    accepted from the buyer. No retry after a possible upstream side effect.
    """
    from uuid import UUID

    if studio_ready is not True or not merchant or not HANDLE.fullmatch(merchant):
        return {"status": "closed"}
    headers = provider_headers(key)
    user_id = str(UUID(str(user_id)))
    if offer not in OFFERS or not isinstance(terms_version,str) or not HANDLE.fullmatch(terms_version):
        raise ValueError("Pacote ou condições do pedido inválidos")
    if now.utcoffset() is None:
        raise ValueError("Relógio do pedido inválido")
    reserve = {"p_user": user_id, "p_offer": offer, "p_handle": merchant, "p_terms_version": terms_version}
    if offer == STARTER_CODE:
        if attempt is None or coupon is not None or terms_version != PJ_TERMS:
            return {"status": "terms_unavailable"}
        # Starter does not create a post-payment coupon slot. Keep the two
        # existing package flows unchanged, including their coupon processing.
        row = db_rpc("rabbit_starter_reserve", reserve | {"p_attempt":attempt})
    elif attempt is not None:
        row = db_rpc("rabbit_repeat_topup_reserve", reserve | {"p_coupon":coupon,"p_attempt":attempt})
    elif coupon is not None:
        row = db_rpc("rabbit_partner_reserve", reserve | {"p_coupon": coupon})
    else:
        row = db_rpc("infinitepay_oneoff_reserve", reserve)
    if not isinstance(row,dict):
        raise ValueError("Resposta da reserva inválida")
    for flag in ("conflict","sold_out","capacity_held","terms_unavailable","coupon_invalid","coupon_conflict","attempt_conflict","active_purchase"):
        if row.get(flag) is True:
            return {"status": flag}
    amount,mins,_ = offer_values(offer, terms_version)
    if any(row.get(k) != v for k,v in {
        "user_id":user_id,"offer":offer,"handle":merchant,"terms_version":terms_version,
        "amount_cents":amount,"minutes":mins,
    }.items()):
        raise ValueError("Reserva não corresponde ao pedido")
    order_id = str(UUID(row["id"]))
    quote = SealedQuote(row["order_ref"],merchant,offer,
                        datetime.fromisoformat(row["valid_until"]),datetime.fromisoformat(row["created_at"]), terms_version)
    state = row["state"]
    if state == "settled":
        return {"status":"settled"}
    if state == "expired_unissued":
        return {"status":"expired"}
    recoverable = (state == "issuing" and attempt is not None and
                   row.get("checkout_recovery") == "authorized" and row.get("link_url") is None)
    if state == "issuing" and not recoverable:
        return {"status":"verification_required"}
    if quote.valid_until <= now:
        return {"status":"verification_required" if state=="issuing" or (state=="pending" and attempt is None) else "expired"}
    if state == "pending":
        return {"status":"pending","checkout_url":validate_link_url(row.get("link_url")),
                "valid_until":quote.valid_until.isoformat(),"order_ref":quote.order_ref}
    if state != "reserved" and not recoverable:
        raise ValueError("Estado do pedido inválido")
    if quote.valid_until <= now + timedelta(minutes=5):
        return {"status":"verification_required" if recoverable else "expired"}
    args = {"p_order": order_id, "p_user": user_id}
    # Recovery is operator-authorized only for a known 2xx response rejected
    # before a link was bound. Use the exact original quote, once under lock.
    claim = "rabbit_checkout_claim_recovery" if recoverable else "infinitepay_oneoff_claim_issue"
    if db_rpc(claim,args) is not True:
        return {"status":"verification_required"}
    phase = "provider_response"
    try:
        result = provider_post(API+"/links",request_payload(quote),headers)
        phase = "checkout_url"
        link = provider_checkout_url(result)
        phase = "persist_link"
        if db_rpc("infinitepay_oneoff_bind_link",args|{"p_url":link}) is not True:
            logging.getLogger(__name__).warning("infinitepay_avulso_issue phase=persist_link status=unbound")
            return {"status":"verification_required"}
    except Exception as err:
        # The outcome stays uncertain. Log an enum and numeric HTTP status only.
        # Do not log upstream bodies, URLs, exception text, keys or account data.
        status = err.code if isinstance(err, HTTPError) and type(err.code) is int else 0
        logging.getLogger(__name__).warning("infinitepay_avulso_issue phase=%s http=%d", phase, status)
        return {"status":"verification_required"}
    from .conversion import checkout_milestone
    checkout_milestone("checkout_link_issued", offer)
    return {"status":"pending","checkout_url":link,"valid_until":quote.valid_until.isoformat(),"order_ref":quote.order_ref}
