"""Authenticated project creation, private Storage uploads and isolated job requests.
Workers are disabled by default until a dedicated worker is configured.
"""
import json,os,re,uuid
from urllib.request import Request,urlopen
from urllib.error import URLError,HTTPError
from urllib.parse import urlencode,quote
from fastapi import APIRouter,Header,HTTPException
from pydantic import BaseModel,Field,StrictInt
router=APIRouter()
MIN_SOURCE_BYTES=1024
# Advertise decimal MB and keep the preview inside the Supabase Free limit.
MAX_SOURCE_BYTES=50_000_000
TUS_STAGE_THRESHOLD_BYTES=6_000_000
TUS_CHUNK_BYTES=6*1024*1024

def validate_source_size(size:int):
    if size < MIN_SOURCE_BYTES:
        raise HTTPException(422,"O arquivo MP4 precisa ter pelo menos 1.024 bytes")
    if size > MAX_SOURCE_BYTES:
        raise HTTPException(413,"Cada vídeo original pode ter até 50 MB")

@router.get("/api/projects/upload-limits")
def source_upload_limits():
    """Public preview limits so a visitor can see them before registering."""
    return {"min_bytes":MIN_SOURCE_BYTES,"max_bytes":MAX_SOURCE_BYTES}

SUPA=os.getenv("SUPABASE_URL","https://cyijeviwqusrgpoqbugx.supabase.co").rstrip("/")

def stage_tus_users():
    if os.getenv("RABBIT_TUS_UPLOADS_ENABLED")!="1":
        return set()
    return {item.strip() for item in os.getenv("RABBIT_TUS_UPLOADS_TEST_USER_IDS","").split(",") if item.strip()}

def stage_tus_origin():
    """Only permit the exact project-owned Storage hostname as an opt-in."""
    match=re.fullmatch(r"https://([a-z0-9]{20})\.supabase\.co",SUPA)
    return f"https://{match.group(1)}.storage.supabase.co" if match and stage_tus_users() else None

def stage_tus_config(user_id,size):
    if size is None or size<=TUS_STAGE_THRESHOLD_BYTES or user_id not in stage_tus_users():
        return None
    origin=stage_tus_origin()
    if origin:
        return {"endpoint":origin+"/storage/v1/upload/resumable","chunk_bytes":TUS_CHUNK_BYTES}
def admin_headers():
    key=os.getenv("SUPABASE_SERVICE_ROLE_KEY","")
    if not key:raise HTTPException(503,"Armazenamento privado ainda não configurado no servidor")
    return {"apikey":key,"Authorization":"Bearer "+key,"Content-Type":"application/json","Prefer":"return=representation"}

def service(path,params=None,payload=None,method="GET",raw=False):
    url=SUPA+path+("?"+urlencode(params) if params else "")
    h=admin_headers()
    req=Request(url,headers=h,method=method,data=json.dumps(payload).encode() if payload is not None else None)
    try:
        with urlopen(req,timeout=12) as r:
            if raw:return r.status
            body=r.read()
            return json.loads(body) if body else {}
    except (HTTPError,URLError,TimeoutError,ValueError) as e:
        if isinstance(e,HTTPError) and e.code==404:raise HTTPException(404,"Arquivo não encontrado") from e
        raise HTTPException(502,"Falha ao comunicar com banco ou armazenamento privado") from e

def customer(auth):
    from app.main import verified_user,me
    user,_=verified_user(auth)
    account=me(auth)
    if not account["subscription_active"]:
        raise HTTPException(403,"Assinatura ativa necessária")
    return user,account

class NewProject(BaseModel):
    title:str=Field(min_length=1,max_length=160)
    source_size_bytes:StrictInt|None=None

class UploadedSource(BaseModel):
    source_size_bytes:StrictInt|None=None

@router.get("/api/projects")
def list_projects(authorization:str|None=Header(default=None)):
    user,account=customer(authorization)
    rows=service("/rest/v1/projects",{"select":"id,title,status,created_at,updated_at","user_id":"eq."+user["id"],"order":"created_at.desc","limit":"40"})
    return {"projects":rows,"worker_online":worker_available(),"upload_limits":source_upload_limits()}

@router.post("/api/projects",status_code=201)
def create_project(data:NewProject,authorization:str|None=Header(default=None)):
    user,account=customer(authorization)
    if data.source_size_bytes is not None:
        validate_source_size(data.source_size_bytes)
    pid=str(uuid.uuid4());path=f'{user["id"]}/{pid}/source.mp4'
    rows=service("/rest/v1/projects",payload={"id":pid,"title":data.title.strip(),"user_id":user["id"],"status":"draft","source_path":path},method="POST")
    result={"id":pid,"status":"draft","source_path":path,**source_upload_limits(),
            "storage_url":SUPA+"/storage/v1/object/videos-originais/"+path}
    staged=stage_tus_config(user["id"],data.source_size_bytes)
    if staged:
        result["resumable_upload"]=staged
    return result

