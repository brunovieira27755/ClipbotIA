"""Read-only discovery for public Rabbit Design information; no account or billing access."""
import json
from pathlib import Path
from xml.etree.ElementTree import Element, SubElement, tostring

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

from .landing_analytics import PROJECT_ID, landing_analytics_allowed
from .infinitepay_oneoff import LEGACY_OFFERS, PJ_TERMS, STARTER_CODE, offer_values

PUBLIC = "https://app.rabbitdesign.com.br"
ORIGINS = {PUBLIC, "https://rabbitdesign.com.br"}
STATIC = Path(__file__).resolve().parent.parent / "static"
PAGES = ("/", "/sobre", "/contato", "/termos")
SUPPORT = "conta@rabbitdesign.com.br"
DIRECTORY = "https://find-my-saas.com.br/saas/597-rabbit-design"
INDEX_LINKS = (
    '</home.md>; rel="alternate"; type="text/markdown", '
    '</llms.txt>; rel="describedby"; type="text/plain", '
    '</sitemap.xml>; rel="sitemap"; type="application/xml", '
    '</.well-known/mcp/server-card.json>; rel="service-desc"; type="application/json"'
)
CACHE = {"Cache-Control": "public, max-age=300"}

def package_reference(code: str) -> dict:
    # Share the quote calculation with checkout, without running readiness checks,
    # reading credentials or opening an order on a public crawler request.
    cents, minutes, name = offer_values(code, PJ_TERMS)
    return {
        "name": name + " avulso",
        "price_brl": cents / 100,
        "source_minutes": minutes,
    }


PRODUCT = {
    "name": "Rabbit Design",
    "description": "Editor no navegador para transformar podcasts, entrevistas e lives em cortes verticais com legendas em português.",
    "workflow": "Envie um MP4, revise até 10 sugestões por gravação, ajuste os trechos e baixe os cortes para publicar manualmente.",
    "upload": {"format": "MP4", "max_mb_per_file": 200},
    "packages": [package_reference(code) for code in (STARTER_CODE, *LEGACY_OFFERS)],
    "billing": "Compra única, sem mensalidade. Os minutos de vídeo de origem comprados não vencem.",
    "pricing_note": "Valores de referência. Confira os pacotes efetivamente disponíveis e os preços atuais no site antes de anunciar ou comprar.",
    "links": {
        "home": PUBLIC + "/", "offers": PUBLIC + "/#planos",
        "about": PUBLIC + "/sobre", "contact": PUBLIC + "/contato",
        "first_cut_guide": PUBLIC + "/primeiro-corte",
        "terms": PUBLIC + "/termos",
    },
    "support_email": SUPPORT,
}

TOOL = {
    "name": "rabbit_public_info",
    "description": "Consulta o fluxo de edição, limites de upload, preços públicos e contato do Rabbit Design. Não acessa contas nem inicia compras.",
    "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
}
IDENTITY = {"name": "rabbit-design-public", "title": "Rabbit Design – informação pública", "version": "1.0.0"}
VERSION = "2025-11-25"
VERSIONS = {VERSION, "2025-06-18", "2025-03-26"}
router = APIRouter(include_in_schema=False)


def wants_markdown(accept: str) -> bool:
    # Require an explicit Markdown request. A wildcard alone preserves the HTML default.
    supports = {"text/html": (0.0, 0), "text/markdown": (0.0, 0)}
    for order, entry in enumerate(accept.split(",")):
        mime, *params = entry.strip().lower().split(";")
        mime = mime.strip()
        if mime not in supports:
            continue
        try:
            q = next((float(p.split("=", 1)[1]) for p in params if p.strip().startswith("q=")), 1.0)
        except ValueError:
            continue
        if 0 <= q <= 1:
            supports[mime] = max(supports[mime], (q, -order))
    return supports["text/markdown"][0] > 0 and supports["text/markdown"] > supports["text/html"]


def public_product() -> dict:
    # Read the same lightweight feature-gate as the homepage (no database request).
    from .main import welcome_offer_enabled
    enabled = welcome_offer_enabled()
    return {
        **PRODUCT,
        "welcome_offer": {
            "enabled": enabled,
            "source_minutes": 10 if enabled else 0,
            "first_login_only": True,
            "card_required": False,
        },
    }


