import time
from datetime import datetime,timezone,timedelta
from urllib.error import HTTPError
from urllib.parse import quote
import social_provider as provider


def deliver(job,sign):
    if job["status"] in ("sending","submitted"):
        try:
            status=provider.status(job["key"],job["id"])
            if status in ("completed","failed"):return status
            if status!="not_found":return "submitted"
        except HTTPError as err:
            if err.code!=404:raise
        if job["status"]=="submitted":return "submitted"
    profiles=provider.profiles(job["key"])
    account=next((p["accounts"].get(job["network"]) for p in profiles if p["profile"]==job["profile"]),None)
    if not account or account!=job["account"]:return "cancelled"
    response=provider.submit(job,sign(job["path"]))
    if response.get("success") is False:return "failed"
    if response.get("request_id")!=job["id"]:return "unconfirmed"
    return "submitted"


def poll(rpc,request,update,origin):
    def sign(path):
        data=request("/storage/v1/object/sign/videos-editados/"+quote(path,safe="/"),{"expiresIn":3600},"POST")
        url=data.get("signedURL") or data["signedUrl"]
        if url.startswith("/object/"):return origin+"/storage/v1"+url
        if url.startswith("/storage/v1/"):return origin+url
        if url.startswith(origin+"/storage/v1/"):return url
        raise ValueError("Link privado inválido")
    while True:
        try:
            job=rpc("studio_next_social_post",{})
            if not job:
                time.sleep(20)
                continue
            try:
                status=deliver(job,sign)
            except HTTPError as err:
                if err.code not in (400,401,403,413,422):raise
                status="failed" if job["status"]=="queued" else "unconfirmed"
            update("studio_social_posts",{"id":"eq."+job["id"],"attempts":"eq."+str(job["attempt"]),
                   "status":"in.(sending,submitted)"},{"status":status,"next_check":(datetime.now(timezone.utc)+timedelta(seconds=45)).isoformat()})
        except Exception as err:
            print("social_dispatch",type(err).__name__,flush=True)
            time.sleep(10)
