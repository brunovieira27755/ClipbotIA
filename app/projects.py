"""Authenticated project creation, private Storage uploads and isolated job requests.
Workers are disabled by default until a dedicated worker is configured.
"""
import json,math,os,re,uuid
from typing import Literal
from urllib.request import Request,build_opener
from social_provider import NoRedirect
urlopen=build_opener(NoRedirect).open
from urllib.error import URLError,HTTPError
from urllib.parse import urlencode,quote,urlsplit
from fastapi import APIRouter,Header,HTTPException,Request as WebRequest
from starlette.concurrency import run_in_threadpool
import private_media
from pydantic import BaseModel,ConfigDict,Field,StrictInt,StrictStr,model_validator
from media_uploads import MAX_FILE_BYTES, DIRECT_MAX_BYTES, DIRECT_SOURCE, PART_BUCKET, storage_objects
router=APIRouter()
MIN_SOURCE_BYTES=1024
MAX_SOURCE_BYTES=MAX_FILE_BYTES

def validate_source_size(size:int,max_bytes=MAX_SOURCE_BYTES):
    if size < MIN_SOURCE_BYTES:
        raise HTTPException(422,"O arquivo MP4 precisa ter pelo menos 1.024 bytes")
    if size > max_bytes:
        raise HTTPException(413,"Cada vídeo original pode ter até "+("2 GB" if max_bytes==DIRECT_MAX_BYTES else "200 MB"))

@router.get("/api/projects/upload-limits")
def source_upload_limits():
    """Public preview limits so a visitor can see them before registering."""
    return {"min_bytes":MIN_SOURCE_BYTES,"max_bytes":MAX_SOURCE_BYTES}

def project_upload_limits(uid):
    if private_media.direct_upload_enabled(uid):
        return {"min_bytes":MIN_SOURCE_BYTES,"max_bytes":DIRECT_MAX_BYTES,"resumable_large":True,"large_after":MAX_SOURCE_BYTES}
    return source_upload_limits()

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

def customer(auth, *, allow_oneoff=False):
    from app.main import verified_user,me
    user,_=verified_user(auth)
    account=me(auth)
    if not account["subscription_active"] and not (allow_oneoff and (account.get("oneoff_active") or account.get("welcome_minutes_remaining") is not None)):
        raise HTTPException(403,"Acesso ativo necessário" if allow_oneoff else "Assinatura ativa necessária")
    return user,account

def editor_customer(auth):
    if os.getenv("RABBIT_INFINITEPAY_STUDIO_ENABLED") == "1":
        return customer(auth, allow_oneoff=True)
    return customer(auth)

class SoundtrackSettings(BaseModel):
    start_seconds:StrictInt=Field(default=0,ge=0,lt=90)
    end_seconds:StrictInt|None=Field(default=None,gt=0,le=90)
    volume_percent:StrictInt=Field(default=12,ge=0,le=50)
    fade_in_seconds:StrictInt=Field(default=0,ge=0,le=5)
    fade_out_seconds:StrictInt=Field(default=0,ge=0,le=5)

    @model_validator(mode="after")
    def valid_window(self):
        if self.end_seconds is not None and self.end_seconds<=self.start_seconds:
            raise ValueError("O fim da trilha precisa ser depois do início.")
        return self

class StudioSettings(BaseModel):
    soundtrack:SoundtrackSettings|None=None
    review_first:bool=False
    keep_whole:bool=False
    opening_title:bool=False
    manual_title:StrictStr=Field(default="",max_length=62)
    fixed_camera:bool=False
    export_profile:Literal["standard","compact"]="standard"
    publication_connection:uuid.UUID|None=None
    layout:Literal["solo","split","gameplay","broll","duo"]="solo"
    webcam:Literal["auto","tl","tr","bl","br"]="auto"
    focus:Literal["auto","podcast","humor","suspense","gameplay","educativo"]="auto"
    profile:str=Field(default="Principal",min_length=1,max_length=64)
    caption:Literal["adaptive","classic","dynamic","clean"]="adaptive"
    instruction:str=Field(default="",max_length=500)
    caption_terms:dict[StrictStr,StrictStr]=Field(default_factory=dict,max_length=20)

    research:bool=False
    normalize_audio:bool=True
    requested_clips:StrictInt=Field(default=1,ge=1,le=10)
    clip_duration_target:StrictInt=Field(default=80,ge=70,le=90)

    @model_validator(mode="after")
    def check_terms(self):
        words = [*self.caption_terms, *self.caption_terms.values()]
        if (any(not re.fullmatch(r"[^\W_]{1,28}", word) for word in words)
                or len({key.casefold() for key in self.caption_terms}) != len(self.caption_terms)):
            raise ValueError("Use até 20 pares de palavras sem espaços ou símbolos, sem repetir a origem.")
        return self