def markdown_home() -> str:
    product = public_product()
    items = product["packages"]
    welcome = (
        "Teste de 10 minutos de vídeo no primeiro login, sem cartão e uma vez por conta.\n\n"
        if product["welcome_offer"]["enabled"] else ""
    )
    return (
        f"# Rabbit Design\n\n{PRODUCT['description']}\n\n{PRODUCT['workflow']}\n\n"
        + welcome + "## Pacotes avulsos\n\n"
        + "".join(f"- {p['name']}: R$ {p['price_brl']:g} por {p['source_minutes']} minutos de vídeo de origem.\n" for p in items)
        + f"\n{PRODUCT['billing']} {PRODUCT['pricing_note']}\n\nLimite: MP4 de até {PRODUCT['upload']['max_mb_per_file']} MB por arquivo.\n\n"
        f"## Links oficiais\n\n- [Site]({PUBLIC}/)\n- [Preços]({PUBLIC}/#planos)\n"
        f"- [Guia do primeiro corte]({PUBLIC}/primeiro-corte)\n"
        f"- [Sobre]({PUBLIC}/sobre)\n- [Contato]({PUBLIC}/contato)\n- [Condições dos pacotes]({PUBLIC}/termos)\n"
        f"- [Atendimento e reembolso]({PUBLIC}/ajuda)\n- [Diretório Find my SaaS]({DIRECTORY})\n"
    )


def render_home(request: Request) -> Response:
    headers = {**CACHE, "Vary": "Accept", "Link": INDEX_LINKS}
    if wants_markdown(request.headers.get("accept", "")):
        return Response(markdown_home(), media_type="text/markdown", headers=headers)
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    if landing_analytics_allowed(request):
        html = html.replace("<!-- RABBIT_LANDING_ANALYTICS -->",
                            f'<script defer src="/static/landing-analytics.js?v=1" data-project="{PROJECT_ID}"></script>')
        headers["Cache-Control"] = "no-store"
    return HTMLResponse(html, headers=headers)


@router.api_route("/home.md", methods=["GET", "HEAD"])
def home_markdown():
    return Response(markdown_home(), media_type="text/markdown", headers=CACHE)


@router.api_route("/robots.txt", methods=["GET", "HEAD"])
def robots():
    return Response(
        "User-agent: *\nContent-Signal: search=yes, ai-input=yes, ai-train=no\n"
        "Allow: /\nDisallow: /api/\nDisallow: /auth/\nDisallow: /admin\n"
        "Disallow: /dashboard\nDisallow: /studio\nDisallow: /parceiros\nDisallow: /static/admin\n"
        "Disallow: /static/dashboard\nDisallow: /static/studio\nDisallow: /static/partners\n"
        f"\nSitemap: {PUBLIC}/sitemap.xml\n",
        media_type="text/plain", headers=CACHE,
    )


@router.api_route("/sitemap.xml", methods=["GET", "HEAD"])
def sitemap():
    root = Element("urlset", xmlns="http://www.sitemaps.org/schemas/sitemap/0.9")
    for path in PAGES:
        SubElement(SubElement(root, "url"), "loc").text = PUBLIC + path
    return Response(tostring(root, encoding="utf-8", xml_declaration=True),
                    media_type="application/xml", headers=CACHE)


@router.api_route("/llms.txt", methods=["GET", "HEAD"])
def llms():
    return Response(
        f"# Rabbit Design\n\n> {PRODUCT['description']}\n\n"
        "O site público apresenta o produto, os pacotes e o suporte. "
        "Contas, vídeos, painel e checkout não integram a interface pública de agentes.\n\n"
        f"## Produto\n\n- [Resumo em Markdown]({PUBLIC}/home.md): fluxo, limites e preços públicos.\n"
        f"- [Sobre]({PUBLIC}/sobre): o que o editor faz e para quem é.\n"
        f"- [Preços]({PUBLIC}/#planos): ofertas publicadas no site.\n\n"
        f"## Suporte e descoberta\n\n- [Contato]({PUBLIC}/contato): canal de atendimento.\n"
        f"- [Condições dos pacotes]({PUBLIC}/termos): compra, créditos e suporte.\n"
        f"- [MCP Server Card]({PUBLIC}/.well-known/mcp/server-card.json): consulta de dados públicos.\n",
        media_type="text/plain", headers=CACHE,
    )


