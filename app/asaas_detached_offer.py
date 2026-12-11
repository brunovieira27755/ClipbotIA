"""Pure contract for Rabbit's two one-off offers; not wired to live routes."""
from decimal import Decimal, InvalidOperation
import re

OFFERS = {"essencial": (10_000, 820, "Essencial"), "creator": (15_000, 1630, "Creator")}
REFERENCE = re.compile(r"rabbit-asaas-oneoff-[0-9a-f]{32}")
PROVIDER_ID = re.compile(r"[A-Za-z0-9_-]{4,90}")
PAYMENT_ID = re.compile(r"pay_[A-Za-z0-9_-]{4,86}")
DASHBOARD = "https://app.rabbitdesign.com.br/dashboard"
CUTS_PER_PODCAST = 10


def verify_offer(order):
    quote = OFFERS.get(order["offer_code"])
    if (not quote or order["amount_cents"] != quote[0]
        or order["granted_minutes"] != quote[1] or order.get("state") != "reserved"
        or not REFERENCE.fullmatch(order.get("external_ref") or "")):
        raise ValueError("Pedido avulso inválido")
    return quote


def podcast_equivalence(total_minutes):
    return divmod(total_minutes, 120)


def offer_copy(minutes):
    podcasts, remaining = podcast_equivalence(minutes)
    display = f"{minutes:,}".replace(",", ".")
    return (f"{display} min · equivalente a {podcasts} podcasts de 2h + {remaining} min"
            f" · até {CUTS_PER_PODCAST} cortes por podcast ({podcasts * CUTS_PER_PODCAST} nos episódios completos)")


def detached_checkout_payload(order):
    cents, minutes, name = verify_offer(order)
    return {
        "externalReference": order["external_ref"],
        "billingTypes": ["CREDIT_CARD", "PIX"], "chargeTypes": ["DETACHED"],
        "minutesToExpire": 30,
        "callback": {k: DASHBOARD for k in ("successUrl", "cancelUrl", "expiredUrl")},
        "items": [{"name": f"Rabbit Design · Pacote Avulso {name}",
                   "description": offer_copy(minutes) + ". Pagamento único, sem renovação.",
                   "quantity": 1, "value": cents // 100}],
    }


def settled_detached_payment(order, payment):
    """Use only an authenticated, canonical payment snapshot, never user input."""
    try:
        cents, _, _ = verify_offer(order)
        checkout = order.get("checkout_id") or ""
        value = Decimal(str(payment["value"]))
        return bool(
            value.is_finite() and value * 100 == cents
            and PROVIDER_ID.fullmatch(checkout)
            and PAYMENT_ID.fullmatch(payment.get("id") or "")
            and payment.get("checkoutSession") == checkout
            and payment.get("externalReference") == order["external_ref"]
            and payment.get("status") in ("CONFIRMED", "RECEIVED")
            and payment.get("billingType") in ("CREDIT_CARD", "PIX")
            and not payment.get("subscription")
            and not payment.get("installment")
            and not payment.get("paymentLink")
            and not payment.get("deleted")
            and not payment.get("refunds")
        )
    except (ValueError, InvalidOperation, KeyError, TypeError):
        return False
