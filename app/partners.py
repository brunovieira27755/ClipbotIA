"""Private creator reports and owner-managed attribution codes."""
import re

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from .admin_security import require_owner
from .projects import service

router = APIRouter()
CODE = re.compile(r"[A-Z0-9][A-Z0-9_-]{2,23}", re.ASCII)


def normalize_coupon(value):
    if not isinstance(value, str) or len(value) > 32 or not value.isascii():
        raise HTTPException(422, "Informe um cupom válido.")
    value = value.strip().upper()
    if not CODE.fullmatch(value):
        raise HTTPException(422, "Informe um cupom válido.")
    return value


def rpc(name, payload):
    return service("/rest/v1/rpc/rabbit_partner_" + name, payload=payload, method="POST")


def signed_in(authorization):
    from .main import verified_user
    user, _ = verified_user(authorization)
    if user.get("role") != "authenticated" or user.get("is_anonymous") is not False or not user.get("email_confirmed_at"):
        raise HTTPException(403, "Use uma conta Rabbit com e-mail confirmado.")
    return user


@router.get("/parceiros", response_class=HTMLResponse)
def partner_page():
    from .main import BASE_DIR
    return HTMLResponse((BASE_DIR / "static" / "partners.html").read_text(encoding="utf-8"),
                        headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow"})


@router.get("/api/partners/dashboard")
def dashboard(authorization: str | None = Header(default=None)):
    user = signed_in(authorization)
    result = rpc("report", {"p_partner":user["id"], "p_admin":False})
    if not result:
        raise HTTPException(403, "Nenhum cupom está vinculado a esta conta.")
    return result


@router.get("/api/admin/partners")
def admin_dashboard(authorization: str | None = Header(default=None)):
    user = signed_in(authorization)
    require_owner(user)
    return rpc("report", {"p_partner":user["id"], "p_admin":True})


class CouponAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(max_length=32)
    email: str | None = Field(default=None,max_length=254)
    active: StrictBool | None = None


@router.post("/api/admin/partners")
def admin_coupon(data: CouponAction, authorization: str | None = Header(default=None)):
    user = signed_in(authorization)
    require_owner(user)
    code = normalize_coupon(data.code)
    email = data.email.strip().lower() if data.email is not None else None
    if (email is None) == (data.active is None) or (email is not None and
        not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+",email)):
        raise HTTPException(422, "Informe o e-mail confirmado do parceiro ou altere o status do cupom.")
    result = rpc("manage", {"p_code":code,"p_email":email,"p_active":data.active})
    status = (result or {}).get("result")
    if status == "saved":
        return {"code":code}
    if status == "exists":
        raise HTTPException(409, "Esse cupom já existe. Use um código diferente.")
    if status == "account_missing":
        raise HTTPException(422, "Conta não encontrada. O parceiro precisa confirmar o e-mail no Rabbit primeiro.")
    if status == "missing":
        raise HTTPException(404, "Cupom não encontrado.")
    raise HTTPException(503, "Não foi possível salvar o cupom.")
