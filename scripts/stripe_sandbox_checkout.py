"""Isolated Stripe Checkout probe. No Rabbit routes, database, real keys or live orders."""
import argparse
import json
import os
import re
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

ORIGIN = "https://api.stripe.com/v1"
RETURN = "https://app.rabbitdesign.com.br/"
PLANS = {"essencial": ("Essencial", 10_000), "creator": ("Creator", 15_000), "pro": ("Pro", 25_000)}


class ProbeError(RuntimeError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ProbeError("Redirecionamento bloqueado.")


def sandbox_key():
    key = os.getenv("RABBIT_STRIPE_TEST_KEY", "")
    if not re.fullmatch(r"(?:sk|rk)_test_[A-Za-z0-9]+", key):
        raise ProbeError("Configure uma chave de teste Stripe. Chaves de produção são recusadas.")
    return key


def stripe(path, *, fields=(), idempotency=None):
    if path != "/checkout/sessions" and not re.fullmatch(
        r"/checkout/sessions/cs_test_[A-Za-z0-9]+", path
    ):
        raise ProbeError("Operação não permitida neste teste.")
    if (path == "/checkout/sessions") != bool(fields):
        raise ProbeError("Operação fora do escopo.")
    headers = {"Authorization": "Bearer " + sandbox_key(), "Accept": "application/json",
               "Content-Type": "application/x-www-form-urlencoded"}
    if idempotency:
        headers["Idempotency-Key"] = idempotency
    url = ORIGIN + path
    if not fields:
        url += "?" + urlencode([("expand[]", "line_items")])
    req = Request(url, data=urlencode(fields).encode() if fields else None, headers=headers)
    try:
        with build_opener(NoRedirect()).open(req, timeout=12) as res:
            raw = res.read(131_073)
        if len(raw) > 131_072:
            raise ProbeError("Resposta acima do limite.")
        obj = json.loads(raw)
    except HTTPError as err:
        raise ProbeError(f"Stripe respondeu HTTP {err.code}; confira a chave de teste e as permissões.") from None
    except (OSError, ValueError) as err:
        raise ProbeError("Não foi possível validar a resposta da Stripe.") from None
    if not isinstance(obj, dict) or obj.get("livemode") is not False:
        raise ProbeError("A resposta não foi identificada como teste.")
    return obj


def plan_fields(plan):
    name, amount = PLANS[plan]
    return {
        "mode": "subscription",
        "payment_method_types[0]": "card",
        "line_items[0][price_data][currency]": "brl",
        "line_items[0][price_data][unit_amount]": str(amount),
        "line_items[0][price_data][recurring][interval]": "month",
        "line_items[0][price_data][product_data][name]": f"Rabbit Design · {name} (TESTE)",
        "line_items[0][quantity]": "1",
        "success_url": RETURN,
        "cancel_url": RETURN,
        "metadata[rabbit_probe]": "sandbox_only",
        "metadata[rabbit_plan]": plan,
    }


def unchecked_identity(row, plan):
    session = row.get("id", "")
    if (row.get("livemode") is not False or not isinstance(session, str)
            or not re.fullmatch(r"cs_test_[A-Za-z0-9]+", session)
            or row.get("mode") != "subscription"
            or row.get("metadata") != {"rabbit_probe": "sandbox_only", "rabbit_plan": plan}):
        raise ProbeError("A sessão não corresponde ao teste solicitado.")
    return session


def create(plan, run_id):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{8,48}", run_id):
        raise ProbeError("Escolha um identificador de rodada com 8 a 48 caracteres.")
    row = stripe("/checkout/sessions", fields=plan_fields(plan),
                 idempotency=f"rabbit-sandbox-v1-{plan}-{run_id}")
    session = unchecked_identity(row, plan)
    link = row.get("url")
    if not isinstance(link, str):
        raise ProbeError("URL de Checkout indisponível.")
    u = urlsplit(link)
    if (u.scheme, u.netloc, u.path) != ("https", "checkout.stripe.com", "/c/pay/" + session):
        raise ProbeError("URL fora do Checkout oficial de teste.")
    return {"mode": "test", "plan": plan, "id": session, "checkout_url": link}


def inspect(plan, session):
    if not re.fullmatch(r"cs_test_[A-Za-z0-9]+", session):
        raise ProbeError("Informe apenas uma sessão cs_test_.")
    row = stripe("/checkout/sessions/" + session)
    if unchecked_identity(row, plan) != session:
        raise ProbeError("A Stripe retornou uma sessão diferente.")
    lines = row.get("line_items")
    data = lines.get("data") if isinstance(lines, dict) else None
    if not isinstance(data, list) or len(data) != 1 or lines.get("has_more") is not False:
        raise ProbeError("Não foi possível verificar o item da sessão.")
    item = data[0]
    price = item.get("price") or {}
    recurring = price.get("recurring") or {}
    if (row.get("currency") != "brl" or row.get("amount_total") != PLANS[plan][1]
            or price.get("currency") != "brl" or price.get("unit_amount") != PLANS[plan][1]
            or item.get("quantity") != 1 or recurring.get("interval") != "month"
            or recurring.get("interval_count") != 1):
        raise ProbeError("Valor, moeda ou recorrência não correspondem ao plano.")
    return {"mode": "test", "plan": plan, "amount_cents": PLANS[plan][1],
            "test_payment_confirmed": row.get("status") == "complete" and row.get("payment_status") == "paid",
            "studio_activated": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("create", "inspect"))
    parser.add_argument("plan", choices=tuple(PLANS))
    parser.add_argument("run_or_session")
    args = parser.parse_args()
    try:
        result = (create if args.operation == "create" else inspect)(args.plan, args.run_or_session)
        print(json.dumps(result, ensure_ascii=False))
    except ProbeError as err:
        print(str(err), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
