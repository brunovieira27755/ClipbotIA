"""Upload-Post transport. Never log headers, response bodies or private media URLs."""
import json
import uuid
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

NETWORKS = ("instagram","youtube","tiktok")
ORIGIN = "https://api.upload-post.com/api"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None


def call(key, endpoint, fields=None, identifier=None):
    headers={"Authorization":"Apikey "+key,"Accept":"application/json"}
    body=None
    if fields is not None:
        boundary="clipbot"+uuid.uuid4().hex
        parts=[f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n' for k,v in fields.items()]
        body=("".join(parts)+f"--{boundary}--\r\n").encode()
        headers["Content-Type"]="multipart/form-data; boundary="+boundary
        headers["Idempotency-Key"]=identifier
    with build_opener(NoRedirect).open(Request(ORIGIN+endpoint,data=body,headers=headers),timeout=25) as response:
        data=response.read(2_000_001)
    if len(data)>2_000_000:raise ValueError("Resposta extensa demais")
    return json.loads(data)


def profiles(key):
    data=call(key,"/uploadposts/users")
    result=[]
    for profile in data.get("profiles",[]):
        accounts={}
        labels={}
        for network,account in (profile.get("social_accounts") or {}).items():
            if network not in NETWORKS or not account:continue
            if isinstance(account,dict):
                labels[network]=str(account.get("handle") or account.get("display_name") or account.get("username") or "")[:140]
                account=account.get("username") or account.get("handle")
            if isinstance(account,str) and account.strip():
                accounts[network]=account.strip()[:140]
        if accounts and profile.get("username"):
            result.append({"profile":profile["username"],"accounts":accounts,"labels":labels})
    return result


def status(key,identifier):
    return status_payload(key,identifier).get("status")


def status_payload(key,identifier):
    return call(key,"/uploadposts/status?"+urlencode({"request_id":identifier}))


def submit(job,video_url):
    fields={"user":job["profile"],"platform[]":job["network"],
        "title":job["title"][:100],"video":video_url,"async_upload":"true","request_id":job["id"],
        "external_id":job["id"]}
    mode=job.get("delivery_mode","legacy")
    if (mode,job["network"])==("tiktok_inbox","tiktok"):
        fields["post_mode"]="MEDIA_UPLOAD"
        fields["tiktok_upload_to_draft"]="true"
    elif (mode,job["network"])==("youtube_private","youtube"):
        fields["privacyStatus"]="private"
    elif mode!="legacy":
        raise ValueError("Modo de teste incompatível com a rede")
    return call(job["key"],"/upload",fields,job["id"])
