"""Cloud adapter for the ClipBot desktop editorial tools."""
import hashlib
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from . import ai_visual_editor as visual
from . import clean_framing, gpt_editorial_director, webcam_detector
from .editorial import pane_filter, validate_rendered_clip
from .framing import face_positions, smart_face_filter
from .captions import caption_cues, write_caption_ass, write_caption_srt
from .quality import probe_source
from .research import ResearchEngine, matching_cues, local_topics
from .titles import generate_title,make_title_ass
from .professional_audit import audit_clip


def whole_clip(segments,length):
    if not 70<=length<=90:
        raise ValueError("O modo de corte pronto aceita originais de 70 a 90 segundos.")
    return [{"start":0,"end":round(length,3),"reason":"Intervalo integral escolhido no projeto",
             "text":" ".join(s["text"] for s in segments)[:2200]}]


def direct(clips, segments, settings, feedback):
    for clip in clips:
        clip["editorial_learning_context"] = {"examples": feedback}
    plan = {"clips": clips, "segments": segments, "instruction": settings["instruction"]}
    gpt_editorial_director.apply_to_plan(plan)
    status = plan.get("gpt_editorial", {}).get("status", "local")
    return plan["clips"], status


def research_sources(settings, segments, folder):
    if not settings.get("research"):
        return {}
    result = ResearchEngine(folder).research(topic=settings.get("research_topic",""), segments=segments)
    links = [{"title": r["title"], "url": r["url"], "source": "Wikipédia"} for r in result["facts"]]
    links.extend({"title": r["title"], "url": r["page_url"], "source": "Wikimedia Commons",
                  "license": r.get("license",""), "author":r.get("author",""),
                  "usage":r.get("usage","suggestion")} for r in result["assets"] if r["page_url"])
    return {"links": links, "queries": result["queries"], "available": bool(links),
            "cues":result["cues"],"assets":result["assets"],"warnings":result.get("warnings",[])}


def support_window(clip, segments, expression):
    start,end=clip["start"],clip["end"]
    for cue in matching_cues(segments,expression):
        if not start<=cue["start"]<cue["end"]<=end:
            continue
        when=cue["start"]-start
        until=min(end-start,when+4,max(when+2,cue["end"]-start+.45))
        if until-when>=1:
            return {"type":"broll","start":round(when,3),"end":round(until,3),
                    "source_start":cue["start"],"source_end":cue["end"],"passage":cue["text"],
                    "timing":cue.get("timing","segment"),
                    "reason":"Mídia enviada pelo usuário, inserida na fala indicada",
                    "source":"upload do projeto","source_url":None,"license":"não verificada"}
    return None