class NewProject(BaseModel):
    title:str=Field(min_length=1,max_length=160)
    source_size_bytes:StrictInt|None=None
    source_fingerprint:StrictStr|None=Field(default=None,pattern=r"^[0-9a-f]{64}$")
    lower_media_ext:Literal["mp4","jpg","png","webp"]|None=None
    lower_size_bytes:StrictInt|None=Field(default=None,gt=0,le=MAX_SOURCE_BYTES)
    studio_settings:StudioSettings|None=None
    music_bytes:StrictInt|None=Field(default=None,gt=0,le=32000000)

    @model_validator(mode="after")
    def soundtrack_requires_file(self):
        if self.studio_settings and self.studio_settings.soundtrack and not self.music_bytes:
            raise ValueError("Escolha um MP3 para aplicar os ajustes da trilha.")
        return self

class UploadedSource(BaseModel):
    source_size_bytes:StrictInt|None=None
    lower_size_bytes:StrictInt|None=Field(default=None,gt=0,le=MAX_SOURCE_BYTES)

@router.get("/api/projects")
def list_projects(authorization:str|None=Header(default=None)):
    user,account=editor_customer(authorization)
    rows=service("/rest/v1/projects",{"select":"id,title,status,created_at,updated_at,lower_media_ext,studio_settings,source_size_bytes","user_id":"eq."+user["id"],"order":"created_at.desc","limit":"40"})
    return {"projects":rows,"worker_online":worker_available(),"upload_limits":project_upload_limits(user["id"])}

