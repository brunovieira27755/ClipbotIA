"""Single-instance Rabbit Design editorial beta worker.

Contextual transcript selection, optional GPT ranking and portrait FFmpeg export.
Requires a dedicated Railway service with RAM/CPU, ffmpeg, private Supabase key.
Deploy ONE instance until a production-safe distributed queue is implemented.
"""
import json,os,subprocess,tempfile,time,math,threading,hashlib
from contextlib import contextmanager
from datetime import datetime,timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode,quote
from urllib.request import Request,build_opener
from social_provider import NoRedirect
urlopen=build_opener(NoRedirect).open
from media_uploads import MAX_FILE_BYTES, DIRECT_MAX_BYTES, DIRECT_SOURCE, storage_objects
import private_media

SUPA=os.environ["SUPABASE_URL"].rstrip("/")
KEY=os.environ["SUPABASE_SERVICE_ROLE_KEY"]
BUCKET_IN="videos-originais"
BUCKET_OUT="videos-editados"
MAX_OUTPUT_BYTES=50*1024*1024
WORKER_ID=os.getenv("RABBIT_WORKER_ID","rabbit-editor-primary")
ACTIVE_JOB={"id":None}
_RESOLVED_CAPTION_MODES=("classic","dynamic","clean")


class EditFailure(RuntimeError):
    def __init__(self, category):
        super().__init__(category)
        self.category=category


def failure_category(err):
    return err.category if isinstance(err,EditFailure) else "processing"


def record_failure(job,err):
    return rpc("record_editorial_job_failure",{
        "p_job_id":job["id"], "p_failure":failure_category(err)
    })


def recover_jobs():
    for name in ("fail_stale_edit_jobs","repair_editorial_job_refunds","studio_expire_plans"):
        try:
            count=rpc(name,{})
            if count: print(name,count,flush=True)
        except Exception as err:
            # Recovery errors must not stop new jobs from being claimed.
            print("queue_recovery_failed",name,type(err).__name__,flush=True)


@contextmanager
def timed_stage(stage):
    started=time.monotonic()
    try:
        yield
    finally:
        print(f"editor_stage {stage} {time.monotonic()-started:.3f}s",flush=True)


def request(path,payload=None,method="GET",content_type="application/json"):
    headers={"apikey":KEY,"Authorization":"Bearer "+KEY,"Content-Type":content_type,"Accept":"application/json","Prefer":"return=representation"}
    if isinstance(payload,(dict,list)):
        data=json.dumps(payload).encode("utf-8")
    else:data=payload
    req=Request(SUPA+path,headers=headers,method=method,data=data)
    with urlopen(req,timeout=120) as response:
        raw=response.read()
        try:return json.loads(raw)
        except ValueError:return raw

def table(name,params=None,payload=None,method="GET"):
    q=("?"+urlencode(params)) if params else ""
    return request("/rest/v1/"+name+q,payload,method)

def rpc(name,payload):
    return request("/rest/v1/rpc/"+name,payload,"POST")

def _heartbeat_loop():
    """Service-role-only heartbeat; keeps availability fresh during slow encoding."""
    while True:
        try:
            payload=json.dumps({"worker_id":WORKER_ID,
                "last_seen":datetime.now(timezone.utc).isoformat(),
                "current_job_id":ACTIVE_JOB["id"]}).encode()
            req=Request(SUPA+"/rest/v1/worker_heartbeats?on_conflict=worker_id",
                data=payload,method="POST",
                headers={"apikey":KEY,"Authorization":"Bearer "+KEY,
                    "Content-Type":"application/json",
                    "Prefer":"resolution=merge-duplicates,return=minimal"})
            with urlopen(req,timeout=15) as response:response.read()
        except Exception as exc:
            print("heartbeat_failed",type(exc).__name__,flush=True)
        time.sleep(20)

