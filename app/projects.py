"""Authenticated project creation, private Storage uploads and isolated job requests.
Workers are disabled by default until a dedicated worker is configured.
"""
import json,os,uuid
from typing import Literal
from urllib.request import Request,urlopen
from urllib.error import URLError,HTTPError
from urllib.parse import urlencode,quote
from fastapi import APIRouter,Header,HTTPException
from pydantic import BaseModel,Field,StrictInt
router=APIRouter()
MIN_SOURCE_BYTES=1024
# Advertise decimal MB and keep the preview inside the Supabase Free limit.
MAX_SOURCE_BYTES=50_000_000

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
    lower_media_ext:Literal["mp4","jpg","png","webp"]|None=None

class UploadedSource(BaseModel):
    source_size_bytes:StrictInt|None=None
    lower_size_bytes:StrictInt|None=Field(default=None,gt=0,le=MAX_SOURCE_BYTES)

@router.get("/api/projects")
def list_projects(authorization:str|None=Header(default=None)):
    user,account=customer(authorization)
    rows=service("/rest/v1/projects",{"select":"id,title,status,created_at,updated_at,lower_media_ext","user_id":"eq."+user["id"],"order":"created_at.desc","limit":"40"})
    return {"projects":rows,"worker_online":worker_available(),"upload_limits":source_upload_limits()}

@router.post("/api/projects",status_code=201)
def create_project(data:NewProject,authorization:str|None=Header(default=None)):
    user,account=customer(authorization)
    if data.source_size_bytes is not None:
        validate_source_size(data.source_size_bytes)
    pid=str(uuid.uuid4());path=f'{user["id"]}/{pid}/source.mp4'
    service("/rest/v1/projects",payload={"id":pid,"title":data.title.strip(),"user_id":user["id"],"status":"draft","source_path":path,"lower_media_ext":data.lower_media_ext},method="POST")
    lower_url=None
    if data.lower_media_ext:
        lower_url=f'{SUPA}/storage/v1/object/project-lower-media/{user["id"]}/{pid}/bottom.{data.lower_media_ext}'
    return {"id":pid,"status":"draft","source_path":path,**source_upload_limits(),
            "lower_storage_url":lower_url,
            "storage_url":SUPA+"/storage/v1/object/videos-originais/"+path}

@router.post("/api/projects/{project_id}/upload-complete")
def finish_upload(project_id:uuid.UUID,authorization:str|None=Header(default=None),
                  data:UploadedSource|None=None):
    user,_=customer(authorization)
    rows=service("/rest/v1/projects",{"select":"id,status,source_path,lower_media_ext","id":"eq."+str(project_id),"user_id":"eq."+user["id"]})
    if len(rows)!=1:raise HTTPException(404,"Projeto não encontrado")
    project=rows[0]
    if project["status"]=="uploaded":
        return {"status":"uploaded","project_id":str(project_id),"message":"Envio já confirmado"}
    if project["status"]!="draft":raise HTTPException(409,"Estado de projeto incompatível")
    source=project["source_path"]
    obj=service("/storage/v1/object/info/videos-originais/"+quote(source,safe="/"),method="GET")
    # The top-level object size comes from Storage, not the client's custom metadata.
    size=obj.get("size") if isinstance(obj,dict) else None
    if type(size) is not int:
        raise HTTPException(502,"Não foi possível verificar o tamanho do vídeo no armazenamento")
    validate_source_size(size)
    if data is not None and data.source_size_bytes is not None and data.source_size_bytes!=size:
        raise HTTPException(422,"O vídeo recebido tem um tamanho diferente do arquivo selecionado")
    ext=project.get("lower_media_ext")
    if ext:
        info=service(f'/storage/v1/object/info/project-lower-media/{user["id"]}/{project_id}/bottom.{ext}')
        lower_size=info.get("size") if isinstance(info,dict) else None
        if type(lower_size) is not int or not 0 < lower_size <= MAX_SOURCE_BYTES:
            raise HTTPException(422,"Não foi possível validar o arquivo da parte inferior")
        if data and data.lower_size_bytes is not None and data.lower_size_bytes!=lower_size:
            raise HTTPException(422,"O tamanho da mídia inferior difere do arquivo selecionado")
    updated=service("/rest/v1/projects",{"id":"eq."+str(project_id),"user_id":"eq."+user["id"],"status":"eq.draft"},
                    payload={"status":"uploaded"},method="PATCH")
    if not isinstance(updated,list) or len(updated)!=1:
        raise HTTPException(409,"O projeto mudou enquanto o envio era confirmado")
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