def webcam_plan(source, meta, settings, clip):
    position = settings.get("webcam", "auto")
    roi = None
    if position != "auto":
        w, h = meta["display_width"], meta["display_height"]
        cw, ch = max(64,int(w*.32)//2*2), max(64,int(h*.35)//2*2)
        roi = [0 if position.endswith("l") else (w-cw)//2*2,
               0 if position.startswith("t") else (h-ch)//2*2, cw, ch]
    return webcam_detector.detect_webcam(source, start=clip["start"], seconds=min(18,clip["end"]-clip["start"]),
                                        manual_region=roi, top_ratio=.45)


def crop(region):
    return webcam_detector.Rect(**region).as_crop()


def render(source, lower, music, dest, clip, segments, settings, meta, director, research):
    start, end = clip["start"], clip["end"]
    length = end-start
    if research.get("cues"):
        research={**research,"cues":[c for c in research["cues"] if start<=c["start"]<c["end"]<=end]}
    if settings.get("research"):
        research={**research,"local_topics":local_topics(segments,start,end)}
    fps = meta["fps_ratio"] if 1 <= meta["fps"] <= 60 else "60" if meta["fps"] > 60 else "30"
    layout = settings["layout"]
    warnings = []
    webcam = None
    if layout == "gameplay":
        try:
            webcam = webcam_plan(source,meta,settings,clip)
            warnings.extend(webcam["quality_warnings"])
        except webcam_detector.WebcamReviewRequired:
            layout = "screen"
            warnings.append("Webcam incerta. A gravação inteira foi preservada. Para separá-la, indique o canto da webcam em um novo projeto.")
    support = None
    if layout=="broll":
        if lower is not None and settings.get("broll_rights_confirmed") is True:
            support = support_window(clip,segments,settings.get("broll_cue",""))
            if support:
                support.update(source_url=settings.get("broll_source_url") or None,
                               license=settings.get("broll_license") or "uso autorizado pelo remetente",
                               credit=settings.get("broll_credit") or None,
                               rights="declarados pelo remetente; não verificados pelo Rabbit")
        if support is None:
            if lower is not None and settings.get("broll_rights_confirmed") is not True:
                warnings.append("O direito de uso da mídia de apoio não foi confirmado. O original foi mantido.")
            elif lower is not None:
                warnings.append("A fala indicada não foi localizada neste corte. O vídeo original foi mantido.")
            else:
                warnings.append("A mídia de apoio não estava disponível. O vídeo original foi mantido.")
            lower = None
    broll = support is not None
    height = 864 if (lower and not broll) or webcam else 1920
    actions = []
    if settings["caption"] == "dynamic":
        actions = visual.validate_actions(visual.plan_visual_actions(clip,segments,meta["display_width"],
                                          meta["display_height"],settings["focus"]),length)
    # Caption emphasis lives in a single subtitle track, not a second overlay.
    actions = [a for a in actions if a["type"] != "speech_highlight"]
    graph = []
    passage = [s["text"] for s in segments if s["end"]>start and s["start"]<end]
    title = generate_title(" ".join(passage)) or "Corte"
    with TemporaryDirectory(prefix="rabbit_studio_") as tmp:
        folder = Path(tmp)
        cmd = ["ffmpeg","-v","error","-nostdin","-y","-ss",str(start),"-threads","2","-f","mov","-i",str(source.resolve())]
        if webcam:
            graph.append("[0:V:0]split=2[cam][game]")
            top = "[cam]"+crop(webcam["webcam"])+",setpts=PTS-STARTPTS,fps="+fps+","+pane_filter(height)
            lower_plan = clean_framing.pane_plan(source,1080,1920-height,start=start,duration=length,region=webcam["gameplay"])
            graph.append("[game]"+crop(webcam["gameplay"])+"[play]")
            graph.append(clean_framing.pane_filter("[play]","bottom",1080,1920-height,fps,lower_plan))
        elif layout == "screen":
            top = "[0:V:0]setpts=PTS-STARTPTS,fps="+fps+",scale=1080:1920:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos,pad=1080:1920:(ow-iw)/2:(oh-ih)/2:color=0x111827,setsar=1"
        else:
            camera = smart_face_filter(face_positions(source,start,length,folder), height, fps)
            top = "[0:V:0]setpts=PTS-STARTPTS,fps="+fps+","+camera
            # The Smart Face path already controls movement and follows the source
            # camera cuts. Do not layer abrupt synthetic punch-ins on top.
            actions = [action for action in actions if action["type"] != "camera_cut"]
        if lower:
            if lower.suffix == ".mp4":
                cmd += ["-stream_loop","-1","-f","mov"]
            else:
                codec = {".jpg":"mjpeg",".png":"png",".webp":"webp"}[lower.suffix]
                cmd += ["-f","image2","-c:v",codec,"-pattern_type","none","-loop","1","-framerate",fps]
            cmd += ["-threads","2","-i",str(lower.resolve())]
            pane_height=1920 if broll else 1920-height
            try:
                lower_plan = clean_framing.pane_plan(lower,1080,pane_height,duration=length,
                                                     mode="seguro" if broll else "equilibrado")
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
                if not broll:
                    raise
                result=render(source,None,music,dest,clip,segments,settings,meta,director,research)
                result["warnings"]=["Não foi possível abrir a mídia de apoio."]+result["warnings"]
                return result
            graph.append(clean_framing.pane_filter("[1:V:0]","bottom",1080,pane_height,fps,lower_plan))
        graph.append(top+"[framed]")
        effects, label = visual.camera_filter("[framed]",actions if layout=="solo" else [],1080,height)
        graph.extend(effects)
        if broll:
            when,until=support["start"],support["end"]
            graph.append(f"[bottom]trim=duration={until-when:.3f},setpts=PTS-STARTPTS+{when:.3f}/TB[insert]")
            graph.append(label+f"[insert]overlay=enable='gte(t,{when:.3f})*lt(t,{until:.3f})':eof_action=pass:repeatlast=0[composed]")
            label="[composed]"
            actions.append(support)
        elif lower or webcam:
            graph.append(label+"[bottom]vstack=shortest=1[composed]")
            label = "[composed]"
        audit=audit_clip({**clip,"ai_edit_actions":actions},segments)
        srt = folder/"captions.srt"
        cues = caption_cues(segments, start, end)
        write_caption_srt(cues, srt)
        filters = ["format=yuv420p"]
        if (settings["caption"] != "clean" and
                write_caption_ass(cues, folder/"captions.ass", dynamic=settings["caption"] == "dynamic")):
            filters.append("ass=captions.ass")
        if settings.get("opening_title") and passage:
            make_title_ass(title,min(length,3),folder/"title.ass")
            filters.append("ass=title.ass")
        graph.append(label+",".join(filters)+"[video]")
        audio = "[0:a:0]asetpts=PTS-STARTPTS"
        if settings["normalize_audio"]:
            audio += ",highpass=f=65,loudnorm=I=-16:TP=-1.5:LRA=11"
        if music:
            cmd += ["-stream_loop","-1","-f","mp3","-i",str(music.resolve())]
            graph.extend([audio+"[voice]",f"[{2 if lower else 1}:a:0]volume=0.12[bed]",
                          "[voice][bed]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.94[audio]"])
        else:
            graph.append(audio+"[audio]")
        (folder/"graph.ffmpeg").write_text(";".join(graph), encoding="utf-8")
        cmd += ["-filter_complex_threads","2","-filter_complex_script","graph.ffmpeg","-map","[video]","-map","[audio]",
                "-t",str(length),"-r:v",fps,"-fps_mode:v","cfr","-c:v","libx264","-threads:v","2","-preset","veryfast","-crf","19",
                "-maxrate","3800k","-bufsize","7600k","-pix_fmt","yuv420p","-c:a","aac","-ar","48000",
                "-b:a","192k","-movflags","+faststart",str(dest.resolve())]
        try:
            subprocess.run(cmd,cwd=folder,capture_output=True,check=True,timeout=1800)
            validate_rendered_clip(dest,length)
        except (subprocess.CalledProcessError, ValueError, RuntimeError):
            if not broll:
                raise
            dest.unlink(missing_ok=True)
            result=render(source,None,music,dest,clip,segments,settings,meta,director,research)
            result["warnings"]=["Falha na mídia de apoio durante a exportação."]+result["warnings"]
            return result
        with dest.open("rb") as output:
            checksum=hashlib.file_digest(output,"sha256").hexdigest()
        return {"title":title,"start":start,"end":end,"reason":clip["reason"],"focus":settings["focus"],
                "profile":settings.get("profile","Principal"),"caption":settings["caption"],
                "layout":layout,"fps":fps,"warnings":warnings,"director":director,"notes":clip.get("gpt_editorial_note",{}),
                "transcript":" ".join(passage)[:14000],"subtitles":srt.read_text("utf-8")[:55000],
                "actions":actions,"research":research,"sha256":checksum,"audit":audit}
