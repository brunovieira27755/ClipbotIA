"""Reconcile an Asaas one-off payment against the sealed, login-bound order.

Not a webhook handler by itself. The live router must authenticate a webhook
and establish its provider-issued payment ID before calling this function.
"""
import re
from .asaas_detached_offer import PAYMENT_ID, settled_detached_payment

HOLDS = frozenset(("REFUNDED", "REFUND_REQUESTED", "REFUND_IN_PROGRESS",
                   "CHARGEBACK_REQUESTED", "CHARGEBACK_DISPUTE", "AWAITING_CHARGEBACK_REVERSAL"))


def reconcile_detached(payment_id, *, read_payment, database, duration_days):
    if not isinstance(payment_id, str) or not PAYMENT_ID.fullmatch(payment_id):
        return {"ignored": True}
    if type(duration_days) is not int or not 1 <= duration_days <= 365:
        raise ValueError("Validade da oferta avulsa precisa estar definida")
    payment = read_payment("payments/" + payment_id)
    if not isinstance(payment, dict) or payment.get("id") != payment_id:
        return {"ignored": True}
    checkout = payment.get("checkoutSession")
    if not isinstance(checkout, str) or not re.fullmatch(r"[A-Za-z0-9_-]{4,90}", checkout):
        return {"ignored": True}
    rows = database("asaas_detached_promo_orders", params={"checkout_id": "eq."+checkout,
                     "select":"id,checkout_id,external_ref,offer_code,amount_cents,granted_minutes,state,payment_id",
                     "limit": "2"})
    if not isinstance(rows, list) or len(rows) != 1:
        return {"ignored": True}
    order = rows[0]
    if payment.get("externalReference") != order["external_ref"]:
        return {"ignored": True}
    if payment.get("status") in HOLDS or payment.get("refunds"):
        return database("rpc/asaas_detached_promo_hold",
                        body={"p_checkout":checkout,"p_payment":payment_id},method="POST")
    if order["state"] == "fulfilled":
        return {"duplicate": True} if order.get("payment_id") == payment_id else {"review": True}
    if not settled_detached_payment(order,payment):
        return {"ignored": True}
    return database("rpc/asaas_detached_promo_settle", body={
        "p_order":order["id"],"p_ref":order["external_ref"],"p_checkout":checkout,
        "p_payment":payment_id,"p_amount":order["amount_cents"],"p_duration_days":duration_days,
    },method="POST")
