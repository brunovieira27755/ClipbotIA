"""Owner-controlled publication of exactly the seller data entered on the site."""
import os
import re
from datetime import datetime, timezone

from fastapi import HTTPException

from .commerce import SUPA, db, jsonrequest, servicekey

TABLE="rabbit_seller_identity"


def seller_address():
    address=os.getenv("RABBIT_PUBLIC_SELLER_ADDRESS","").strip()
    return address if 8<=len(address)<=220 and address.isprintable() else None


def valid_name(value):
    if not isinstance(value,str):
        return None
    value=" ".join(value.split())
    if 5<=len(value)<=120 and len(value.split())>=2 and all(c.isalpha() or c in " -’'." for c in value):
        return value
    return None


def valid_cpf(value):
    if not isinstance(value,str):
        return None
    if not re.fullmatch(r"(?:[0-9]{11}|[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2})",value.strip()):
        return None
    digits=re.sub(r"[^0-9]","",value)
    if len(set(digits))==1:
        return None
    for length in (9,10):
        total=sum(int(d)*(length+1-i) for i,d in enumerate(digits[:length]))
        check=(total*10)%11
        if int(digits[length]) != (0 if check==10 else check):
            return None
    return digits


def published_identity(*,strict=False):
    try:
        rows=db(TABLE,{"select":"full_name,cpf","id":"eq.1","limit":"1"})
    except HTTPException:
        if strict:
            raise HTTPException(503,"Não foi possível consultar os dados públicos do vendedor") from None
        return None
    if not isinstance(rows,list) or len(rows)!=1 or not isinstance(rows[0],dict):
        return None
    name=valid_name(rows[0].get("full_name"))
    cpf=valid_cpf(rows[0].get("cpf"))
    if not name or not cpf:
        return None
    return {"full_name":name,"cpf":cpf}


def public_disclosure_ready():
    return seller_address() is not None and published_identity() is not None


def publish_identity(body):
    if not isinstance(body,dict) or set(body)!={"full_name","cpf","consent_to_publication"} or body.get("consent_to_publication") is not True:
        raise HTTPException(422,"Confirme a publicação antes de continuar")
    full_name=valid_name(body.get("full_name"))
    cpf=valid_cpf(body.get("cpf"))
    if not full_name or not cpf:
        raise HTTPException(422,"Confira o nome completo e o CPF")
    if not seller_address():
        raise HTTPException(409,"O endereço público ainda não foi configurado")
    try:
        jsonrequest(SUPA+"/rest/v1/"+TABLE+"?on_conflict=id",
            {"id":1,"full_name":full_name,"cpf":cpf,"published_at":datetime.now(timezone.utc).isoformat()},
            {**servicekey(),"Prefer":"resolution=merge-duplicates,return=minimal"},method="POST")
    except HTTPException:
        raise HTTPException(503,"Não foi possível confirmar a publicação") from None
    return {"published":True}


def withdraw_identity():
    try:
        jsonrequest(SUPA+"/rest/v1/"+TABLE+"?id=eq.1",None,{**servicekey(),"Prefer":"return=minimal"},method="DELETE")
    except HTTPException:
        raise HTTPException(503,"Não foi possível confirmar a retirada") from None
    return {"published":False}