@router.post("/api/projects",status_code=201)
def create_project(data:NewProject,authorization:str|None=Header(default=None)):
    user,account=editor_customer(authorization)
    if (account.get("oneoff_active") or account.get("welcome_minutes_remaining") is not None) and account.get("available_minutes",0)<=0:
        raise HTTPException(403,"Sem minutos disponíveis para iniciar outro projeto.")
    large=data.source_size_bytes is not None and data.source_size_bytes>MAX_SOURCE_BYTES
    if data.source_size_bytes is not None:
        validate_source_size(data.source_size_bytes,DIRECT_MAX_BYTES if private_media.direct_upload_enabled(user["id"]) else MAX_SOURCE_BYTES)
    if large:
        if not data.source_fingerprint or data.lower_media_ext or data.lower_size_bytes or data.music_bytes:
            raise HTTPException(422,"No piloto de 2 GB, selecione somente o MP4 original, sem mídia ou trilha adicional.")
    elif data.source_fingerprint:
        raise HTTPException(422,"Impressão digital só é utilizada no envio retomável.")
    on_s3=private_media.new_upload_enabled(user["id"])
    if on_s3:
        if data.source_size_bytes is None or (data.lower_media_ext and data.lower_size_bytes is None):
            raise HTTPException(422,"Declare o tamanho dos arquivos antes de enviar.")
        try: private_media.origin()
        except (ValueError,RuntimeError): raise HTTPException(503,"Armazenamento privado temporariamente indisponível") from None
    pid=str(uuid.uuid4());path=f'{user["id"]}/{pid}/'+(DIRECT_SOURCE if large else private_media.S3_SOURCE if on_s3 else "source.mp4")
    if data.lower_size_bytes is not None and not data.lower_media_ext:
        raise HTTPException(422,"Selecione o tipo da mídia inferior")
    if data.studio_settings and (data.studio_settings.layout in ("split","broll")) != bool(data.lower_media_ext):
        raise HTTPException(422,"O enquadramento e a mídia inferior precisam corresponder")
    if data.studio_settings and data.studio_settings.publication_connection:
        if not account.get("subscription_active"):
            raise HTTPException(403,"Este pacote ainda não inclui publicação automática.")
        saved=service("/rest/v1/studio_social_connections",{"select":"id","user_id":"eq."+user["id"],
                      "id":"eq."+str(data.studio_settings.publication_connection)})
        if not saved:raise HTTPException(409,"A conexão social mudou. Confira as redes antes de publicar.")
    if large:
        existing=service("/rest/v1/projects",{"select":"id,status,source_path,title,studio_settings,source_size_bytes,source_fingerprint","user_id":"eq."+user["id"],"source_fingerprint":"not.is.null","status":"in.(draft,uploaded)","limit":"1"})
        settings=data.studio_settings.model_dump(mode="json") if data.studio_settings else None
        if existing:
            old=existing[0]
            if (old.get("source_fingerprint")!=data.source_fingerprint or old.get("source_size_bytes")!=data.source_size_bytes or old.get("title")!=data.title.strip() or old.get("studio_settings")!=settings or old.get("source_path")!=f'{user["id"]}/{old["id"]}/{DIRECT_SOURCE}'):
                raise HTTPException(409,{"code":"large_draft_open","project_id":old["id"],"message":"Retome o mesmo MP4 ou descarte o rascunho anterior."})
            pid,path,status=old["id"],old["source_path"],old["status"]
        else:
            service("/rest/v1/projects",payload={"id":pid,"title":data.title.strip(),"user_id":user["id"],"status":"draft","source_path":path,"studio_settings":settings,"source_size_bytes":data.source_size_bytes,"source_fingerprint":data.source_fingerprint},method="POST")
            status="draft"
        return {"id":pid,"status":status,"source_path":path,**project_upload_limits(user["id"]),"resumable":{"endpoint":private_media.origin(),"key":private_media.key_for("videos-originais",path),"fingerprint":data.source_fingerprint,"mode":"railway-direct-v3"}}
    service("/rest/v1/projects",payload={"id":pid,"title":data.title.strip(),"user_id":user["id"],"status":"draft","source_path":path,"lower_media_ext":data.lower_media_ext,
            "studio_settings":data.studio_settings.model_dump(mode="json") if data.studio_settings else None,"music_bytes":data.music_bytes,
            "source_size_bytes":data.source_size_bytes,"lower_size_bytes":data.lower_size_bytes},method="POST")
    def storage_url(bucket,key):
        if on_s3:
            asset=key.split("/")[2]
            part=key.split("/")[-1] if bucket==PART_BUCKET else "whole"
            return f"/api/projects/{pid}/private-media/{asset}/{part}"
        return f"{SUPA}/storage/v1/object/{bucket}/{key}"
    def upload_parts(bucket,key,size):
        return [{"url":storage_url(b,k),"size":n}
                for b,k,n in storage_objects(bucket,key,size) if b==PART_BUCKET]
    lower_url=None
    lower_parts=[]
    if data.lower_media_ext:
        lower_path=f'{user["id"]}/{pid}/bottom.{data.lower_media_ext}'
        lower_url=storage_url("project-lower-media",lower_path)
        lower_parts=upload_parts("project-lower-media",lower_path,data.lower_size_bytes)
    return {"id":pid,"status":"draft","source_path":path,**project_upload_limits(user["id"]),
            "source_parts":upload_parts("videos-originais",path,data.source_size_bytes),"lower_parts":lower_parts,
            "lower_storage_url":lower_url,"music_url":storage_url("project-soundtracks",f"{user['id']}/{pid}/music.mp3") if data.music_bytes else None,
            "storage_url":storage_url("videos-originais",path)}

