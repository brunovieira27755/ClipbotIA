import os,time,re
from datetime import datetime,timezone,timedelta
from urllib.error import HTTPError
from urllib.parse import quote,urlencode
import social_provider as provider
import private_media
from destination_status import destination


PILOT_MODES={"tiktok_inbox":"tiktok","youtube_private":"youtube"}


def deliver_pilot(job,sign):
    # Never fall through to a public/direct provider request.
    if os.getenv("RABBIT_PRIVATE_SOCIAL_PILOT")!="1":
        return "cancelled" if job["status"]=="queued" else "unconfirmed"
    if PILOT_MODES.get(job.get("delivery_mode"))!=job.get("network") or not 1<=float(job.get("duration_seconds") or 0)<=60:
        return "unconfirmed"
    if job["status"] in ("sending","submitted"):
        try:
            payload=provider.status_payload(job["key"],job["id"])
        except HTTPError as err:
            if err.code==404:
                # Poll briefly when a persisted attempt count is available.
                return job["status"] if 1 <= job.get("attempt",0) < 5 else "unconfirmed"
            raise
        result=destination(payload,job["network"],request_id=job["id"],external_id=job["id"])
        if result.state=="failed_reported":return "unconfirmed"  # Some provider failures publish later.
        if result.state=="not_sent":return "failed"
        if result.state=="needs_creator" and job["delivery_mode"]=="tiktok_inbox":return "needs_creator"
        if result.state in ("provider_link","awaiting_proof"):
            if job["delivery_mode"]=="tiktok_inbox" and result.state=="provider_link":return "unconfirmed"
            # An accepted draft or private upload never claims public visibility.
            return "verify_account"
        return "submitted"
    if job["status"]!="queued":return "unconfirmed"
    profiles=provider.profiles(job["key"])
    if job.get("managed_qa") is True:
        matching=[p for p in profiles if p["profile"]==job["profile"]]
        if len(matching)!=1 or not provider.youtube_target_matches(job["key"],job["profile"],job["account"],matching[0]):
            return "cancelled"
    else:
        account=next((p["accounts"].get(job["network"]) for p in profiles if p["profile"]==job["profile"]),None)
        if not account or account!=job["account"]:return "cancelled"
    result=provider.submit(job,sign(job["path"]))
    if result.get("request_id")!=job["id"] or result.get("success") is False:return "unconfirmed"
    return "submitted"


def deliver(job,sign):
    if str(job.get("profile") or "").startswith("rabbit-qa-private-"):
        upstream=os.getenv("RABBIT_YOUTUBE_QA_PROVIDER_PROFILE","")
        if (not re.fullmatch(r"[A-Za-z0-9_@-]{1,120}",upstream) or job.get("delivery_mode") != "youtube_private" or job.get("network") != "youtube"
              or job.get("profile") != os.getenv("RABBIT_YOUTUBE_QA_PROFILE")
              or job.get("account") != os.getenv("RABBIT_YOUTUBE_QA_CHANNEL")
              or not str(job.get("path","")).startswith(os.getenv("RABBIT_YOUTUBE_QA_USER_ID","disabled") + "/")
              or not str(job.get("path","")).endswith("/rabbit-test-v1.mp4")):
            return "cancelled" if job["status"]=="queued" else "unconfirmed"
        job={**job,"profile":upstream,"managed_qa":True}
    if job.get("delivery_mode","legacy")!="legacy":
        return deliver_pilot(job,sign)
    if job["status"] in ("sending","submitted"):
        try:
            status=provider.status(job["key"],job["id"])
            if status in ("completed","failed"):return status
            if status!="not_found":return "submitted"
        except HTTPError as err:
            if err.code!=404:raise
        # A missing status can be eventual consistency after the provider
        # accepted the upload. Recheck the same ID until the queue's limit.
        return "submitted" if job["status"]=="submitted" else "sending"
    if job["status"]!="queued":return "unconfirmed"
    profiles=provider.profiles(job["key"])
    account=next((p["accounts"].get(job["network"]) for p in profiles if p["profile"]==job["profile"]),None)
    if not account or account!=job["account"]:return "cancelled"
    response=provider.submit(job,sign(job["path"]))
    if response.get("success") is False:return "failed"
    if response.get("request_id")!=job["id"]:return "unconfirmed"
    return "submitted"


def poll(rpc,request,update,origin):
    def sign(path):
        if private_media.enabled():
            owner,pid,_=private_media.output_identity(path)
            projects=request("/rest/v1/projects?"+urlencode({"select":"source_path","id":"eq."+pid,"user_id":"eq."+owner}))
            if len(projects)!=1:raise ValueError("Projeto privado inválido")
            if private_media.output_on_s3(path,projects[0].get("source_path")):
                return private_media.signed_download("videos-editados",path,3600)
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
            # Ordinary processing still checks quickly. Bound repeated reads
            # during a provider outage (the database also enforces a deadline).
            delay = min(300, 45 * 2**min(3, max(0, (int(job["attempt"])-1)//4)))
            update("studio_social_posts",{"id":"eq."+job["id"],"attempts":"eq."+str(job["attempt"]),
                   "status":"in.(sending,submitted)"},{"status":status,"next_check":(datetime.now(timezone.utc)+timedelta(seconds=delay)).isoformat()})
        except Exception as err:
            print("social_dispatch",type(err).__name__,flush=True)
            time.sleep(10)
