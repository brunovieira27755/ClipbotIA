"""Cloud adapter for the ClipBot desktop editorial tools."""
import hashlib
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from . import ai_visual_editor as visual
from . import clean_framing, editorial_audio, gpt_editorial_director, webcam_detector
from .captions import corrected_speech, context_in_cut, portrait_cues, transcription_review_times, write_portrait_caption_ass
from .editorial import face_positions, pane_filter, validate_rendered_clip, write_camera, write_srt
from .quality import probe_source
from .framing import guarded_podcast_crop_factor, podcast_crop_factor
from .research import ResearchEngine
from .titles import FALLBACK_TITLE, clean_title, complete_quotes, make_title_ass, quote_passages, rank_title_quotes
from .professional_audit import audit_clip, audit_rendered_frames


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
    result = ResearchEngine(folder).research(settings["instruction"], segments, max_queries=1)
    links = [{"title": r["title"], "url": r["url"], "source": "Wikipédia"} for r in result["facts"]]
    links.extend({"title": r["title"], "url": r["page_url"], "source": "Wikimedia Commons",
                  "license": r.get("license","")} for r in result["images"])
    return {"links": links, "queries": result["queries"], "available": bool(links)}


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


def soundtrack_window(options, length):
    """Bound optional controls read from project JSON, then resolve clip-relative timings."""
    options = options or {}
    start = options.get("start_seconds", 0)
    end = options.get("end_seconds")
    volume = options.get("volume_percent", 12)
    fade_in = options.get("fade_in_seconds", 0)
    fade_out = options.get("fade_out_seconds", 0)
    checks = [(start,0,89), (volume,0,50), (fade_in,0,5), (fade_out,0,5)]
    if end is not None:
        checks.append((end,1,90))
    if (any(type(v) is not int or not lo<=v<=hi for v,lo,hi in checks)
        or (end is not None and end<=start)):
        raise ValueError("Ajustes de trilha inválidos.")
    stop = min(length,end) if end is not None else length
    if stop<=start or not volume:
        return None
    return {"start_seconds":start,"end_seconds":stop,"volume_percent":volume,
            "fade_in_seconds":min(fade_in,(stop-start)/2),
            "fade_out_seconds":min(fade_out,(stop-start)/2),
            "legacy_shape":start==0 and end is None and not fade_in and not fade_out}


def soundtrack_filter(input_index, window):
    gain=window["volume_percent"]/100
    if window["legacy_shape"]:
        # Keep the original full-length mix when no timing or fade is requested.
        return f"[{input_index}:a:0]volume={gain:.2f}[bed]"
    start=window["start_seconds"]
    duration=window["end_seconds"]-start
    filters=[f"atrim=duration={duration:.6f}","asetpts=PTS-STARTPTS",f"volume={gain:.2f}"]
    if window["fade_in_seconds"]:
        filters.append(f"afade=t=in:st=0:d={window['fade_in_seconds']:.6f}")
    if window["fade_out_seconds"]:
        fade=window["fade_out_seconds"]
        filters.append(f"afade=t=out:st={duration-fade:.6f}:d={fade:.6f}")
    if start:
        filters.append(f"adelay={start*1000}:all=1")
    return f"[{input_index}:a:0]"+",".join(filters)+"[bed]"