@router.post("/api/projects/{project_id}/private-media/{asset}/{part}")
async def upload_private_media(project_id:uuid.UUID,asset:str,part:str,request:WebRequest,authorization:str|None=Header(default=None)):
    """Server-selected immutable object key; no S3 credentials in browser."""
    user,_=await run_in_threadpool(editor_customer,authorization)
    if not private_media.enabled():raise HTTPException(503,"Armazenamento privado temporariamente indisponível")
    rows=await run_in_threadpool(service,"/rest/v1/projects",{"select":"id,status,source_path,lower_media_ext,source_size_bytes,lower_size_bytes,music_bytes","id":"eq."+str(project_id),"user_id":"eq."+user["id"]})
    if len(rows)!=1:raise HTTPException(404,"Projeto não encontrado")
    project=rows[0];prefix=f'{user["id"]}/{project_id}/'
    if project["status"]!="draft" or project["source_path"]!=prefix+private_media.S3_SOURCE:
        raise HTTPException(409,"Envio indisponível para este projeto")
    lower=project.get("lower_media_ext")
    choices={private_media.S3_SOURCE:("videos-originais",project.get("source_size_bytes")),"music.mp3":("project-soundtracks",project.get("music_bytes"))}
    if lower in ("mp4","jpg","png","webp"):
        choices['bottom.'+lower]=("project-lower-media",project.get("lower_size_bytes"))
    if asset not in choices or not choices[asset][1]:raise HTTPException(404,"Arquivo não declarado")
    bucket,declared=choices[asset]
    options=storage_objects(bucket,prefix+asset,declared)
    match=[(b,k,n) for b,k,n in options if (k.rsplit('/',1)[-1] if b==PART_BUCKET else "whole")==part]
    if len(match)!=1:raise HTTPException(404,"Parte não declarada")
    b,k,n=match[0]
    if request.headers.get('content-length')!=str(n):raise HTTPException(422,"Tamanho do arquivo incorreto")
    import tempfile
    with tempfile.TemporaryFile() as stream:
        count=0
        async for chunk in request.stream():
            count+=len(chunk)
            if count>n:raise HTTPException(413,"Arquivo excede tamanho declarado")
            stream.write(chunk)
        if count!=n:raise HTTPException(422,"Envio incompleto")
        stream.seek(0)
        try:
            await run_in_threadpool(private_media.put_new,b,k,stream,n)
        except Exception:
            raise HTTPException(502,"Não foi possível confirmar o armazenamento privado") from None
    return {"stored":True}

@router.post("/api/projects/{project_id}/upload-complete")
def finish_upload(project_id:uuid.UUID,authorization:str|None=Header(default=None),
                  data:UploadedSource|None=None):
    user,_=editor_customer(authorization)
    rows=service("/rest/v1/projects",{"select":"id,status,source_path,lower_media_ext,source_size_bytes,lower_size_bytes,music_bytes","id":"eq."+str(project_id),"user_id":"eq."+user["id"]})
    if len(rows)!=1:raise HTTPException(404,"Projeto não encontrado")
    project=rows[0]
    if project["status"]=="uploaded":
        return {"status":"uploaded","project_id":str(project_id),"message":"Envio já confirmado"}
    if project["status"]!="draft":raise HTTPException(409,"Estado de projeto incompatível")
    source=project["source_path"]
    on_s3=private_media.source_is_s3(user["id"],project_id,source)
    direct=source==f'{user["id"]}/{project_id}/{DIRECT_SOURCE}'
    def stored_size(bucket,key,declared):
        total=0
        for b,k,expected in storage_objects(bucket,key,declared):
            if on_s3:
                if not private_media.enabled():raise HTTPException(503,"Armazenamento privado temporariamente indisponível")
                try:actual=private_media.size(b,k)
                except Exception:raise HTTPException(502,"Não foi possível verificar o arquivo privado") from None
            else:
                info=service(f"/storage/v1/object/info/{b}/"+quote(k,safe="/"),method="GET")
                actual=info.get("size") if isinstance(info,dict) else None
            if type(actual) is not int:
                raise HTTPException(502,"Não foi possível verificar o tamanho do arquivo no armazenamento")
            if expected is not None and actual!=expected:
                raise HTTPException(422,"Envio incompleto ou com tamanho incorreto")
            total+=actual
        return total
    size=stored_size("videos-originais",source,project.get("source_size_bytes"))
    validate_source_size(size,DIRECT_MAX_BYTES if direct else MAX_SOURCE_BYTES)
    if data is not None and data.source_size_bytes is not None and data.source_size_bytes!=size:
        raise HTTPException(422,"O vídeo recebido tem um tamanho diferente do arquivo selecionado")
    if project.get("music_bytes"):
        stored_size("project-soundtracks",f'{user["id"]}/{project_id}/music.mp3',project["music_bytes"])
    ext=project.get("lower_media_ext")
    if ext:
        lower_size=stored_size("project-lower-media",f'{user["id"]}/{project_id}/bottom.{ext}',project.get("lower_size_bytes"))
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
    requested_clips:int=Field(ge=1,le=10)
    clip_duration_target:int=Field(ge=70,le=90)