def download_storage(object_path,dest,bucket=BUCKET_IN,declared_size=None,require_s3=False):
    count=0
    max_bytes=DIRECT_MAX_BYTES if require_s3 and bucket==BUCKET_IN and object_path.endswith("/"+DIRECT_SOURCE) else MAX_FILE_BYTES
    with open(dest,"wb") as fp:
        for b,key,expected in storage_objects(bucket,object_path,declared_size):
            use_s3=False
            if (require_s3 and private_media.enabled()) or private_media.legacy_read_enabled(object_path.split("/",1)[0]):
                use_s3=private_media.head(b,key) is not None
            if require_s3 and not use_s3:raise EditFailure("media")
            if use_s3:
                response_context=private_media.open_object(b,key)
            else:
                req=Request(SUPA+"/storage/v1/object/"+b+"/"+quote(key,safe="/"),
                            headers={"apikey":KEY,"Authorization":"Bearer "+KEY})
                response_context=urlopen(req,timeout=120)
            part_size=0
            with response_context as response:
                while chunk:=response.read(1024*1024):
                    part_size+=len(chunk)
                    count+=len(chunk)
                    if count>max_bytes or (expected is not None and part_size>expected):
                        raise EditFailure("media")
                    fp.write(chunk)
            if expected is not None and part_size!=expected:raise EditFailure("media")
    if count < (1024 if bucket==BUCKET_IN else 1):raise EditFailure("media")

def direct_fingerprint(path):
    combined=hashlib.sha256()
    with open(path,"rb") as fp:
        while chunk:=fp.read(6*1024*1024):combined.update(hashlib.sha256(chunk).digest())
    return combined.hexdigest()


def duration(path):
    cmd=["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",str(path)]
    try:
        text=subprocess.check_output(cmd,text=True,timeout=40,stderr=subprocess.DEVNULL).strip()
        seconds=float(text)
    except (subprocess.SubprocessError,ValueError) as err:
        raise EditFailure("media") from err
    if not math.isfinite(seconds) or seconds<=1 or seconds>8*3600:
        raise EditFailure("media")
    return seconds

def update(name,filters,fields):
    return table(name,filters,fields,"PATCH")

