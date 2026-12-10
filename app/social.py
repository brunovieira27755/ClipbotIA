import json,os,re,uuid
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

QA_PROFILE_PREFIX = "rabbit-qa-private-"


def qa_access(user):
    if os.getenv("RABBIT_PRIVATE_SOCIAL_PILOT") != "1":
        return None
    uid = os.getenv("RABBIT_YOUTUBE_QA_USER_ID", "")
    channel = os.getenv("RABBIT_YOUTUBE_QA_CHANNEL", "")
    profile = os.getenv("RABBIT_YOUTUBE_QA_PROFILE", "")
    upstream = os.getenv("RABBIT_YOUTUBE_QA_PROVIDER_PROFILE", "")
    try:
        valid_uid = str(uuid.UUID(uid)) == uid and uuid.UUID(uid).int != 0
        verified = datetime.fromisoformat(user["email_confirmed_at"].replace("Z", "+00:00"))
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    if not (valid_uid and user.get("id") == uid and user.get("role") == "authenticated"
            and user.get("is_anonymous") is False and verified.tzinfo is not None
            and verified <= datetime.now(timezone.utc)
            and re.fullmatch(r"UC[A-Za-z0-9_-]{22}", channel)
            and re.fullmatch(r"rabbit-qa-private-[A-Za-z0-9_-]{1,80}", profile)
            and re.fullmatch(r"[A-Za-z0-9_@-]{1,120}", upstream)):
        return None
    return profile, channel, upstream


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
    if qa_access(user) or data.profile.startswith(QA_PROFILE_PREFIX):
        raise HTTPException(403,"Use a conexão gerenciada do piloto.")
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
    qa = qa_access(user)
    saved = rows[0] if rows else None
    if qa and (not saved or saved["profile"] != qa[0] or saved["networks"] != ["youtube"]
               or saved["accounts"].get("youtube", {}).get("id") != qa[1]):
        saved = None
    return {"connection":saved,"private_pilot":bool(qa) or (is_owner(user) and os.getenv("RABBIT_PRIVATE_SOCIAL_PILOT")=="1"),
            "managed_youtube_pilot":bool(qa)}


@router.post("/private-pilot/youtube-connection")
def qa_connect(authorization:str|None=Header(default=None)):
    user,_ = customer(authorization)
    qa = qa_access(user)
    if not qa:
        raise HTTPException(404,"Teste privado indisponível")
    profile, channel, upstream = qa
    key = os.getenv("RABBIT_YOUTUBE_QA_PROVIDER_KEY", "")
    if not key:
        source = os.getenv("RABBIT_ADMIN_OWNER_USER_ID", "")
        try:
            source_valid = str(uuid.UUID(source)) == source and source != user["id"]
        except ValueError:
            source_valid = False
        if source_valid:
            key = service("/rest/v1/rpc/studio_private_youtube_source_key",
                          payload={"p_owner":source},method="POST")
    if not isinstance(key,str) or not 8 <= len(key) <= 2048 or any(not 33 <= ord(c) <= 126 for c in key):
        raise HTTPException(503,"Conexão de teste indisponível.")
    matches = [p for p in available(Key(key=key)) if p["profile"] == upstream]
    try:
        verified = len(matches) == 1 and social_provider.youtube_target_matches(key, upstream, channel, matches[0])
    except (HTTPError,URLError,TimeoutError,ValueError,TypeError,AttributeError):
        raise HTTPException(409,"O Upload-Post não confirmou os dados do canal. Nada foi enviado.") from None
    if not verified:
        raise HTTPException(409,"O perfil não está ligado ao canal autorizado.")
    rows = service("/rest/v1/studio_social_connections", {"select":"id,profile,networks,accounts","user_id":"eq."+user["id"]})
    if rows:
        saved = rows[0]
        if saved["profile"] == profile and saved["networks"] == ["youtube"] and saved["accounts"].get("youtube", {}).get("id") == channel:
            return {"saved":True}
        raise HTTPException(409,"Já existe uma conexão diferente nesta conta.")
    saved = service("/rest/v1/rpc/studio_connect_private_youtube_qa",payload={
        "p_user":user["id"],"p_profile":profile,"p_channel":channel,
        "p_label":matches[0]["labels"].get("youtube") or channel,"p_key":key,
    }, method="POST")
    if not saved:
        raise HTTPException(409,"Já existe uma conexão diferente nesta conta.")
    return {"saved":True}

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
    if qa_access(user):
        raise HTTPException(403,"Só é permitido um teste privado nesta conta.")
    if data.at and (data.at.tzinfo is None or not datetime.now(timezone.utc)-timedelta(minutes=1)<=data.at<=datetime.now(timezone.utc)+timedelta(days=365)):
        raise HTTPException(422,"Escolha uma data futura dentro de um ano.")
    count=service("/rest/v1/rpc/studio_schedule_post",payload={"p_user":user["id"],"p_output":str(data.output_id),
                  "p_connection":str(data.connection_id),"p_at":data.at.isoformat() if data.at else None},method="POST")
    if not count:raise HTTPException(409,"Envio já solicitado ou conexão indisponível.")
    return {"scheduled":count}

def checked_pilot_owner(authorization):
    user,_=customer(authorization)
    if os.getenv("RABBIT_PRIVATE_SOCIAL_PILOT")!="1" or not (is_owner(user) or qa_access(user)):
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
    qa = qa_access(user)
    if qa:
        profile, channel, upstream = qa
        expected = uuid.uuid5(uuid.UUID(user["id"]),"rabbit-social-test-output-v1")
        rows = service("/rest/v1/studio_social_connections", {"select":"id,profile,networks,accounts","user_id":"eq."+user["id"]})
        if (data.mode != "youtube_private" or data.account != channel or data.output_id != expected or len(rows) != 1
             or rows[0]["id"] != str(data.connection_id) or rows[0]["profile"] != profile or rows[0]["networks"] != ["youtube"]
             or rows[0]["accounts"].get("youtube", {}).get("id") != channel):
            raise HTTPException(409,"Este teste só permite o corte e o canal autorizados.")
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