def render(source, lower, music, dest, clip, segments, settings, meta, director, research):
    start, end = clip["start"], clip["end"]
    length = end-start
    fps = meta["fps_ratio"] if 1 <= meta["fps"] <= 60 else "60" if meta["fps"] > 60 else "30"
    layout = settings["layout"]
    warnings = []
    editorial_v2 = gpt_editorial_director.continuous_layout_enabled(settings) and not settings.get("legacy_review")
    soundtrack = soundtrack_window(settings.get("soundtrack"),length) if music else None
    if music and not soundtrack and (settings.get("soundtrack") or {}).get("volume_percent",12):
        warnings.append("O início da trilha ficou fora deste corte.")
    webcam = None
    if layout == "gameplay":
        try:
            webcam = webcam_plan(source,meta,settings,clip)
            warnings.extend(webcam["quality_warnings"])
        except webcam_detector.WebcamReviewRequired:
            layout = "screen"
            warnings.append("Webcam incerta. A gravação inteira foi preservada. Para separá-la, indique o canto da webcam em um novo projeto.")
    if layout == "duo" and meta["display_width"] <= meta["display_height"]:
        layout = "screen"
        warnings.append("Para mostrar duas pessoas lado a lado, use uma fonte horizontal. Mantivemos a imagem inteira.")
    broll = layout=="broll" and lower is not None
    height = 864 if (lower and not broll) or webcam else 1920
    actions = []
    in_cut = list(context_in_cut(segments,start,end))
    if editorial_v2 and settings["caption"] != "clean":
        review_times = transcription_review_times(in_cut, start, end)
        if review_times:
            stamps = ", ".join(f"{seconds // 60}:{seconds % 60:02d}" for seconds in review_times)
            warnings.append("Confira a transcrição nos pontos de baixa confiança: " + stamps + ".")
    fixed_camera = layout == "solo" and settings.get("fixed_camera") is True
    if editorial_v2:
        dynamic = settings["caption"] == "dynamic"
        camera = layout == "solo" and not lower and not fixed_camera
        if dynamic or camera:
            actions = visual.validate_actions(visual.plan_visual_actions(
                clip,segments,meta["display_width"],meta["display_height"],settings["focus"],
                highlights=dynamic,camera=camera),length)
    elif settings["caption"] == "dynamic":
        actions = visual.validate_actions(visual.plan_visual_actions(clip,segments,meta["display_width"],
                                          meta["display_height"],settings["focus"]),length)
    graph = []
    passage = [s["text"] for s in in_cut]
    manual_title = clean_title(settings.get("manual_title", ""))
    automatic_title = rank_title_quotes(quote for _,_,text in quote_passages(segments,start,end)
                                        for quote in complete_quotes(text))
    title = manual_title or automatic_title or (FALLBACK_TITLE if passage else "Corte")
    show_opening_title = bool(manual_title or (settings.get("opening_title") and automatic_title))
    if layout in ("solo","duo") and not lower:
        # A close interview edit has one transcript layer, not a second
        # oversized quote competing with the speaker and opening title.
        actions = [a for a in actions if a["type"] != "speech_highlight"]
    elif show_opening_title:
        actions = [a for a in actions if a["type"] != "speech_highlight" or a["start"] >= 3]
    if fixed_camera:
        actions = [action for action in actions if action.get("type") != "camera_cut"]
    export_profile = "compact" if settings.get("export_profile") == "compact" else "standard"
    crf,maxrate,bufsize = ("23","2400k","4800k") if export_profile == "compact" else ("19","3800k","7600k")
    audit = None if editorial_v2 else audit_clip({**clip,"ai_edit_actions":actions},in_cut)
    scale = 1.
    tracking = None
    with TemporaryDirectory(prefix="rabbit_studio_") as tmp:
        folder = Path(tmp)
        cmd = ["ffmpeg","-v","error","-nostdin","-y","-ss",str(start),"-threads","2","-f","mov","-i",str(source.resolve())]
        if layout == "duo":
            # One fixed wide shot, left participant above right. Preserve both
            # halves without cropping faces or playing a second audio stream.
            graph.append("[0:V:0]setpts=PTS-STARTPTS,fps="+fps+",split=2[left][right]")
            for side, x in (("left","0"),("right","iw-ow")):
                graph.append(f"[{side}]crop=w=trunc(iw/4)*2:h=trunc(ih/2)*2:x={x}:y=0,"
                             "scale=w='max(2,trunc(min(1080,960*dar)/2)*2)':"
                             "h='max(2,trunc(min(960,1080/dar)/2)*2)':flags=lanczos,setsar=1,"
                             f"pad=1080:960:(ow-iw)/2:(oh-ih)/2,format=yuv420p[{side}_pane]")
            top = "[left_pane][right_pane]vstack=shortest=1"
        elif webcam:
            graph.append("[0:V:0]split=2[cam][game]")
            top = "[cam]"+crop(webcam["webcam"])+",setpts=PTS-STARTPTS,fps="+fps+","+pane_filter(height)
            lower_plan = clean_framing.pane_plan(source,1080,1920-height,start=start,duration=length,region=webcam["gameplay"])
            graph.append("[game]"+crop(webcam["gameplay"])+"[play]")
            graph.append(clean_framing.pane_filter("[play]","bottom",1080,1920-height,fps,lower_plan))
        elif layout == "screen":
            top = "[0:V:0]setpts=PTS-STARTPTS,fps="+fps+",scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2,setsar=1"
        elif fixed_camera:
            top = "[0:V:0]setpts=PTS-STARTPTS,fps="+fps+","+pane_filter(height)
        else:
            podcast = layout == "solo" and not lower and settings["focus"] == "podcast"
            solo_v2 = editorial_v2 and layout in {"solo","broll"} and not lower
            if solo_v2:
                tracking, framing_stats = {}, []
                points=face_positions(source,start,length,folder,framing_stats=framing_stats,tracking_stats=tracking)
                output_rate = min(60.,meta["fps"]) if meta["fps"] >= 1 else 30.
                write_camera(points,length,folder/"camera.txt",fps=output_rate)
                # A second crop is unsafe against unknown pixel geometry or
                # when the face/composition is already tight.
                square_sar = meta.get("sample_aspect_ratio") in (None,"1:1","0:1","N/A")
                if podcast and square_sar and not tracking["open_intervals"]:
                    scale=guarded_podcast_crop_factor(framing_stats,meta["display_width"],meta["display_height"])
                known=sorted(x for x in framing_stats if x is not None)
                safe_effect=(len(known)>=4 and len(known)>=.80*len(framing_stats)
                             and .18<=known[len(known)//2]<=.38 and known[-1]<=.45
                             and not tracking["open_intervals"] and square_sar and scale == 1.)
                if not safe_effect:
                    actions=[a for a in actions if a["type"]!="camera_cut"]
                else:
                    for action in actions:
                        if action["type"]=="camera_cut":
                            action["reason"]="Após a frase transcrita; reação visual não confirmada"
            else:
                framing_stats = [] if podcast else None
                points = (face_positions(source,start,length,folder,framing_stats=framing_stats)
                          if podcast else face_positions(source,start,length,folder))
                write_camera(points,length,folder/"camera.txt")
                scale = podcast_crop_factor(framing_stats) if podcast else 1.
            top_proc = "setpts=PTS-STARTPTS,fps="+fps+",sendcmd=f=camera.txt,"+pane_filter(height,track=True,crop_factor=scale)
            if tracking and tracking["open_intervals"]:
                intervals=tracking["open_intervals"]
                # Limit filter-expression work for very choppy videos.
                if len(intervals)>8:
                    intervals=[(0.,length)]
                tracking["open_intervals"]=intervals
                when="+".join(f"gte(t,{a:.3f})*lt(t,{b:.3f})" for a,b in intervals)
                graph.append("[0:V:0]split=2[tracked_src][wide_src]")
                graph.append("[wide_src]setpts=PTS-STARTPTS,fps="+fps+
                             ",scale=w='max(2,trunc(min(1080,1920*dar)/2)*2)':"
                             "h='max(2,trunc(min(1920,1080/dar)/2)*2)':flags=lanczos,setsar=1,"
                             "pad=1080:1920:(ow-iw)/2:(oh-ih)/2,format=yuv420p[wide]")
                graph.append("[tracked_src]"+top_proc+"[tracked]")
                top="[tracked][wide]overlay=enable='"+when+"':shortest=1"
                warnings.append("O plano abriu onde o rosto não pôde ser seguido com segurança.")
            else:
                top="[0:V:0]"+top_proc
        if lower:
            if lower.suffix == ".mp4":
                cmd += ["-stream_loop","-1","-f","mov"]
            else:
                codec = {".jpg":"mjpeg",".png":"png",".webp":"webp"}[lower.suffix]
                cmd += ["-f","image2","-c:v",codec,"-pattern_type","none","-loop","1","-framerate",fps]
            cmd += ["-threads","2","-i",str(lower.resolve())]
            pane_height=1920 if broll else 1920-height
            lower_plan = clean_framing.pane_plan(lower,1080,pane_height,duration=length)
            graph.append(clean_framing.pane_filter("[1:V:0]","bottom",1080,pane_height,fps,lower_plan))
        graph.append(top+"[framed]")
        effects, label = visual.camera_filter("[framed]",actions if layout=="solo" else [],1080,height,
                                              guard_zoom=editorial_v2)
        graph.extend(effects)
        if broll:
            cue=next((s for s in segments if start+2<=s["start"]<end-2 and
                      any(t in s["text"].casefold() for t in settings.get("instruction","").casefold().split() if len(t)>=4)),None)
            when=min(max(0,length-2),cue["start"]-start if cue else min(5,length/3))
            until=min(length,when+4)
            graph.append(label+f"[bottom]overlay=enable='between(t,{when:.3f},{until:.3f})':shortest=1[composed]")
            label="[composed]"
            actions.append({"type":"broll","start":round(when,3),"end":round(until,3),"reason":"Mídia de apoio escolhida no projeto"})
        elif lower or webcam:
            graph.append(label+"[bottom]vstack=shortest=1[composed]")
            label = "[composed]"
        srt = folder/"captions.srt"
        if settings["caption"] == "clean":
            caption_segments = corrected_speech(in_cut, settings.get("caption_terms"))
        else:
            source_rows = segments
            if settings.get("caption_terms"):
                # Keep the same edge policy as portrait_cues, even for a manual trim.
                source_rows = corrected_speech(
                    [s for s in segments if s["start"] < end and s["end"] > start],
                    settings["caption_terms"])
            caption_segments = portrait_cues(source_rows, start, end, editorial=editorial_v2)
        write_srt(caption_segments, start,end,srt)
        filters = ["format=yuv420p"]
        if settings["caption"] != "clean" and write_portrait_caption_ass(caption_segments,start,end,folder/"captions.ass"):
            filters.append("ass=captions.ass")
        if visual.write_highlight_ass(actions,folder/"highlights.ass"):
            filters.append("ass=highlights.ass")
        if show_opening_title:
            make_title_ass(title,min(length,3),folder/"title.ass")
            filters.append("ass=title.ass")
        graph.append(label+",".join(filters)+"[video]")
        audio = "[0:a:0]asetpts=PTS-STARTPTS"
        if soundtrack:
            cmd += ["-stream_loop","-1","-f","mp3","-i",str(music.resolve())]
        if editorial_v2:
            graph.extend(editorial_audio.final_mix_graph(
                audio, soundtrack_filter(2 if lower else 1,soundtrack) if soundtrack else None,
                settings["normalize_audio"]))
        else:
            if settings["normalize_audio"]:
                audio += ",highpass=f=65,loudnorm=I=-16:TP=-1.5:LRA=11"
            if soundtrack:
                graph.extend([audio+"[voice]",soundtrack_filter(2 if lower else 1,soundtrack),
                              "[voice][bed]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.94[audio]"])
            else:
                graph.append(audio+"[audio]")
        cmd += ["-filter_complex_threads","2","-filter_complex",";".join(graph),"-map","[video]","-map","[audio]",
                "-t",str(length),"-r:v",fps,"-fps_mode:v","cfr","-c:v","libx264","-threads:v","2","-preset","veryfast","-crf",crf,
                "-maxrate",maxrate,"-bufsize",bufsize,"-pix_fmt","yuv420p","-c:a","aac","-ar","48000",
                "-b:a","192k","-movflags","+faststart",str(dest.resolve())]
        subprocess.run(cmd,cwd=folder,capture_output=True,check=True,timeout=1800)
        validate_rendered_clip(dest,length)
        mix_metrics = editorial_audio.measure_final_audio(dest) if editorial_v2 and settings["normalize_audio"] else None
        if mix_metrics and mix_metrics["true_peak_dbtp"] > -1.5:
            warnings.append("O pico da mixagem exportada ficou acima da referência de −1,5 dBTP.")
        if editorial_v2:
            # Include only the actions that reached the final composition.
            audit=audit_clip({**clip,"ai_edit_actions":actions},in_cut)
            changes=[t for a in actions if a["type"] in {"camera_cut","broll"} for t in (a["start"],a["end"])]
            if tracking:
                changes+=tracking["scene_times"]+[t for span in tracking["open_intervals"] for t in span]
                audit["framing_observations"]=tracking
            media=audit_rendered_frames(dest,length,changes)
            audit["final_frames"]=media
            if media["mostly_dark_s"]:
                warnings.append("Há quadros quase pretos nas amostras do MP4; confira se fazem parte da fonte.")
            if media["unreadable_s"]:
                warnings.append("A auditoria visual não conseguiu ler todas as amostras do MP4.")
        with dest.open("rb") as output:
            checksum=hashlib.file_digest(output,"sha256").hexdigest()
        return {"title":title,"start":start,"end":end,"reason":clip["reason"],"focus":settings["focus"],
                "profile":settings.get("profile","Principal"),"caption":settings["caption"],
                "layout":layout,"fps":fps,"export_profile":export_profile,"fixed_camera":fixed_camera,"warnings":warnings,"director":director,"notes":clip.get("gpt_editorial_note",{}),
                "transcript":" ".join(passage)[:14000],"subtitles":srt.read_text("utf-8")[:55000],
                "actions":actions,"research":research,"sha256":checksum,"audit":audit,
                **({"audio_measurement":mix_metrics} if mix_metrics else {}),
                **({"soundtrack":{k:v for k,v in soundtrack.items() if k!="legacy_shape"}} if soundtrack else {})}
