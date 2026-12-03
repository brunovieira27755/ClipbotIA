"""Authenticated project creation, private Storage uploads and isolated job requests.
Workers are disabled by default until a dedicated worker is configured.
"""
import json,os,uuid
from urllib.request import Request,urlopen
from urllib.error import URLError,HTTPError
from urllib.parse import urlencode,quote
from fastapi import APIRouter,Header,HTTPException
from pydantic import BaseModel,Field
router=APIRouter()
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

@router.get("/api/projects")
def list_projects(authorization:str|None=Header(default=None)):
    user,account=customer(authorization)
    rows=service("/rest/v1/projects",{"select":"id,title,status,created_at,updated_at","user_id":"eq."+user["id"],"order":"created_at.desc","limit":"40"})
    return {"projects":rows,"worker_online":worker_available()}

@router.post("/api/projects",status_code=201)
def create_project(data:NewProject,authorization:str|None=Header(default=None)):
    user,account=customer(authorization)
    pid=str(uuid.uuid4());path=f'{user["id"]}/{pid}/source.mp4'
    rows=service("/rest/v1/projects",payload={"id":pid,"title":data.title.strip(),"user_id":user["id"],"status":"draft","source_path":path},method="POST")
    return {"id":pid,"status":"draft","source_path":path,"max_bytes":52428800,
            "storage_url":SUPA+"/storage/v1/object/videos-originais/"+path}

@router.post("/api/projects/{project_id}/upload-complete")
def finish_upload(project_id:uuid.UUID,authorization:str|None=Header(default=None)):
    user,_=customer(authorization)
    rows=service("/rest/v1/projects",{"select":"id,status,source_path","id":"eq."+str(project_id),"user_id":"eq."+user["id"]})
    if len(rows)!=1:raise HTTPException(404,"Projeto não encontrado")
    project=rows[0]
    if project["status"]!="draft":raise HTTPException(409,"Estado de projeto incompatível")
    source=project["source_path"]
    service("/storage/v1/object/info/videos-originais/"+quote(source,safe="/"),method="GET")
    service("/rest/v1/projects",{"id":"eq."+str(project_id),"user_id":"eq."+user["id"]},payload={"status":"uploaded"},method="PATCH")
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