def process(job):
    uid=job["user_id"];jid=job["id"]
    projects=table("projects",{"select":"id,source_path,lower_media_ext,source_size_bytes,lower_size_bytes,studio_settings,music_bytes","id":"eq."+job["project_id"],"user_id":"eq."+uid})
    if len(projects)!=1:raise RuntimeError("Projeto inválido")
    source=projects[0]["source_path"]
    if not source.startswith(uid+"/"+job["project_id"]+"/"):
        raise RuntimeError("Origem fora da pasta autorizada")
    on_s3=private_media.source_is_s3(uid,job["project_id"],source)
    if on_s3 and not private_media.enabled():raise EditFailure("media")
    with tempfile.TemporaryDirectory(prefix="rabbit_") as tmp:
        source_file=Path(tmp)/"source.mp4"
        with timed_stage("download_original"):
            download_storage(source,source_file,BUCKET_IN,projects[0].get("source_size_bytes"),require_s3=on_s3)
        if source.endswith("/"+DIRECT_SOURCE):
            rows=table("projects",{"select":"source_fingerprint","id":"eq."+job["project_id"],"user_id":"eq."+uid})
            expected=rows[0].get("source_fingerprint") if len(rows)==1 else None
            if not expected or direct_fingerprint(source_file)!=expected:raise EditFailure("media")
        lower_file=None
        ext=projects[0].get("lower_media_ext")
        if ext is not None:
            if ext not in ("mp4","jpg","png","webp"):raise EditFailure("media")
            lower_file=Path(tmp)/f"bottom.{ext}"
            download_storage(f"{uid}/{job['project_id']}/{lower_file.name}",lower_file,"project-lower-media",projects[0].get("lower_size_bytes"),require_s3=on_s3)
        settings=projects[0].get("studio_settings")
        music_file=None
        if projects[0].get("music_bytes"):
            music_file=Path(tmp)/"music.mp3"
            download_storage(f"{uid}/{job['project_id']}/music.mp3",music_file,"project-soundtracks",projects[0]["music_bytes"],require_s3=on_s3)
        length=duration(source_file)
        minutes=math.ceil(length/60*100)/100
        saved_plan=None
        if settings and settings.get("review_first"):
            rows=table("studio_edit_plans",{"select":"approved,transcript","user_id":"eq."+uid,"job_id":"eq."+jid})
            saved_plan=rows[0] if rows else None
        # On approval the original reservation pays for the same job.
        try:
            if saved_plan:
                if not rpc("studio_resume_plan",{"p_job":jid}):raise EditFailure("credits")
            else:
                if os.getenv("RABBIT_INFINITEPAY_STUDIO_ENABLED") == "1":
                    funding=rpc("reserve_studio_job_funding",{"p_job_id":jid,"p_minutes":minutes})
                    if not isinstance(funding,dict) or funding.get("status")!="reserved":
                        raise EditFailure("credits")
                    if funding.get("replayed"):
                        # First-time entry only: review resume uses its own path,
                        # and an uncertain worker write is not permission to render twice.
                        raise EditFailure("processing")
                else:
                    rpc("reserve_job_minutes",{"p_job_id":jid,"p_minutes":minutes})
        except HTTPError as err:
            if err.code==400:
                try:
                    detail=json.loads(err.read(4096))
                except (ValueError,OSError):
                    detail={}
                if isinstance(detail,dict) and detail.get("message")=="insufficient minutes":
                    raise EditFailure("credits") from err
            raise
        changed=update("projects",{"id":"eq."+job["project_id"],"user_id":"eq."+uid,"status":"eq.queued"},{"status":"processing"})
        if not isinstance(changed,list) or len(changed)!=1:
            raise EditFailure("processing")
        from .editorial import transcribe, select_contextual_clips, write_srt, render_clip
        count=max(1,min(int(job.get("requested_clips") or 1),10))
        target=max(70,min(int(job.get("clip_duration_target") or 80),90))
        update("edit_jobs",{"id":"eq."+jid,"status":"eq.processing"},{"progress":15})
        if saved_plan:
            segments=saved_plan["transcript"]
        else:
            with timed_stage("transcription"):
                last_progress=15
                def report_transcription_progress(fraction):
                    nonlocal last_progress
                    progress=min(34,15+int(fraction*19))
                    if progress > last_progress:
                        update("edit_jobs",{"id":"eq."+jid,"status":"eq.processing"},{"progress":progress})
                        last_progress=progress
                segments=transcribe(source_file,os.getenv("RABBIT_WHISPER_MODEL","base"),
                                    duration=length,on_progress=report_transcription_progress)
        update("edit_jobs",{"id":"eq."+jid,"status":"eq.processing"},{"progress":35})
        if settings:
            from . import gpt_editorial_director as editorial_director, studio
            reviews=table("video_outputs",{"select":"editorial_feedback","user_id":"eq."+uid,
                          "editorial_report->>focus":"eq."+settings["focus"],
                          "editorial_report->>profile":"eq."+settings.get("profile","Principal"),"editorial_feedback":"not.is.null",
                          "order":"created_at.desc","limit":"3"})
            feedback=[r["editorial_feedback"] for r in reviews]
            settings=dict(settings)
            if settings["caption"]=="adaptive":
                approved=(saved_plan or {}).get("approved") or []
                frozen=approved[0].get("caption_resolved") if approved else None
                if (frozen in _RESOLVED_CAPTION_MODES
                        and all(clip.get("caption_resolved")==frozen for clip in approved)):
                    settings["caption"]=frozen
                else:
                    settings["caption"]=next((f["next_caption"] for f in feedback
                                               if f.get("next_caption") in _RESOLVED_CAPTION_MODES),"dynamic")
            if saved_plan and not all(
                clip.get("editorial_version")==2 for clip in (saved_plan.get("approved") or [])
            ):
                settings["legacy_review"] = True
            brief=" ".join([settings["instruction"],settings["focus"]])
            if saved_plan:
                selected=saved_plan["approved"]
                director=selected[0]["director"]
            else:
                trial = False
                if settings.get("keep_whole"):
                    if not 70<=length<=90:raise EditFailure("whole_duration")
                    selected=studio.whole_clip(segments,length)
                else:
                    trial = editorial_director.continuous_layout_enabled(settings)
                    alternatives = [] if trial else None
                    try:
                        selected=select_contextual_clips(
                            segments,length,count,target,brief=brief,
                            **({"continuous_alternatives":alternatives} if alternatives is not None else {}),
                        )
                    except RuntimeError as err:
                        raise EditFailure("dialogue") from err
                if trial:
                    with timed_stage("editorial_direction_v2"):
                        current = {"clips":selected,"segments":segments,"instruction":brief}
                        if editorial_director.enabled():
                            plan = editorial_director.apply_continuous_to_plan(current,alternatives or [],length)
                        else:
                            plan = editorial_director.apply_local_direction(current,alternatives or [],length)
                    selected = plan["clips"]
                    director = plan.get("gpt_editorial",{}).get("status","local")
                else:
                    selected,director=studio.direct(selected,segments,settings,feedback)
                if settings.get("review_first"):
                    candidates=[{k:v for k,v in clip.items() if k in ("start","end","text","reason","gpt_editorial_note")}
                                | {"director":director} for clip in selected]
                    if trial:
                        # Stored intact by hold and approval. Manual trim removes
                        # stale editorial notes, but must preserve caption mode.
                        for candidate in candidates:
                            candidate["caption_resolved"] = settings["caption"]
                            candidate["editorial_version"] = 2
                    transcript=[s for s in segments if any(s["end"]>c["start"] and s["start"]<c["end"] for c in selected)]
                    rpc("studio_hold_for_review",{"p_job":jid,"p_candidates":candidates,"p_segments":transcript})
                    return
            research=studio.research_sources(settings,segments,Path(tmp)/"research")
            meta=studio.probe_source(source_file)
        else:
            selected=select_contextual_clips(segments,length,count,target,use_gpt=True)
        outputs=[]
        for i,clip in enumerate(selected):
            out=Path(tmp)/f"cut_{i+1}.mp4"
            srt=Path(tmp)/f"cut_{i+1}.srt"
            report={}
            with timed_stage("render_clip"):
                if settings:
                    clip_director = ("manual" if clip.get("manual_range") and clip.get("caption_resolved")
                                     else director)
                    report["report"]=studio.render(source_file,lower_file,music_file,out,clip,segments,settings,meta,clip_director,research)
                else:
                    write_srt(segments,clip["start"],clip["end"],srt)
                    render_clip(source_file,out,clip,srt,lower_file)
            path=f"{uid}/{job['project_id']}/{jid}/cut_{i+1}.mp4"
            if out.stat().st_size > MAX_OUTPUT_BYTES:
                raise EditFailure("limit")
            if on_s3:
                with out.open("rb") as body:
                    private_media.put_new(BUCKET_OUT,path,body,out.stat().st_size,"video/mp4")
            else:
                request("/storage/v1/object/"+BUCKET_OUT+"/"+quote(path,safe="/"),out.read_bytes(),"POST","video/mp4")
            out.unlink()  # A successful private upload no longer needs local disk space.
            outputs.append({"storage_path":path,"duration_seconds":round(clip["end"]-clip["start"],3),**report})
            update("edit_jobs",{"id":"eq."+jid,"status":"eq.processing"},{"progress":int(40+55*(i+1)/len(selected))})
        result=rpc("complete_editorial_job",{"p_job_id":jid,"p_outputs":outputs})
        if not isinstance(result,dict) or result.get("status")!="completed":
            raise EditFailure("processing")
        print("completed",jid,flush=True)

def loop():
    from .publication import poll
    threading.Thread(target=poll,args=(rpc,request,update,SUPA),daemon=True).start()
    from . import gpt_editorial_director as editorial_director
    print("Rabbit beta worker: Whisper/context and optional GPT, single-instance",flush=True)
    print("rabbit_editorial_ready continuous_v2=%s remote_director=%s" %
          (editorial_director.continuous_trial_enabled(), editorial_director.enabled()),flush=True)
    threading.Thread(target=_heartbeat_loop,daemon=True).start()
    last_recovery=0
    while True:
        job=None
        try:
            if time.monotonic()-last_recovery>600:
                try:
                    recover_jobs()
                finally:
                    last_recovery=time.monotonic()
            job=rpc("claim_next_edit_job",{})
            if job:
                ACTIVE_JOB["id"]=job["id"]
                process(job)
            else:time.sleep(8)
        except Exception as err:
            print("failed",job["id"] if job else "poll",type(err).__name__,failure_category(err),flush=True)
            if job:
                try:
                    record_failure(job,err)
                except Exception as e:
                    print("job_failure_recording_failed",job["id"],type(e).__name__,flush=True)
            time.sleep(8)
        finally:
            ACTIVE_JOB["id"]=None

if __name__=="__main__":loop()
