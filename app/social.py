import json,os,uuid
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request,build_opener
from datetime import datetime,timezone,timedelta
from typing import Literal
from .admin_security import is_owner
from urllib.error import HTTPError,URLError
from fastapi import APIRouter,Header,HTTPException
from pydantic import BaseModel,Field,SecretStr
from .projects import customer,service,admin_headers,SUPA
import social_provider

router=APIRouter(prefix="/api/social",tags=["Publicação"])

class Key(BaseModel):
    key:SecretStr=Field(min_length=8,max_length=2048)

class Connection(Key):
    profile:str=Field(min_length=1,max_length=120)
    networks:list[Literal["youtube","instagram","tiktok"]]=Field(min_length=1,max_length=3)

def available(data):
    key=data.key.get_secret_value().strip()
    if any(ord(c)<33 or ord(c)>126 for c in key):raise HTTPException(422,"Chave inválida")
    try:return social_provider.profiles(key)
    except (HTTPError,URLError,TimeoutError,ValueError,TypeError,AttributeError):
        raise HTTPException(422,"Não foi possível consultar os perfis. Confira a chave e a conexão com o Upload-Post.") from None

@router.post("/profiles")
def profiles(data:Key,authorization:str|None=Header(default=None)):
    customer(authorization)
    return {"profiles":available(data)}

@router.put("/connection")
def connect(data:Connection,authorization:str|None=Header(default=None)):
    user,_=customer(authorization)
    profiles=available(data)
    match=next((p for p in profiles if p["profile"]==data.profile),{})
    accounts=match.get("accounts",{})
    if not set(data.networks)<=accounts.keys():raise HTTPException(422,"Selecione redes conectadas a este perfil.")
    networks=list(dict.fromkeys(data.networks))
    service("/rest/v1/rpc/studio_connect_social",payload={"p_user":user["id"],"p_profile":data.profile,
            "p_networks":networks,"p_accounts":{n:{"id":accounts[n],"label":match.get("labels",{}).get(n) or accounts[n]} for n in networks},
            "p_key":data.key.get_secret_value().strip()},method="POST")
    return {"saved":True}

@router.get("/connection")
def connection(authorization:str|None=Header(default=None)):
    user,_=customer(authorization)
    rows=service("/rest/v1/studio_social_connections",{"select":"id,profile,networks,accounts","user_id":"eq."+user["id"]})
    return {"connection":rows[0] if rows else None,"private_pilot":is_owner(user) and os.getenv("RABBIT_PRIVATE_SOCIAL_PILOT")=="1"}

@router.delete("/connection")
def disconnect(authorization:str|None=Header(default=None)):
    # People may revoke their connection even after their subscription expires.
    from app.main import verified_user
    user,_=verified_user(authorization)
    service("/rest/v1/studio_social_connections",{"user_id":"eq."+user["id"],"select":"id"},method="DELETE")
    return {"disconnected":True}

class Schedule(BaseModel):
    output_id:uuid.UUID
    connection_id:uuid.UUID
    at:datetime|None=None

@router.post("/posts")
def schedule(data:Schedule,authorization:str|None=Header(default=None)):
    user,_=customer(authorization)
    if data.at and (data.at.tzinfo is None or not datetime.now(timezone.utc)-timedelta(minutes=1)<=data.at<=datetime.now(timezone.utc)+timedelta(days=365)):
        raise HTTPException(422,"Escolha uma data futura dentro de um ano.")
    count=service("/rest/v1/rpc/studio_schedule_post",payload={"p_user":user["id"],"p_output":str(data.output_id),
                  "p_connection":str(data.connection_id),"p_at":data.at.isoformat() if data.at else None},method="POST")
    if not count:raise HTTPException(409,"Envio já solicitado ou conexão indisponível.")
    return {"scheduled":count}

def checked_pilot_owner(authorization):
    user,_=customer(authorization)
    if not is_owner(user) or os.getenv("RABBIT_PRIVATE_SOCIAL_PILOT")!="1":
        raise HTTPException(404,"Teste privado indisponível")
    return user


@router.post("/private-pilot/fixture")
def create_private_fixture(authorization:str|None=Header(default=None)):
    user=checked_pilot_owner(authorization)
    project=str(uuid.uuid5(uuid.UUID(user["id"]),"rabbit-social-test-project-v1"))
    job=str(uuid.uuid5(uuid.UUID(user["id"]),"rabbit-social-test-job-v1"))
    output=str(uuid.uuid5(uuid.UUID(user["id"]),"rabbit-social-test-output-v1"))
    path=f"{user['id']}/{project}/{job}/rabbit-test-v1.mp4"
    body=(Path(__file__).parent/"assets"/"rabbit-social-pilot.mp4").read_bytes()
    req=Request(SUPA+"/storage/v1/object/videos-editados/"+quote(path,safe="/"),
        headers={**admin_headers(),"Content-Type":"video/mp4","x-upsert":"false"},data=body,method="POST")
    try:
        with build_opener(social_provider.NoRedirect).open(req,timeout=12) as response: response.read(2048)
    except HTTPError as err:
        # Only accept an already-present path after the RPC checks bucket and size.
        try: error=json.loads(err.read(2048))
        except (ValueError,OSError): error={}
        duplicate=isinstance(error,dict) and (error.get("error")=="Duplicate" or error.get("code")=="ResourceAlreadyExists")
        if err.code not in (400,409) or not duplicate:
            raise HTTPException(502,"Não foi possível preparar o corte de teste") from None
    except (URLError,TimeoutError):
        raise HTTPException(502,"Não foi possível preparar o corte de teste") from None
    result=service("/rest/v1/rpc/studio_register_private_social_fixture",payload={"p_user":user["id"],
       "p_project":project,"p_job":job,"p_output":output,"p_size":len(body)},method="POST")
    if result!=output:raise HTTPException(409,"Não foi possível conferir o corte de teste")
    return {"output_id":output}


class PrivatePilot(BaseModel):
    output_id:uuid.UUID
    connection_id:uuid.UUID
    mode:Literal["tiktok_inbox","youtube_private"]
    account:str=Field(min_length=1,max_length=140)
    consent:Literal[True]


@router.post("/private-pilot")
def private_pilot(data:PrivatePilot,authorization:str|None=Header(default=None)):
    user=checked_pilot_owner(authorization)
    rows=service("/rest/v1/rpc/studio_schedule_private_test",payload={
        "p_user":user["id"],"p_output":str(data.output_id),"p_connection":str(data.connection_id),
        "p_mode":data.mode,"p_account":data.account,
    },method="POST")
    if not rows:raise HTTPException(409,"Confirme a conta, use um corte de até 60 segundos e não repita um envio já solicitado.")
    return {"scheduled":1,"mode":data.mode}


@router.get("/posts")
def posts(authorization:str|None=Header(default=None)):
    user,_=customer(authorization)
    return {"posts":service("/rest/v1/studio_social_posts",{"select":"id,output_id,network,status,next_check,created_at",
            "user_id":"eq."+user["id"],"order":"created_at.desc","limit":"60"})}

@router.delete("/posts/{post_id}")
def cancel(post_id:uuid.UUID,authorization:str|None=Header(default=None)):
    user,_=customer(authorization)
    rows=service("/rest/v1/studio_social_posts",{"id":"eq."+str(post_id),"user_id":"eq."+user["id"],"status":"eq.queued","select":"id"},
                 {"status":"cancelled"},"PATCH")
    if not rows:raise HTTPException(409,"Este envio já saiu da fila.")
    return {"cancelled":True}