@router.post("/api/projects/{project_id}/upload-complete")
def finish_upload(project_id:uuid.UUID,authorization:str|None=Header(default=None),
                  data:UploadedSource|None=None):
    user,_=customer(authorization)
    rows=service("/rest/v1/projects",{"select":"id,status,source_path","id":"eq."+str(project_id),"user_id":"eq."+user["id"]})
    if len(rows)!=1:raise HTTPException(404,"Projeto não encontrado")
    project=rows[0]
    if project["status"] not in {"draft","uploaded"}:raise HTTPException(409,"Estado de projeto incompatível")
    source=project["source_path"]
    obj=service("/storage/v1/object/info/videos-originais/"+quote(source,safe="/"),method="GET")
    # The top-level object size comes from Storage, not the client's custom metadata.
    size=obj.get("size") if isinstance(obj,dict) else None
    if type(size) is not int:
        raise HTTPException(502,"Não foi possível verificar o tamanho do vídeo no armazenamento")
    validate_source_size(size)
    if data is not None and data.source_size_bytes is not None and data.source_size_bytes!=size:
        raise HTTPException(422,"O vídeo recebido tem um tamanho diferente do arquivo selecionado")
    # The client may retry after a successful response was lost before arriving.
    if project["status"]=="uploaded":
        return upload_result(project_id)
    updated=service("/rest/v1/projects",{"id":"eq."+str(project_id),"user_id":"eq."+user["id"],"status":"eq.draft"},
                    payload={"status":"uploaded"},method="PATCH")
    if not isinstance(updated,list) or len(updated)!=1:
        raise HTTPException(409,"O projeto mudou enquanto o envio era confirmado")
    return upload_result(project_id)

def upload_result(project_id):
    return {"status":"uploaded","project_id":str(project_id),"message":"Vídeo recebido; processamento ainda não iniciado"}

def worker_available():
    """A configured flag alone is not proof a worker process is alive."""
    if os.getenv("RABBIT_WORKER_ENABLED")!="1":
        return False
    from datetime import datetime,timedelta,timezone
    threshold=(datetime.now(timezone.utc)-timedelta(seconds=75)).isoformat()
    try:
        rows=service("/rest/v1/worker_heartbeats",{
            "select":"worker_id",
            "last_seen":"gte."+threshold,
            "limit":"1"
        })
        return bool(rows)
    except HTTPException:
        return False

class QueueJob(BaseModel):
    requested_clips:int=Field(ge=1,le=3)
    clip_duration_target:int=Field(ge=70,le=90)

@router.post("/api/projects/{project_id}/queue")
def enqueue(project_id:uuid.UUID,data:QueueJob,authorization:str|None=Header(default=None)):
    user,account=customer(authorization)
    if not worker_available():
        raise HTTPException(503,"Worker de edição está indisponível; seu vídeo foi preservado")
    rows=service("/rest/v1/projects",{"select":"id,status","id":"eq."+str(project_id),"user_id":"eq."+user["id"]})
    if len(rows)!=1:raise HTTPException(404,"Projeto não encontrado")
    if rows[0]["status"]!="uploaded":raise HTTPException(409,"Vídeo não está pronto para entrar na fila")
    job_id=service("/rest/v1/rpc/enqueue_editorial_job",
      payload={"p_user_id":user["id"],"p_project_id":str(project_id),
               "p_count":data.requested_clips,"p_target":data.clip_duration_target},
      method="POST")
    return {"job_id":job_id,"status":"queued",
            "message":"Trabalho aceito atomicamente; a reserva dos minutos ocorrerá após validar o vídeo"}


@router.get("/api/jobs")
def jobs(authorization:str|None=Header(default=None)):
    user,_=customer(authorization)
    rows=service("/rest/v1/edit_jobs",{"select":"id,project_id,status,progress,error_message,created_at","user_id":"eq."+user["id"],"order":"created_at.desc","limit":"40"})
    return {"jobs":rows}

@router.get("/api/outputs")
def outputs(authorization:str|None=Header(default=None)):
    user,_=customer(authorization)
    rows=service("/rest/v1/video_outputs",{"select":"id,project_id,job_id,duration_seconds,created_at","user_id":"eq."+user["id"],"order":"created_at.desc","limit":"40"})
    return {"outputs":rows}

@router.get("/api/outputs/{output_id}/download")
def download(output_id:uuid.UUID,authorization:str|None=Header(default=None)):
    user,_=customer(authorization)
    rows=service("/rest/v1/video_outputs",{"select":"storage_path","id":"eq."+str(output_id),"user_id":"eq."+user["id"]})
    if len(rows)!=1:raise HTTPException(404,"Arquivo não encontrado")
    path=quote(rows[0]["storage_path"],safe="/")
    signed=service("/storage/v1/object/sign/videos-editados/"+path,payload={"expiresIn":180},method="POST")
    url=signed.get("signedURL") or signed.get("signedUrl")
    if not url:raise HTTPException(502,"Falha ao criar download privado")
    if url.startswith("/storage/v1/"):
        link=SUPA+url
    elif url.startswith("/object/"):
        link=SUPA+"/storage/v1"+url
    elif url.startswith("https://"):
        link=url
    else:
        raise HTTPException(502,"Resposta de download inválida")
    return {"url":link,"expires_in":180}
