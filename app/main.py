"""Rabbit Design Cloud — API pública mínima para primeiro deploy.
Não aceita uploads, pagamentos ou jobs sem autenticação.
"""
import json
import os
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from fastapi import FastAPI
from fastapi.responses import HTMLResponse

BASE_DIR = Path(__file__).resolve().parent.parent
app = FastAPI(title="Rabbit Design Cloud", version="0.1.0", docs_url=None, redoc_url=None)

LOCAL_PLANS = [
    {"code": "essencial", "display_name": "Essencial", "price_brl": 100, "included_minutes": 120},
    {"code": "creator", "display_name": "Creator", "price_brl": 150, "included_minutes": 230},
    {"code": "studio", "display_name": "Studio", "price_brl": 250, "included_minutes": 480},
]

@app.get("/", response_class=HTMLResponse)
def home():
    return (BASE_DIR / "static" / "index.html").read_text(encoding="utf-8")

@app.get("/api/health")
def health():
    return {"status": "ok", "service": "rabbit-design-cloud", "mode": "preview"}

@app.get("/api/plans")
def plans():
    base = os.getenv("SUPABASE_URL", "").rstrip("/")
    key = os.getenv("SUPABASE_PUBLISHABLE_KEY", "")
    if base.startswith("https://") and key:
        query = urlencode({"select": "code,display_name,price_brl,included_minutes", "active": "eq.true", "order": "sort_order.asc"})
        request = Request(base + "/rest/v1/plan_catalog?" + query, headers={"apikey": key, "Accept": "application/json"})
        try:
            with urlopen(request, timeout=4) as result:
                data = json.load(result)
            if isinstance(data, list) and data:
                return {"plans": data, "source": "supabase"}
        except (OSError, ValueError, TypeError):
            pass
    return {"plans": LOCAL_PLANS, "source": "fallback"}