@router.api_route("/agent-info.json", methods=["GET", "HEAD"])
def info():
    return JSONResponse(public_product(), headers=CACHE)


def information_page(filename: str):
    # Bind the filename in a closure, not as a FastAPI query parameter.
    def page():
        return HTMLResponse((STATIC / filename).read_text(encoding="utf-8"), headers=CACHE)
    return page


for path in PAGES[1:]:
    router.add_api_route(path, information_page(path[1:] + ".html"),
                         methods=["GET", "HEAD"], name=path[1:])


@router.api_route("/.well-known/mcp/server-card.json", methods=["GET", "HEAD", "OPTIONS"])
def card(request: Request):
    headers = {**CACHE, "Access-Control-Allow-Origin": "*",
               "Access-Control-Allow-Methods": "GET, HEAD, OPTIONS",
               "Access-Control-Allow-Headers": "Content-Type"}
    if request.method == "OPTIONS":
        return Response(status_code=204, headers=headers)
    return JSONResponse({
        "version": "1.0", "protocolVersion": VERSION, "serverInfo": IDENTITY,
        "name": IDENTITY["name"], "description": TOOL["description"],
        "documentationUrl": PUBLIC + "/llms.txt",
        "transport": {"type": "streamable-http", "endpoint": PUBLIC + "/mcp"},
        "capabilities": {"tools": {"listChanged": False}},
        "tools": [TOOL],
    }, headers=headers)


def rpc_error(code, message, *, rpc_id=None, status=200):
    return JSONResponse({"jsonrpc": "2.0", "id": rpc_id,
                         "error": {"code": code, "message": message}},
                        status_code=status, headers={"Cache-Control": "no-store"})


@router.api_route("/mcp", methods=["GET", "POST", "DELETE"])
async def mcp(request: Request):
    # No sessions, remote requests, credentials, account calls, or write capabilities.
    origin = request.headers.get("origin")
    if origin is not None and origin not in ORIGINS:
        return Response(status_code=403)
    if request.method != "POST":
        return Response(status_code=405, headers={"Allow": "POST"})
    protocol = request.headers.get("mcp-protocol-version")
    if protocol is not None and protocol not in VERSIONS:
        return rpc_error(-32600, "Unsupported MCP protocol version", status=400)
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
        return rpc_error(-32600, "Expected application/json", status=415)
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 8192:
            return rpc_error(-32600, "Request too large", status=413)
        body.extend(chunk)
    try:
        msg = json.loads(body.decode("utf-8"))
    except (ValueError, RecursionError):
        return rpc_error(-32700, "Parse error", status=400)
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
        return rpc_error(-32600, "Invalid request", status=400)
    method = msg["method"]
    if "id" not in msg:
        return Response(status_code=202)
    rpc_id = msg["id"]
    if type(rpc_id) not in (str, int):
        return rpc_error(-32600, "Invalid request ID", status=400)
    params = msg.get("params", {})
    if not isinstance(params, dict):
        return rpc_error(-32602, "Invalid params", rpc_id=rpc_id)
    if method == "initialize":
        requested = params.get("protocolVersion")
        result = {"protocolVersion": requested if isinstance(requested, str) and requested in VERSIONS else VERSION,
                  "serverInfo": IDENTITY, "capabilities": {"tools": {"listChanged": False}}}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": [TOOL]}
    elif method == "tools/call":
        if params.get("name") != TOOL["name"] or params.get("arguments", {}) != {}:
            return rpc_error(-32602, "Unknown tool or invalid arguments", rpc_id=rpc_id)
        result = {"content": [{"type": "text", "text": json.dumps(public_product(), ensure_ascii=False)}]}
    else:
        return rpc_error(-32601, "Method not found", rpc_id=rpc_id)
    return JSONResponse({"jsonrpc": "2.0", "id": rpc_id, "result": result},
                        headers={"Cache-Control": "no-store"})
