"""Control-plane only: browser bytes go directly to a private Railway bucket."""
import math
import uuid

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field, StrictInt, StrictStr

from . import projects
from media_uploads import MAX_FILE_BYTES, DIRECT_MAX_BYTES, DIRECT_SOURCE
from railway_upload import PART_BYTES_S3, client
import private_media

router=APIRouter()


class PartRequest(BaseModel):
    part: StrictInt=Field(ge=1,le=63)


class BeginRequest(BaseModel):
    fingerprint: StrictStr=Field(pattern=r"^[0-9a-f]{64}$")


def current(auth, pid, status=("draft",)):
    user,_=projects.editor_customer(auth)
    if not private_media.enabled():
        raise HTTPException(403,"Envio grande indisponível para esta conta")
    rows=projects.service("/rest/v1/projects",{"select":"id,status,source_path,source_size_bytes,source_fingerprint,source_upload_id","id":"eq."+str(pid),"user_id":"eq."+user["id"]})
    if len(rows)!=1:raise HTTPException(404,"Projeto não encontrado")
    row=rows[0]
    if row["source_path"]!=f'{user["id"]}/{pid}/{DIRECT_SOURCE}' or row["status"] not in status:
        raise HTTPException(409,"Projeto não está disponível para envio")
    if not MAX_FILE_BYTES<row["source_size_bytes"]<=DIRECT_MAX_BYTES or not row.get("source_fingerprint"):
        raise HTTPException(409,"Dados do envio incompatíveis")
    return user,row


def key(path):
    return private_media.key_for("videos-originais",path)


def call(method,**kw):
    try:
        s3,bucket=client()
        return getattr(s3,method)(Bucket=bucket,**kw)
    except Exception as e:
        raise HTTPException(502,"O armazenamento não confirmou a operação. Tente novamente.") from e


def multipart_size(n,size):
    return min(PART_BYTES_S3,size-(n-1)*PART_BYTES_S3)


def accepted_parts(row):
    upload=row.get("source_upload_id")
    if not upload:
        return []
    result=call("list_parts",Key=key(row["source_path"]),UploadId=upload,MaxParts=100)
    if result.get("IsTruncated") is True:raise HTTPException(422,"Limite de partes excedido")
    parts=sorted(result.get("Parts",[]),key=lambda x:x["PartNumber"])
    expected=math.ceil(row["source_size_bytes"]/PART_BYTES_S3)
    if len({p["PartNumber"] for p in parts})!=len(parts) or any(
        type(p["PartNumber"]) is not int or not 1<=p["PartNumber"]<=expected
        or p["Size"]!=multipart_size(p["PartNumber"],row["source_size_bytes"])
        or not p.get("ETag") for p in parts):
        raise HTTPException(422,"As partes não correspondem ao arquivo")
    return parts


@router.post("/api/projects/{pid}/multipart")
def begin(pid:uuid.UUID,data:BeginRequest,authorization:str|None=Header(default=None)):
    user,row=current(authorization,pid)
    if row["source_fingerprint"]!=data.fingerprint:
        raise HTTPException(409,"Selecione o mesmo MP4 para retomar")
    if not row.get("source_upload_id"):
        started=call("create_multipart_upload",Key=key(row["source_path"]),ContentType="video/mp4")
        upload=started["UploadId"]
        try:
            changed=projects.service("/rest/v1/projects",
                {"id":"eq."+str(pid),"user_id":"eq."+user["id"],"status":"eq.draft","source_upload_id":"is.null"},
                payload={"source_upload_id":upload},method="PATCH")
        except HTTPException:
            # Lost PATCH acknowledgment: do not abort until the stored ID and
            # state have been read, because this write may have won.
            changed=[]
        if len(changed)!=1:
            _,latest=current(authorization,pid,("draft","uploaded","queued","processing","completed","failed","cancelled"))
            if latest.get("source_upload_id")!=upload:
                call("abort_multipart_upload",Key=key(row["source_path"]),UploadId=upload)
            if latest["status"]!="draft" or not latest.get("source_upload_id"):
                raise HTTPException(409,"O rascunho mudou; recarregue o Estúdio")
            row=latest
        else:
            row["source_upload_id"]=upload
    return {"received":[p["PartNumber"] for p in accepted_parts(row)],"part_bytes":PART_BYTES_S3}


