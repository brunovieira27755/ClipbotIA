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
    if os.getenv("RABBIT_INFINITEPAY_ONEOFF_NEW_MERCHANT") == "PJ":
        return published_company() is not None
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


def valid_numeric_cnpj(value):
    if not isinstance(value,str) or not re.fullmatch(r"(?:[0-9]{14}|[0-9]{2}\.[0-9]{3}\.[0-9]{3}/[0-9]{4}-[0-9]{2})",value.strip()):
        return None
    digits=re.sub(r"[^0-9]","",value)
    if len(set(digits))==1:
        return None
    for length in (12,13):
        weights=range(5+(length-12),1,-1)
        weights=tuple(weights)+tuple(range(9,1,-1))
        remainder=sum(int(d)*w for d,w in zip(digits[:length],weights))%11
        if int(digits[length])!=(0 if remainder<2 else 11-remainder):
            return None
    return digits


COMPANY_DRAFT_TABLE="rabbit_seller_company_draft"


def company_draft_status():
    try:
        rows=db(COMPANY_DRAFT_TABLE,{"select":"id","id":"eq.1","limit":"1"})
    except HTTPException:
        raise HTTPException(503,"Rascunho da empresa indisponível") from None
    if not isinstance(rows,list) or rows not in ([],[{"id":1}]):
        raise HTTPException(503,"Rascunho da empresa indisponível")
    return {"saved":bool(rows)}


def save_company_draft(body):
    if not isinstance(body,dict) or set(body)!={"legal_name","cnpj"}:
        raise HTTPException(422,"Informe a razão social e o CNPJ")
    name=body.get("legal_name")
    name=" ".join(name.split()) if isinstance(name,str) else ""
    cnpj=valid_numeric_cnpj(body.get("cnpj"))
    if not cnpj or not 2<=len(name)<=180 or not name.isprintable():
        raise HTTPException(422,"Confira a razão social e o CNPJ")
    try:
        jsonrequest(SUPA+"/rest/v1/"+COMPANY_DRAFT_TABLE+"?on_conflict=id",
            {"id":1,"legal_name":name,"cnpj":cnpj,"updated_at":datetime.now(timezone.utc).isoformat()},
            {**servicekey(),"Prefer":"resolution=merge-duplicates,return=minimal"},method="POST")
    except HTTPException:
        raise HTTPException(503,"Não foi possível verificar o rascunho") from None
    return {"saved":True}


def remove_company_draft():
    try:
        jsonrequest(SUPA+"/rest/v1/"+COMPANY_DRAFT_TABLE+"?id=eq.1",None,
            {**servicekey(),"Prefer":"return=minimal"},method="DELETE")
    except HTTPException:
        raise HTTPException(503,"Não foi possível verificar a remoção do rascunho") from None
    return {"saved":False}

COMPANY_PUBLIC_TABLE="rabbit_seller_company_public"


def valid_company_data(body):
    name=body.get("legal_name")
    name=" ".join(name.split()) if isinstance(name,str) else ""
    cnpj=valid_numeric_cnpj(body.get("cnpj"))
    address=body.get("public_address")
    address=" ".join(address.split()) if isinstance(address,str) else ""
    handle=body.get("merchant_handle")
    handle=handle.strip().removeprefix("$") if isinstance(handle,str) else ""
    if not cnpj or not 2<=len(name)<=180 or not name.isprintable():
        return None
    if not 8<=len(address)<=220 or not address.isprintable() or not re.fullmatch(r"[a-z0-9][a-z0-9-]{2,63}",handle):
        return None
    return {"legal_name":name,"cnpj":cnpj,"public_address":address,"merchant_handle":handle}


def configured_company(*, strict=False):
    try:
        rows=db(COMPANY_PUBLIC_TABLE,{"select":"legal_name,cnpj,public_address,merchant_handle","id":"eq.1","limit":"1"})
    except HTTPException:
        if strict:
            raise HTTPException(503,"Cadastro da empresa indisponível") from None
        return None
    return valid_company_data(rows[0]) if isinstance(rows,list) and len(rows)==1 and isinstance(rows[0],dict) else None


def published_company():
    company=configured_company()
    return company if company and company["merchant_handle"]==os.getenv("RABBIT_INFINITEPAY_PJ_HANDLE") else None


def stage_public_company(body):
    if not isinstance(body,dict) or set(body)!={"legal_name","cnpj","public_address","merchant_handle","consent_to_publication"} or body.get("consent_to_publication") is not True:
        raise HTTPException(422,"Confira os dados da empresa e autorize a publicação")
    company=valid_company_data(body)
    if not company:
        raise HTTPException(422,"Confira a razão social, CNPJ, endereço e InfiniteTag da empresa")
    if os.getenv("RABBIT_INFINITEPAY_ONEOFF_NEW_MERCHANT") == "PJ":
        raise HTTPException(409,"Pause o perfil CNPJ antes de alterar a identificação")
    try:
        jsonrequest(SUPA+"/rest/v1/"+COMPANY_PUBLIC_TABLE+"?on_conflict=id",
            {"id":1,**company,"authorized_at":datetime.now(timezone.utc).isoformat()},
            {**servicekey(),"Prefer":"resolution=merge-duplicates,return=minimal"},method="POST")
    except HTTPException:
        raise HTTPException(503,"Não foi possível confirmar o cadastro da empresa") from None
    return {"saved":True}
