"""Owner-only, sandbox-only check. No customer, payment or database calls."""
import json
import re
import threading
import time
import uuid
from urllib.error import HTTPError
from urllib.request import Request, build_opener

from fastapi import HTTPException

from .asaas_live import NoRedirect, checkout_payload
from .asaas_sandbox import ORIGIN, enabled, key

_cooldown = threading.Lock()
_next_run = 0.0


def _post(path, payload, token):
    request = Request(ORIGIN + path, method="POST",
        data=json.dumps(payload).encode() if payload is not None else b"",
        headers={"access_token":token, "Content-Type":"application/json", "Accept":"application/json",
                 "User-Agent":"RabbitDesignSandboxContract/1.0"})
    with build_opener(NoRedirect()).open(request, timeout=9) as res:
        data=res.read(65537)
    if len(data)>65536:
        raise ValueError("response too large")
    return json.loads(data)


def _rejection(error):
    if error.code in (401,403):
        return "auth"
    if error.code != 400:
        return "uncertain"
    try:
        # Classify only the documented fields, never return provider descriptions.
        raw=error.read(8192).decode().casefold()
    except (OSError,UnicodeError):
        return "rejected"
    if "enddate" in raw or "data final" in raw:
        return "end_date"
    if "nextduedate" in raw or "data da primeira" in raw or "data do primeiro" in raw:
        return "due_date"
    return "rejected"


def probe():
    global _next_run
    if not enabled():
        raise HTTPException(404,"Ambiente de testes desativado")
    token=key()
    with _cooldown:
        if time.monotonic() < _next_run:
            raise HTTPException(429,"Uma validação já foi solicitada recentemente")
        _next_run=time.monotonic()+300
    posted=checkout_payload("rabbit-asaas-contract-qa-"+uuid.uuid4().hex,"essencial",10000,pilot=False)
    try:
        result=_post("/v3/checkouts",posted,token)
    except HTTPError as exc:
        return {"result":_rejection(exc)}
    except (OSError,ValueError):
        return {"result":"uncertain"}
    cid=result.get("id") if isinstance(result,dict) else None
    if not isinstance(cid,str) or not re.fullmatch(r"[A-Za-z0-9_-]{4,90}",cid):
        return {"result":"uncertain"}
    sub=result.get("subscription")
    recurring=isinstance(sub,dict) and sub.get("cycle")=="MONTHLY" and sub.get("endDate") is None
    try:
        close=_post("/v3/checkouts/"+cid+"/cancel",None,token)
    except (OSError,ValueError):
        close=None
    return {"result":"accepted","recurring_without_end_date":recurring,
            "canceled":isinstance(close,dict) and close.get("id")==cid and close.get("status")=="CANCELED"}