@router.post("/api/projects/{pid}/multipart/sign")
def sign(pid:uuid.UUID,data:PartRequest,authorization:str|None=Header(default=None)):
    _,row=current(authorization,pid)
    if not row.get("source_upload_id") or data.part>math.ceil(row["source_size_bytes"]/PART_BYTES_S3):
        raise HTTPException(422,"Parte fora do arquivo selecionado")
    length=multipart_size(data.part,row["source_size_bytes"])
    try:
        s3,bucket=client()
        url=s3.generate_presigned_url("upload_part",Params={"Bucket":bucket,"Key":key(row["source_path"]),
            "UploadId":row["source_upload_id"],"PartNumber":data.part,"ContentLength":length},ExpiresIn=900)
        from urllib.parse import parse_qs,urlsplit
        target=urlsplit(url); trusted=urlsplit(private_media.origin())
        signed=parse_qs(target.query).get("X-Amz-SignedHeaders",[""])[0].split(";")
        if target.scheme!="https" or target.netloc!=trusted.netloc or target.path!="/"+key(row["source_path"]) or target.fragment or "content-length" not in signed:
            raise ValueError("Unsigned size or unexpected target")
    except Exception as e:
        raise HTTPException(502,"Não foi possível assinar a parte do arquivo") from e
    return {"url":url,"part":data.part,"bytes":length}


def verify_assembled(path,size):
    try:
        r=call("head_object",Key=key(path))
    except HTTPException as exc:
        from botocore.exceptions import ClientError
        err=exc.__cause__
        if isinstance(err,ClientError) and err.response.get("ResponseMetadata",{}).get("HTTPStatusCode")==404:
            return False
        raise
    if r.get("ContentLength")!=size:
        raise HTTPException(422,"O arquivo no bucket não tem o tamanho esperado")
    return True


def cleanup_cancelled(row):
    from botocore.exceptions import ClientError
    upload=row.get("source_upload_id")
    if upload:
        try:
            call("abort_multipart_upload",Key=key(row["source_path"]),UploadId=upload)
        except HTTPException as exc:
            err=exc.__cause__
            if not isinstance(err,ClientError) or err.response.get("Error",{}).get("Code")!="NoSuchUpload":
                raise
    call("delete_object",Key=key(row["source_path"]))


@router.post("/api/projects/{pid}/multipart/cancel")
def cancel(pid:uuid.UUID,authorization:str|None=Header(default=None)):
    user,row=current(authorization,pid,("draft","uploaded","cancelled"))
    if row["status"] in ("draft","uploaded"):
        # The queue RPC locks the same row before checking 'uploaded' and
        # switching to 'queued'. If it wins, this compare-and-set cannot delete.
        changed=projects.service("/rest/v1/projects",
            {"id":"eq."+str(pid),"user_id":"eq."+user["id"],"status":"eq."+row["status"]},
            payload={"status":"cancelled"},method="PATCH")
        if not isinstance(changed,list) or len(changed)!=1:
            _,row=current(authorization,pid,("cancelled",))
        else:
            # The CAS response includes any upload ID claimed just before cancellation.
            row=changed[0]
    cleanup_cancelled(row)
    return {"status":"cancelled"}


@router.post("/api/projects/{pid}/multipart/finish")
def assemble(pid:uuid.UUID,authorization:str|None=Header(default=None)):
    _,row=current(authorization,pid)
    path,size=row["source_path"],row["source_size_bytes"]
    if verify_assembled(path,size):
        return {"assembled":True}
    parts=accepted_parts(row)
    if len(parts)!=math.ceil(size/PART_BYTES_S3) or any(p["PartNumber"]!=i for i,p in enumerate(parts,1)):
        raise HTTPException(409,"Ainda faltam partes para confirmar o envio")
    try:
        call("complete_multipart_upload",Key=key(path),UploadId=row["source_upload_id"],IfNoneMatch="*",
            MultipartUpload={"Parts":[{"PartNumber":p["PartNumber"],"ETag":p["ETag"]} for p in parts]})
    except HTTPException:
        # Treat uncertain completion as complete only after checking exact bytes.
        if not verify_assembled(path,size):raise
    _,latest=current(authorization,pid,("draft","uploaded","queued","processing","completed","failed","cancelled"))
    if latest["status"]=="cancelled":
        cleanup_cancelled(latest)
        raise HTTPException(409,"O envio foi descartado.")
    if not verify_assembled(path,size):raise HTTPException(502,"O arquivo ainda não foi confirmado no bucket")
    return {"assembled":True}
