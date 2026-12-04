"""Reconcile only Sandbox card payments already linked to a Rabbit test checkout."""
import re
from datetime import date

from fastapi import HTTPException

from .commerce import db, jsonrequest

PAYMENT_EVENTS = frozenset({
    "PAYMENT_CREATED", "PAYMENT_CONFIRMED", "PAYMENT_RECEIVED", "PAYMENT_OVERDUE",
    "PAYMENT_REFUNDED", "PAYMENT_PARTIALLY_REFUNDED", "PAYMENT_DELETED",
    "PAYMENT_CREDIT_CARD_CAPTURE_REFUSED", "PAYMENT_CHARGEBACK_REQUESTED",
    "PAYMENT_CHARGEBACK_DISPUTE", "PAYMENT_AWAITING_CHARGEBACK_REVERSAL",
})
QA_STATES = {
    "PENDING": "pending", "CONFIRMED": "paid", "RECEIVED": "paid",
    "OVERDUE": "overdue", "REFUNDED": "refunded", "REFUND_REQUESTED": "disputed",
    "REFUND_IN_PROGRESS": "disputed", "CHARGEBACK_REQUESTED": "disputed",
    "CHARGEBACK_DISPUTE": "disputed", "AWAITING_CHARGEBACK_REVERSAL": "disputed",
    "DUNNING_REQUESTED": "overdue", "AWAITING_RISK_ANALYSIS": "pending",
}


def valid_id(value, prefix):
    return isinstance(value, str) and re.fullmatch(prefix + r"[A-Za-z0-9_]{4,90}", value) is not None


def reconcile(payment_id):
    from .asaas_sandbox import ORIGIN, cents, checkout_id, enabled, key
    if not enabled():
        raise HTTPException(404, "Sandbox desativado")
    if not valid_id(payment_id, "pay_"):
        raise HTTPException(422, "Identificador da cobrança inválido")
    headers = {"access_token": key(), "User-Agent": "RabbitDesignSandbox/1.0"}

    def fetch(path):
        return jsonrequest(ORIGIN + "/v3/" + path, headers=headers)

    payment = fetch("payments/" + payment_id)
    if payment.get("id") != payment_id or payment.get("billingType") != "CREDIT_CARD":
        return {"ignored": True}
    sid = payment.get("subscription")
    if not valid_id(sid, "sub_"):
        return {"ignored": True}
    direct = payment.get("checkoutSession")
    linked = db("asaas_qa_subscription_links", {
        "subscription_id": "eq." + sid, "select": "checkout_id", "limit": "1",
    })
    if direct:
        cid = checkout_id(direct)
        if linked and linked[0]["checkout_id"] != cid:
            raise HTTPException(409, "Vínculo da assinatura de teste divergente")
    elif linked:
        cid = linked[0]["checkout_id"]
    else:
        return {"ignored": True}
    orders = db("asaas_qa_orders", {"checkout_id": "eq." + cid, "select": "amount_cents,state", "limit": "1"})
    if not orders or orders[0]["state"] not in {"pending", "paid"}:
        return {"ignored": True}
    expected = orders[0]["amount_cents"]
    if cents(payment.get("value")) != expected:
        raise HTTPException(409, "Valor da cobrança de teste divergente")
    state = QA_STATES.get(payment.get("status"))
    if payment.get("deleted") is True:
        state = "deleted"
    # Asaas can retain RECEIVED on a partially refunded card payment.
    # Never use its status alone when the canonical resource lists refunds.
    if payment.get("refunds") and state != "refunded":
        state = "disputed"
    if state is None:
        return {"ignored": True}
    if not linked:
        sub = fetch("subscriptions/" + sid)
        if (sub.get("id") != sid or sub.get("billingType") != "CREDIT_CARD"
                or sub.get("cycle") != "MONTHLY" or sub.get("customer") != payment.get("customer")
                or cents(sub.get("value")) != expected):
            raise HTTPException(409, "Assinatura de teste incompatível")
    try:
        due = date.fromisoformat(payment.get("dueDate")).isoformat()
    except (TypeError, ValueError):
        raise HTTPException(422, "Vencimento da cobrança inválido") from None
    return db("rpc/record_asaas_qa_cycle", body={
        "p_checkout": cid, "p_subscription": sid, "p_payment": payment_id,
        "p_amount": expected, "p_due": due, "p_state": state, "p_direct": bool(direct),
    }, method="POST")


def accept_payment_event(body):
    payment = body.get("payment")
    if not isinstance(payment, dict):
        raise HTTPException(422, "Evento de cobrança inválido")
    # Financial status, identifiers and amount are read directly from the Sandbox.
    return reconcile(payment.get("id"))
