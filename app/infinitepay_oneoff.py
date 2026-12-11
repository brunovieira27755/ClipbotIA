"""Draft adapter for Rabbit's one-off campaign, intentionally not routed live."""
from dataclasses import dataclass
from datetime import datetime, timedelta
import re
from urllib.parse import urlsplit

OFFERS = {"essencial": (10_000,820,"Essencial"), "creator": (15_000,1630,"Creator")}
HANDLE = re.compile(r"[a-z0-9][a-z0-9-]{2,63}")
REFERENCE = re.compile(r"rabbit-infinite-oneoff-[0-9a-f]{32}")
IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{3,160}")
CHECKOUT_HOST = "buy.infinitepay.io"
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

    def __post_init__(self):
        if (not REFERENCE.fullmatch(self.order_ref) or not HANDLE.fullmatch(self.handle)
                or self.offer not in OFFERS):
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
    amount, minutes, name = OFFERS[quote.offer]
    podcasts, remaining = divmod(minutes, 120)
    label = f"Rabbit Design · {name} avulso · {minutes:,} min".replace(",",".")
    label += f" · créditos equivalentes a {podcasts} podcasts de 2h + {remaining} min · até 10 cortes por podcast"
    return {"handle":quote.handle,"order_nsu":quote.order_ref,
            "items":[{"description":label,"quantity":1,"price":amount}],
            "redirect_url":DASHBOARD,"webhook_url":NOTIFY,
            "options":{"single_payment":True,"valid_until":quote.valid_until.isoformat()}}


def validate_link_url(value):
    if not isinstance(value,str) or not value or len(value)>1000 or any(c.isspace() for c in value):
        raise ValueError("Link de checkout inválido")
    url = urlsplit(value)
    if (url.scheme!="https" or url.netloc!=CHECKOUT_HOST or not url.path.startswith("/")
            or len(url.path)<=1 or url.fragment or "\\" in value):
        raise ValueError("Link de checkout inválido")
    return value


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
    amount, minutes, _ = OFFERS[quote.offer]
    if (not isinstance(response,dict) or response.get("success") is not True
            or response.get("paid") is not True or type(response.get("amount")) is not int
            or response["amount"]!=amount or response.get("capture_method") not in ("pix","credit_card")):
        return None
    for field,expected in (("handle",quote.handle),("order_nsu",quote.order_ref),
                           ("transaction_nsu",transaction_nsu),("slug",invoice_slug)):
        if field in response and response[field]!=expected:
            return None
    # paid_amount is deliberately ignored; it can include issuer fees.
    return {"order_ref":quote.order_ref,"transaction_nsu":transaction_nsu,
            "invoice_slug":invoice_slug,"amount_cents":amount,"minutes":minutes}