@router.post("/api/projects/{project_id}/queue")
def enqueue(project_id:uuid.UUID,data:QueueJob,authorization:str|None=Header(default=None)):
    user,account=editor_customer(authorization)
    if (account.get("oneoff_active") or account.get("welcome_minutes_remaining") is not None) and account.get("available_minutes",0)<=0:
        raise HTTPException(403,"Sem minutos disponíveis para iniciar outro projeto.")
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
    user,_=editor_customer(authorization)
    rows=service("/rest/v1/edit_jobs",{"select":"id,project_id,status,progress,requested_clips,error_message,created_at","user_id":"eq."+user["id"],"order":"created_at.desc","limit":"40"})
    return {"jobs":rows}

@router.get("/api/outputs")
def outputs(authorization:str|None=Header(default=None)):
    user,_=editor_customer(authorization)
    rows=service("/rest/v1/video_outputs",{"select":"id,project_id,job_id,duration_seconds,created_at","user_id":"eq."+user["id"],"order":"created_at.desc","limit":"40"})
    return {"outputs":rows}

class PlanTrim(BaseModel):
    model_config=ConfigDict(extra="forbid")
    index:StrictInt=Field(ge=0,le=9)
    start_ms:StrictInt=Field(ge=0,le=9_007_199_254_740_991)
    end_ms:StrictInt=Field(ge=0,le=9_007_199_254_740_991)

class PlanDecision(BaseModel):
    model_config=ConfigDict(extra="forbid")
    choices:list[StrictInt]|None=Field(min_length=1,max_length=10)
    trims:list[PlanTrim]|None=Field(default=None,min_length=1,max_length=10)

def speech_phrases(seg):
    """Use observed word onsets for sentence boundaries, never interpolate times."""
    words = seg.get("words") or []
    previous = seg["start"]
    splits = [0]
    for i, word in enumerate(words):
        a, b, token = word.get("start"), word.get("end"), word.get("text")
        if not (type(a) in (int,float) and type(b) in (int,float)
                and previous <= a < b <= seg["end"] and isinstance(token,str) and token.strip()):
            return [seg]
        if i and re.search(r'[.!?…]["”’)]*$', words[i-1]["text"].strip()) and re.search(r'\w', token):
            splits.append(i)
        previous = b
    compact = lambda s: "".join(s.split())
    if len(splits)==1 or compact("".join(w["text"] for w in words)) != compact(seg["text"]):
        return [seg]
    phrases = []
    for start, stop in zip(splits, splits[1:]+[len(words)]):
        group = words[start:stop]
        text = re.sub(r"\s+([,.;:!?…])", r"\1", " ".join(w["text"].strip() for w in group))
        phrases.append(dict(start=group[0]["start"],end=group[-1]["end"],text=text,words=group))
    return phrases


def review_lines(candidate, transcript):
    """Expose only speech wholly inside this suggestion, never raw ASR metadata."""
    lines = []
    for seg in transcript:
        a, b = seg.get("start"), seg.get("end")
        text = seg.get("text")
        if not (type(a) in (float,int) and type(b) in (float,int)
                and candidate["start"] <= a < b <= candidate["end"]
                and isinstance(text,str) and text.strip()):
            continue
        for phrase in speech_phrases(seg):
            lo = math.ceil(phrase["start"]*1000-1e-6)
            hi = math.floor(phrase["end"]*1000+1e-6)
            if hi <= lo:
                continue
            if len(lines) >= 200:
                return []  # Keep the text and numeric review for exceptional inputs.
            uncertain = any(type(w.get("confidence")) in (float,int) and 0 <= w["confidence"] < .4
                            and len(str(w.get("text","")).strip()) >= 3 for w in phrase.get("words") or [])
            lines.append({"start_ms":lo,"end_ms":hi,"text":phrase["text"][:900],"check":uncertain})
    return lines


@router.get("/api/jobs/{job_id}/plan")
def plan(job_id:uuid.UUID,authorization:str|None=Header(default=None)):
    user,_=editor_customer(authorization)
    rows=service("/rest/v1/studio_edit_plans",{"select":"candidates,expires_at,transcript",
                 "job_id":"eq."+str(job_id),"user_id":"eq."+user["id"],"approved":"is.null"})
    if not rows:raise HTTPException(404,"Plano indisponível")
    result = dict(rows[0])
    transcript = result.pop("transcript", None) or []
    result["candidates"] = [dict(c, lines=review_lines(c, transcript)) for c in result["candidates"]]
    return result

