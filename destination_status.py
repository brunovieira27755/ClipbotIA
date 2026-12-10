"""Offline preview only; provider outcomes aren't a public-visibility proof."""
from dataclasses import dataclass
from re import fullmatch
from urllib.parse import urlsplit,parse_qs,urlunsplit

@dataclass(frozen=True)
class Outcome:
    state:str
    native_link:str|None=None


def native_link(network,value):
    if not isinstance(value,str) or len(value)>360 or any(ord(c)<33 or ord(c)>126 for c in value):
        return None
    try:
        u=urlsplit(value)
    except ValueError:
        return None
    if u.scheme!="https" or u.fragment:
        return None
    host=u.netloc.lower()
    if network=="tiktok" and host in ("tiktok.com","www.tiktok.com"):
        ok=fullmatch(r"/@[A-Za-z0-9_.]{1,64}/video/[0-9]{8,24}/?",u.path)
    elif network=="instagram" and host in ("instagram.com","www.instagram.com"):
        ok=fullmatch(r"/(?:reel|p)/[A-Za-z0-9_-]{5,32}/?",u.path)
    elif network=="youtube" and host in ("youtube.com","www.youtube.com"):
        if u.path=="/watch":
            ids=parse_qs(u.query).get("v",[])
            if len(ids)==1 and fullmatch(r"[A-Za-z0-9_-]{11}",ids[0]):
                return "https://www.youtube.com/watch?v="+ids[0]
            return None
        ok=fullmatch(r"/shorts/[A-Za-z0-9_-]{11}/?",u.path)
    elif network=="youtube" and host=="youtu.be":
        ok=fullmatch(r"/[A-Za-z0-9_-]{11}/?",u.path)
    else:
        return None
    return urlunsplit(("https",host,u.path,"","")) if ok else None


def destination(payload,network,*,request_id,external_id):
    if not isinstance(payload,dict) or network not in ("tiktok","instagram","youtube"):
        return Outcome("unconfirmed")
    ids=[payload.get("request_id"),payload.get("external_id")]
    if (not request_id or not external_id or
        (ids[0]!=request_id and ids[1]!=external_id) or
        (ids[1] is not None and ids[1]!=external_id)):
        return Outcome("unconfirmed")
    results=payload.get("results")
    if not isinstance(results,list):
        return Outcome("unconfirmed")
    matching=[item for item in results if isinstance(item,dict) and item.get("platform")==network]
    if not matching:
        return Outcome("processing" if payload.get("status") in ("pending","queued","in_progress") else "unconfirmed")
    if len(matching)!=1:
        return Outcome("unconfirmed")
    result=matching[0]
    active=result.get("status")
    if active=="skipped" or result.get("skipped") is True:return Outcome("not_sent")
    if active in ("queued","processing","retryable") or result.get("retried_in"):return Outcome("processing")
    if result.get("success") is not True:
        return Outcome("failed_reported" if result.get("success") is False and active in ("failed",None) else "unconfirmed")
    if active=="failed":return Outcome("unconfirmed")
    post_id=result.get("platform_post_id")
    if network=="tiktok" and (result.get("fallback_to_inbox") is True or
        isinstance(post_id,str) and fullmatch(r"v_inbox_(?:file|url)~?[A-Za-z0-9_~.-]{1,110}",post_id)):
        return Outcome("needs_creator")
    link=native_link(network,result.get("post_url"))
    return Outcome("provider_link" if link else "awaiting_proof",link)
