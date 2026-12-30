"""Rabbit Design Cloud: public plans + Supabase Auth entitlement checks.
Asaas is the only public checkout; links never activate subscriptions by themselves.
"""
import asyncio
import json
import os
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from fastapi import FastAPI, Header, HTTPException, Request as HTTPRequest
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from .admin_security import is_owner, require_owner
from .public_discovery import render_home, router as public_discovery_router
from .landing_analytics import landing_analytics_allowed

BASE_DIR = Path(__file__).resolve().parent.parent
SUPABASE_URL = os.getenv("SUPABASE_URL", "https://cyijeviwqusrgpoqbugx.supabase.co").rstrip("/")
# Publishable keys are intended for browser distribution; never use service_role here.
SUPABASE_KEY = os.getenv("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_k34sBQNOO7V9IAZV77lpQQ_CS2bj6ze")
@asynccontextmanager
async def lifespan(_app):
    task = None
    if os.getenv("RABBIT_INFINITEPAY_ONEOFF_CONFIRMATIONS") == "1":
        from .infinitepay_confirmation import replay_loop
        task = asyncio.create_task(replay_loop())
    try:
        yield
    finally:
        if task is not None:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task


app = FastAPI(title="Rabbit Design Cloud", version="0.2.0", docs_url=None, redoc_url=None, lifespan=lifespan)

@app.middleware("http")
async def security_headers(request,call_next):
    """Prevent framing/sniffing and avoid caching private pages and API responses."""
    response=await call_next(request)
    response.headers["X-Content-Type-Options"]="nosniff"
    response.headers["X-Frame-Options"]="DENY"
    response.headers["Referrer-Policy"]="no-referrer"
    response.headers["Permissions-Policy"]="camera=(), microphone=(), geolocation=(), payment=()"
    # Studio renders local file previews and owner-authorized, short-lived Storage
    # URLs directly in <video>. Other pages keep the restrictive media default.
    media_directive = ""
    media_connect = ""
    if request.url.path == "/studio":
        storage = urlsplit(SUPABASE_URL)
        media_directive = f"; media-src 'self' blob: {storage.scheme}://{storage.netloc}"
        import private_media
        if private_media.enabled():
            try:
                media_connect = " "+private_media.origin()
                media_directive += media_connect
            except (ValueError,RuntimeError):pass
    analytics = (response.status_code == 200 and response.headers.get("Content-Type", "").startswith("text/html")
                 and landing_analytics_allowed(request))
    clarity_scripts = " https://www.clarity.ms https://scripts.clarity.ms" if analytics else ""
    clarity_connect = " https://*.clarity.ms" if analytics else ""
    image_hosts = "https://*.clarity.ms" if analytics else "https:"
    response.headers["Content-Security-Policy"]=(
        "default-src 'self'; base-uri 'self'; object-src 'none'; frame-ancestors 'none'; "
        f"script-src 'self'{clarity_scripts}; style-src 'self' 'unsafe-inline'; "
        f"img-src 'self' data: {image_hosts}; font-src 'self' data:; "
        "connect-src 'self' "+SUPABASE_URL+clarity_connect+media_connect+"; form-action 'self'"+media_directive
    )
    if (request.url.path == "/" and "auth" in request.query_params) or request.url.path.startswith("/api/") or request.url.path in (
        "/auth/callback","/auth/reset","/dashboard","/studio","/admin"
    ):
        response.headers["Cache-Control"]="no-store"
    if request.url.scheme=="https":
        response.headers["Strict-Transport-Security"]="max-age=31536000; includeSubDomains"
    return response


LOCAL_PLANS = [
    {"code":"essencial","display_name":"Essencial","price_brl":100,"included_minutes":320},
    {"code":"creator","display_name":"Creator","price_brl":150,"included_minutes":430},
    {"code":"studio","display_name":"Pro","price_brl":250,"included_minutes":None},
]