@router.post("/api/jobs/{job_id}/plan")
def decide(job_id:uuid.UUID,data:PlanDecision,authorization:str|None=Header(default=None)):
    user,_=editor_customer(authorization)
    if data.trims:
        if (not data.choices or len(set(data.choices))!=len(data.choices)
                or len({t.index for t in data.trims})!=len(data.trims)
                or any(t.index not in data.choices or not 15_000<=t.end_ms-t.start_ms<=90_000 for t in data.trims)):
            raise HTTPException(422,"Escolha recortes válidos de 15 a 90 segundos.")
        accepted=service("/rest/v1/rpc/studio_decide_trimmed_plan",payload={
            "p_user":user["id"],"p_job":str(job_id),"p_choices":data.choices,
            "p_trims":[trim.model_dump() for trim in data.trims]},method="POST")
    else:
        accepted=service("/rest/v1/rpc/studio_decide_plan",payload={"p_user":user["id"],"p_job":str(job_id),
                         "p_choices":data.choices},method="POST")
    if not accepted:raise HTTPException(409,"O plano expirou, mudou ou contém uma escolha inválida")
    return {"saved":True}

@router.get("/api/outputs/{output_id}/review")
def review(output_id:uuid.UUID,authorization:str|None=Header(default=None)):
    user,_=editor_customer(authorization)
    rows=service("/rest/v1/video_outputs",{"select":"editorial_report,editorial_feedback",
                 "id":"eq."+str(output_id),"user_id":"eq."+user["id"]})
    if len(rows)!=1:raise HTTPException(404,"Corte não encontrado")
    return rows[0]

class Feedback(BaseModel):
    narrative:StrictInt=Field(ge=1,le=5)
    framing:StrictInt=Field(ge=1,le=5)
    audio:StrictInt=Field(ge=1,le=5)
    captions:StrictInt=Field(ge=1,le=5)
    quality:StrictInt=Field(ge=1,le=5)
    creativity:StrictInt=Field(ge=1,le=5)
    correction:str=Field(default="",max_length=500)
    next_caption:Literal["","classic","dynamic","clean"]=""

@router.put("/api/outputs/{output_id}/feedback")
def save_feedback(output_id:uuid.UUID,data:Feedback,authorization:str|None=Header(default=None)):
    user,_=editor_customer(authorization)
    rows=service("/rest/v1/video_outputs",{"select":"id","id":"eq."+str(output_id),"user_id":"eq."+user["id"]},
                 {"editorial_feedback":data.model_dump()},"PATCH")
    if len(rows)!=1:raise HTTPException(404,"Corte não encontrado")
    return {"saved":True}

@router.get("/api/outputs/{output_id}/download")
def download(output_id:uuid.UUID,authorization:str|None=Header(default=None)):
    user,_=editor_customer(authorization)
    rows=service("/rest/v1/video_outputs",{"select":"storage_path","id":"eq."+str(output_id),"user_id":"eq."+user["id"]})
    if len(rows)!=1:raise HTTPException(404,"Arquivo não encontrado")
    raw_path=rows[0]["storage_path"]
    try:
        owner,project_id,_=private_media.output_identity(raw_path)
    except (TypeError,ValueError):raise HTTPException(404,"Arquivo não encontrado") from None
    if owner!=user["id"]:raise HTTPException(404,"Arquivo não encontrado")
    if private_media.enabled():
        try:
            project_rows=service("/rest/v1/projects",{"select":"source_path","id":"eq."+project_id,"user_id":"eq."+owner})
            if len(project_rows)!=1:raise HTTPException(404,"Projeto não encontrado")
            if private_media.output_on_s3(raw_path,project_rows[0].get("source_path")):
                return {"url":private_media.signed_download("videos-editados",raw_path,180),"expires_in":180}
        except HTTPException:raise
        except Exception:raise HTTPException(502,"Falha ao criar download privado") from None
    path=quote(raw_path,safe="/")
    signed=service("/storage/v1/object/sign/videos-editados/"+path,payload={"expiresIn":180},method="POST")
    url=signed.get("signedURL") or signed.get("signedUrl")
    if not url:raise HTTPException(502,"Falha ao criar download privado")
    if url.startswith("/storage/v1/"):
        link=SUPA+url
    elif url.startswith("/object/"):
        link=SUPA+"/storage/v1"+url
    elif url.startswith("https://") and urlsplit(url).netloc==urlsplit(SUPA).netloc and urlsplit(url).path.startswith("/storage/v1/object/"):
        link=url
    else:
        raise HTTPException(502,"Resposta de download inválida")
    return {"url":link,"expires_in":180}