def supabase_request(path, *, token=None, method="GET", payload=None, query=None):
    url = SUPABASE_URL + path + (("?" + urlencode(query)) if query else "")
    headers = {"apikey":SUPABASE_KEY,"Accept":"application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    if payload is not None:
        headers["Content-Type"] = "application/json"
    req = Request(url, headers=headers, method=method, data=json.dumps(payload).encode("utf-8") if payload is not None else None)
    try:
        with urlopen(req, timeout=10) as response:
            data = response.read()
            return json.loads(data) if data else None
    except HTTPError as exc:
        if exc.code in (401,403):
            raise HTTPException(status_code=401 if path.startswith("/auth/") else 403, detail="Acesso não autorizado") from exc
        raise HTTPException(status_code=502, detail="Serviço de autenticação/dados indisponível") from exc
    except (URLError, ValueError, TimeoutError) as exc:
        raise HTTPException(status_code=503, detail="Supabase temporariamente indisponível") from exc

def verified_user(auth_header):
    if not auth_header or not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Faça login primeiro")
    token = auth_header[7:].strip()
    if not token or len(token)>8192:
        raise HTTPException(status_code=401,detail="Token inválido")
    user = supabase_request("/auth/v1/user",token=token)
    if not isinstance(user,dict) or not user.get("id"):
        raise HTTPException(status_code=401,detail="Sessão inválida")
    return user,token

def active_subscription(rows):
    now = datetime.now(timezone.utc)
    for row in sorted(rows, key=lambda x: (x.get("plan_code")=="studio",x.get("period_end") or ""),reverse=True):
        if row.get("status") != "active":
            continue
        try:
            expires = datetime.fromisoformat(row["period_end"].replace("Z","+00:00"))
        except (TypeError, ValueError, AttributeError):
            continue
        if expires.tzinfo and expires > now:
            return row
    return None

@app.api_route("/", methods=["GET", "HEAD"], response_class=HTMLResponse)
def home(request: HTTPRequest):
    return render_home(request)


app.include_router(public_discovery_router)
from .conversion import router as conversion_router
app.include_router(conversion_router)

@app.get("/api/health")
def health():
    return {"status":"ok","service":"rabbit-design-cloud","mode":"auth_preview"}

@app.get("/api/health/editor")
def editor_readiness():
    """Worker readiness is separate from HTTP process liveness."""
    from .projects import worker_available
    online = worker_available()
    return JSONResponse(
        {"status": "ready" if online else "unavailable", "worker_online": online},
        status_code=200 if online else 503,
    )

def welcome_offer_enabled():
    return os.getenv("RABBIT_WELCOME_MINUTES_ENABLED") == "1" and os.getenv("RABBIT_INFINITEPAY_STUDIO_ENABLED") == "1"


@app.get("/api/config")
def config():
    from .asaas_live import public_checkout_ready
    from .infinitepay_confirmation import public_sales_ready, order_history_enabled
    billing_mode="asaas_public_subscription"
    sales_enabled=public_checkout_ready()
    return {"supabase_url":SUPABASE_URL,"supabase_publishable_key":SUPABASE_KEY,"sales_enabled":sales_enabled,"billing_mode":billing_mode,"welcome_minutes":10 if welcome_offer_enabled() else 0,"oneoff_sales_enabled":public_sales_ready(),"oneoff_order_history":order_history_enabled(),"asaas_sandbox_enabled":os.getenv("RABBIT_ASAAS_SANDBOX")=="1","assistant_available":os.getenv("RABBIT_ASSISTANT_ENABLED")=="1" and bool(os.getenv("OPENAI_API_KEY"))}

@app.get("/api/plans")
def plans():
    try:
        rows = supabase_request("/rest/v1/plan_catalog",query={"select":"code,display_name,price_brl,included_minutes","active":"eq.true","order":"sort_order.asc"})
        if isinstance(rows,list) and rows:
            return {"plans":rows,"source":"supabase"}
    except HTTPException:
        pass
    return {"plans":LOCAL_PLANS,"source":"fallback"}

@app.get("/api/me")
def me(authorization: str | None = Header(default=None)):
    user, token = verified_user(authorization)
    subscription_rows = supabase_request("/rest/v1/subscriptions",token=token,query={
       "select":"plan_code,status,period_end,provider","user_id":"eq."+user["id"],"status":"eq.active",
       "period_end":"gt."+datetime.now(timezone.utc).isoformat()
    }) or []
    sub = active_subscription(subscription_rows)
    balance = supabase_request("/rest/v1/credit_wallets",token=token,query={
       "select":"available_minutes","user_id":"eq."+user["id"],"limit":"1"
    }) or []
    credits = float(balance[0]["available_minutes"]) if balance else 0
    from .projects import service, worker_available
    oneoff = None
    if not sub and os.getenv("RABBIT_INFINITEPAY_STUDIO_ENABLED")=="1":
        oneoff = service("/rest/v1/rpc/infinitepay_studio_balance",
                         payload={"p_user":user["id"]},method="POST")
    welcome = None
    if (os.getenv("RABBIT_WELCOME_MINUTES_ENABLED") in ("1","paused")
            and os.getenv("RABBIT_INFINITEPAY_STUDIO_ENABLED") == "1" and user.get("is_anonymous") is not True):
        try:
            remaining = service("/rest/v1/rpc/rabbit_claim_welcome_minutes",
                                payload={"p_user":user["id"],"p_issue":welcome_offer_enabled()},method="POST")
            if type(remaining) in (int,float) and 0 <= remaining <= 10:
                welcome = float(remaining)
        except HTTPException:
            # The promotion must not block login or any existing paid entitlement.
            pass
    studio = bool(sub or oneoff or welcome is not None)
    is_preview = bool(sub and sub.get("provider") == "owner_preview")
    from .asaas_live import pilot_offer
    offer = pilot_offer(user["id"]) if not sub and not is_owner(user) else None
    from .infinitepay_confirmation import offers_for_user
    oneoff_offers = []
    if not sub and not is_owner(user):
        try:
            oneoff_offers = offers_for_user(user["id"])
        except HTTPException:
            pass
    return {
      "asaas_pilot":offer if not oneoff_offers else None,
      "oneoff_offers":oneoff_offers,
      "id":user["id"],"email":user.get("email"),
      "admin_access":is_owner(user),"owner_preview":is_preview,
      "subscription_active":bool(sub),
      "studio_access":studio,
      "welcome_minutes_remaining":welcome,
      "oneoff_active":bool(oneoff),
      "plan":sub["plan_code"] if sub else oneoff["offer"] if oneoff else "welcome" if welcome is not None else None,
      "period_end":sub["period_end"] if sub else oneoff["expires_at"] if oneoff else None,
      "unlimited_minutes":bool(sub and sub["plan_code"]=="studio"),
      "available_minutes":None if sub and sub["plan_code"]=="studio" else credits if sub else (float(oneoff["minutes"]) if oneoff else 0)+(welcome or 0),
      "access_message":("Cortesia sem cobrança" if is_preview else "Assinatura confirmada") if sub else "Créditos avulsos ativos" if oneoff else "Crédito de boas-vindas" if welcome is not None else "Sem plano ativo ou pagamento pendente",
      "editing_engine_online":studio and worker_available()
    }

@app.get("/api/payment-claims")
def claims(authorization: str | None = Header(default=None)):
    user,token=verified_user(authorization)
    rows=supabase_request("/rest/v1/payment_claims",token=token,query={
      "select":"id,plan_code,reference,status,created_at","user_id":"eq."+user["id"],"order":"created_at.desc","limit":"10"
    })
    return {"claims":rows or []}

class PaymentClaim(BaseModel):
    plan_code: str
    reference: str = Field(min_length=6,max_length=160)

@app.post("/api/payment-claims",status_code=201)
def create_claim(claim:PaymentClaim,authorization: str | None = Header(default=None)):
    user,token=verified_user(authorization)
    if not any(plan["code"] == claim.plan_code for plan in LOCAL_PLANS):
        raise HTTPException(status_code=422,detail="Plano inválido")
    ref=claim.reference.strip()
    if len(ref)<6:
        raise HTTPException(status_code=422,detail="Referência curta demais")
    result=supabase_request("/rest/v1/payment_claims",token=token,method="POST",
        payload={"user_id":user["id"],"plan_code":claim.plan_code,"reference":ref,"status":"pending"})
    return {"status":"pending","message":"Recebido para conferência. Não libera acesso automaticamente."}

@app.get("/api/editor/access")
def editor_access(authorization: str | None = Header(default=None)):
    account=me(authorization)
    if not account.get("studio_access",account["subscription_active"]):
        raise HTTPException(status_code=403,detail="Acesso ao Estúdio não confirmado ou expirado")
    online = account["editing_engine_online"]
    return {"subscription_active":account["subscription_active"],"studio_access":True,"editing_engine_online":online,
            "message":"Editor disponível." if online else "O editor está indisponível no momento."}


app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")

@app.get("/auth/reset",response_class=HTMLResponse)
def reset_password_page():
    return (BASE_DIR/"static"/"auth-reset.html").read_text(encoding="utf-8")

@app.get("/auth/callback",response_class=HTMLResponse)
def oauth_callback_page():
    return (BASE_DIR/"static"/"auth-callback.html").read_text(encoding="utf-8")

@app.get("/ajuda",response_class=HTMLResponse)
def help_page():
    from .seller_identity import published_identity, published_company, seller_address
    page=(BASE_DIR/"static"/"ajuda.html").read_text(encoding="utf-8")
    pj=os.getenv("RABBIT_INFINITEPAY_ONEOFF_NEW_MERCHANT") == "PJ"
    company=published_company() if pj else None
    address=company["public_address"] if company else (None if pj else seller_address())
    section=""
    if address:
        identity=published_identity() if not pj else None
        details=""
        if company:
            cnpj=company["cnpj"]
            shown=cnpj[:2]+"."+cnpj[2:5]+"."+cnpj[5:8]+"/"+cnpj[8:12]+"-"+cnpj[12:]
            details='<p><strong>Razão social:</strong> '+escape(company["legal_name"])+'</p><p><strong>CNPJ:</strong> '+escape(shown)+'</p>'
        elif identity:
            cpf=identity["cpf"]
            shown=cpf[:3]+"."+cpf[3:6]+"."+cpf[6:9]+"-"+cpf[9:]
            details='<p><strong>Responsável:</strong> '+escape(identity["full_name"])+'</p><p><strong>CPF:</strong> '+escape(shown)+'</p>'
        section=(
            '<section class="help-card" id="vendedor" aria-labelledby="seller-address-title">'
            '<h2 id="seller-address-title">Dados do vendedor</h2>'
            +details+'<address><p><strong>Endereço:</strong> '+escape(address)+'</p></address></section>'
        )
    return HTMLResponse(page.replace("<!-- RABBIT_PUBLIC_ADDRESS -->",section,1),
                        headers={"Cache-Control":"no-store","X-Robots-Tag":"noindex"})


@app.get("/primeiro-corte",response_class=HTMLResponse)
def first_cut_page():
    return HTMLResponse((BASE_DIR/"app"/"assets"/"primeiro-corte.html").read_text(encoding="utf-8"),
                        headers={"Cache-Control":"no-store","X-Robots-Tag":"noindex"})


@app.get("/dashboard",response_class=HTMLResponse)
def dashboard_page():
    return (BASE_DIR/"static"/"dashboard.html").read_text(encoding="utf-8")

@app.get("/studio",response_class=HTMLResponse)
def studio_page():
    return (BASE_DIR/"static"/"studio.html").read_text(encoding="utf-8")

@app.get("/admin",response_class=HTMLResponse)
def admin_page():
    return (BASE_DIR/"static"/"admin.html").read_text(encoding="utf-8")

ADMIN_JOB_STATES = ("queued", "processing", "completed", "failed", "partial", "cancelled")


def admin_job_counts():
    """Count server-side without fetching any media, identities, or payment records."""
    key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    if not key:
        raise HTTPException(503, "Resumo administrativo indisponível")
    since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
    counts = {}
    try:
        for state in ADMIN_JOB_STATES:
            query = urlencode({"select": "id", "created_at": "gte." + since, "status": "eq." + state})
            req = Request(SUPABASE_URL + "/rest/v1/edit_jobs?" + query, method="HEAD", headers={
                "apikey": key, "Authorization": "Bearer " + key, "Prefer": "count=exact",
                "Range-Unit": "items", "Range": "0-0",
            })
            with urlopen(req, timeout=3) as res:
                total = res.headers.get("Content-Range", "").rsplit("/", 1)[-1]
                if not total.isascii() or not total.isdecimal() or len(total) > 13:
                    raise ValueError("Invalid count")
                counts[state] = int(total)
    except (OSError, ValueError) as exc:
        raise HTTPException(503, "Resumo administrativo indisponível") from exc
    return counts


@app.get("/api/admin/overview")
def admin_overview(authorization: str | None = Header(default=None)):
    user, _ = verified_user(authorization)
    require_owner(user)
    from .projects import worker_available
    return {"worker_online": worker_available(), "sales_enabled": config()["sales_enabled"],
            "jobs": admin_job_counts(), "jobs_window_hours": 24}


@app.post("/api/admin/asaas-sandbox-contract")
def admin_asaas_sandbox_contract(authorization: str | None = Header(default=None)):
    user,_=verified_user(authorization)
    require_owner(user)
    from .asaas_contract_probe import probe
    return probe()


@app.get("/api/admin/seller-identity")
def admin_seller_identity(authorization: str | None = Header(default=None)):
    from .seller_identity import published_identity, seller_address
    user,_=verified_user(authorization)
    require_owner(user)
    return {"published":published_identity(strict=True) is not None,"address_ready":seller_address() is not None}


async def bounded_seller_body(request):
    if request.headers.get("content-type","").split(";",1)[0].strip().lower() != "application/json":
        raise HTTPException(415,"Formato de envio inválido")
    body=bytearray()
    async for chunk in request.stream():
        if len(body)+len(chunk)>2048:
            raise HTTPException(413,"Dados maiores que o permitido")
        body.extend(chunk)
    try:
        data=json.loads(body)
    except (ValueError,UnicodeError):
        raise HTTPException(422,"Dados do vendedor inválidos") from None
    return data


@app.post("/api/admin/seller-identity")
async def admin_publish_seller(request: HTTPRequest, authorization: str | None = Header(default=None)):
    from .seller_identity import publish_identity
    user,_=await run_in_threadpool(verified_user,authorization)
    require_owner(user)
    return await run_in_threadpool(publish_identity,await bounded_seller_body(request))


@app.get("/api/admin/seller-company-draft")
def admin_company_draft_status(authorization: str | None = Header(default=None)):
    from .seller_identity import company_draft_status
    user,_=verified_user(authorization)
    require_owner(user)
    return company_draft_status()


@app.post("/api/admin/seller-company-draft")
async def admin_company_draft_save(request: HTTPRequest,authorization: str | None = Header(default=None)):
    from .seller_identity import save_company_draft
    user,_=await run_in_threadpool(verified_user,authorization)
    require_owner(user)
    return await run_in_threadpool(save_company_draft,await bounded_seller_body(request))


@app.delete("/api/admin/seller-company-draft")
def admin_company_draft_remove(authorization: str | None = Header(default=None)):
    from .seller_identity import remove_company_draft
    user,_=verified_user(authorization)
    require_owner(user)
    return remove_company_draft()


@app.get("/api/admin/seller-company-public")
def admin_company_public_status(authorization: str | None = Header(default=None)):
    from .seller_identity import configured_company
    user,_=verified_user(authorization)
    require_owner(user)
    company=configured_company(strict=True)
    return {"saved":company is not None, "active":os.getenv("RABBIT_INFINITEPAY_ONEOFF_NEW_MERCHANT") == "PJ",
            "merchant_matches":bool(company and company["merchant_handle"]==os.getenv("RABBIT_INFINITEPAY_PJ_HANDLE"))}


@app.post("/api/admin/seller-company-public")
async def admin_stage_company_public(request: HTTPRequest, authorization: str | None = Header(default=None)):
    from .seller_identity import stage_public_company
    user,_=await run_in_threadpool(verified_user,authorization)
    require_owner(user)
    return await run_in_threadpool(stage_public_company,await bounded_seller_body(request))


@app.delete("/api/admin/seller-identity")
def admin_withdraw_seller(authorization: str | None = Header(default=None)):
    from .seller_identity import withdraw_identity
    user,_=verified_user(authorization)
    require_owner(user)
    return withdraw_identity()


class AdminRecurringApproval(BaseModel):
    claim_id: str = Field(min_length=36,max_length=36)
    provider_payment_id: str = Field(min_length=8,max_length=160)
    amount_cents: int = Field(ge=10000,le=25000)
    confirmed_email: str = Field(min_length=3,max_length=320)

@app.post("/api/admin/approve-recurring-payment")
def admin_approve_recurring_payment(data:AdminRecurringApproval,authorization:str|None=Header(default=None)):
    """Server-only billing grant. Admin must check the real payment independently."""
    import uuid
    user,_=verified_user(authorization)
    require_owner(user)
    if os.getenv("RABBIT_MANUAL_BILLING_ENABLED")!="1":
        raise HTTPException(503,"Conferência com ativação financeira ainda não habilitada")
    if os.getenv("RABBIT_BILLING_ADMIN_USER_ID") != user["id"]:
        raise HTTPException(403,"Acesso a operações financeiras não habilitado")
    try:
        claim_id=str(uuid.UUID(data.claim_id))
    except ValueError as exc:
        raise HTTPException(422,"Identificador inválido") from exc
    from .commerce import jsonrequest,servicekey
    return jsonrequest(SUPABASE_URL+"/rest/v1/rpc/approve_verified_recurring_claim",{
        "p_claim_id":claim_id,
        "p_admin_user_id":user["id"],
        "p_payment_id":data.provider_payment_id.strip(),
        "p_amount_cents":data.amount_cents,
        "p_confirmed_email":data.confirmed_email.strip(),
    },{**servicekey(),"Content-Type":"application/json"},method="POST")

# Routers load after verified_user() and me() are declared.
from .asaas_sandbox import router as asaas_sandbox_router
from .asaas_live import router as asaas_live_router
from .projects import router as projects_router
from .assistant import router as assistant_router
app.include_router(projects_router)
from .private_media_multipart import router as private_media_multipart_router
app.include_router(private_media_multipart_router)
from app.social import router as social_router
app.include_router(social_router)
app.include_router(assistant_router)

app.include_router(asaas_sandbox_router)
app.include_router(asaas_live_router)

from .infinitepay_confirmation import router as infinitepay_confirmation_router
app.include_router(infinitepay_confirmation_router)

from .partners import router as partners_router
app.include_router(partners_router)
