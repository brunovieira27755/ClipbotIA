"""Verificações editoriais explicáveis para AI Studio; não altera mídia nem inventa contexto."""
from __future__ import annotations
import math
import re
import subprocess
import unicodedata

VERSION = 'professional-audit-439-v1'

def _norm(text):
    s=unicodedata.normalize('NFKD',str(text or '').casefold())
    return re.sub(r'\s+', ' ', ''.join(c for c in s if not unicodedata.combining(c) and c.isalnum() or c.isspace())).strip()

def _num(v, default=-1.):
    try:
        x=float(v)
        return x if math.isfinite(x) else default
    except (ValueError, TypeError):return default

def audit_clip(clip, transcript):
    """Independent review: speech context, unsupported overlays and long pauses.

    Advisory-only: silence and paragraph endings cannot be reliably inferred from
    segment-level timestamps alone, so findings are never called definitive.
    """
    start,end=_num(clip.get('start')),_num(clip.get('end'))
    if start<0 or end<=start:raise ValueError('Corte com tempo inválido')
    duration=end-start
    spoken=[]
    for s in transcript if isinstance(transcript,list) else []:
        if not isinstance(s,dict):continue
        a,b=_num(s.get('start')),_num(s.get('end'))
        if a>=0 and b>a and b>start and a<end and str(s.get('text') or '').strip():
            spoken.append((a,b,str(s['text'])))
    spoken.sort(key=lambda x:x[0])
    issues=[];stats={'duration_s':round(duration,2),'segment_count':len(spoken),'speech_gap_max_s':0.,'speech_coverage_estimate':0.}
    if not spoken:
        issues.append({'severity':'critical','code':'no_transcript','detail':'Não há fala transcrita neste intervalo'})
    else:
        intervals=[]
        for a,b,_ in spoken:intervals.append((max(start,a),min(end,b)))
        merged=[]
        for a,b in intervals:
            if not merged or a>merged[-1][1]:merged.append([a,b])
            else:merged[-1][1]=max(merged[-1][1],b)
        coverage=sum(b-a for a,b in merged)/duration
        gaps=[max(0,spoken[0][0]-start),max(0,end-spoken[-1][1])]
        gaps.extend(max(0,spoken[i+1][0]-spoken[i][1]) for i in range(len(spoken)-1))
        stats['speech_coverage_estimate']=round(min(1.,coverage),3)
        stats['speech_gap_max_s']=round(max(gaps),2)
        if max(gaps)>8:
            issues.append({'severity':'review','code':'long_transcript_gap','detail':'Intervalo longo sem fala identificada; pode ser gameplay ou silêncio intencional'})
        if spoken[0][0]<start-.35:
            issues.append({'severity':'review','code':'mid_sentence_start','detail':'O começo do corte invade um segmento de transcrição'})
        if spoken[-1][1]>end+.35:
            issues.append({'severity':'review','code':'mid_sentence_end','detail':'O final corta um segmento de transcrição'})
        last=spoken[-1][2].strip()
        if last.endswith('?') or re.search(r'\b(?:mas|porque|pois|então|que|se|quando|para)\W*$',_norm(last)):
            issues.append({'severity':'review','code':'open_ending','detail':'O desfecho pode estar incompleto'})
    actions=clip.get('ai_edit_actions') or []
    # A customer may explicitly choose an export without additional overlays.
    transcript_text=_norm(' '.join(t for _,_,t in spoken))
    for i,action in enumerate(actions):
        if not isinstance(action,dict):
            issues.append({'severity':'critical','code':'bad_action','detail':f'Ação {i+1} inválida'});continue
        if action.get('type')=='speech_highlight':
            caption=_norm(action.get('text',''))
            # Avoid arbitrary text labels unrelated to actual speech.
            if caption and caption not in transcript_text and not any(caption in _norm(t) for _,_,t in spoken):
                issues.append({'severity':'review','code':'unverified_highlight','detail':f'Texto de destaque {i+1} não corresponde literalmente à transcrição'})
        if action.get('type')=='camera_cut' and _num(action.get('zoom'),0)>1.09:
            issues.append({'severity':'critical','code':'overzoom','detail':'Zoom superior ao limite editorial'})
    grade=max(0,100-35*sum(x['severity']=='critical' for x in issues)-10*sum(x['severity']=='review' for x in issues))
    return {'score':grade,'issues':issues,'stats':stats,'pass_to_render':not any(x['severity']=='critical' for x in issues)}

def audit_plan(plan):
    rows=[audit_clip(c,plan.get('segments',[])) for c in plan.get('clips',[])]
    return {'version':VERSION,'clips':rows,'ready':bool(rows) and all(c['pass_to_render'] for c in rows),
            'score_mean':round(sum(c['score'] for c in rows)/len(rows),1) if rows else 0,
            'disclaimer':'Auditoria semântica aproximada: timestamps de fala não comprovam acontecimentos visuais ou qualidade de montagem.'}


def audit_rendered_frames(path, duration, change_times=()):
    """Bounded final composition check; dark imagery can be source-intentional."""
    # Core cadence plus positions distributed across the actual change list.
    # Limit subprocess work on very frenetic sources; this is not full decoding.
    last = max(0., duration - .25)
    changes = sorted({min(last, t) for value in change_times if 0 <= (t := _num(value)) <= duration})
    if len(changes) > 6:
        changes = [changes[round(i * (len(changes) - 1) / 5)] for i in range(6)]
    offsets = sorted({round(x, 3) for x in [0., min(last, duration/2), last, *changes]})
    dark, unreadable = [], []
    for offset in offsets:
        try:
            result = subprocess.run([
                "ffmpeg", "-v", "error", "-nostdin", "-ss", f"{offset:.3f}",
                "-threads", "2", "-i", str(path), "-map", "0:V:0",
                "-vf", "scale=48:86,format=gray", "-frames:v", "1",
                "-threads:v", "1", "-f", "rawvideo", "pipe:1",
            ], check=True, capture_output=True, timeout=4)
            pixels = result.stdout
            if len(pixels) != 48*86:
                unreadable.append(offset)
            elif sum(px <= 14 for px in pixels) >= .98 * len(pixels):
                dark.append(offset)
        except (OSError, subprocess.SubprocessError):
            unreadable.append(offset)
    return {"sample_times_s":offsets,"mostly_dark_s":dark,"unreadable_s":unreadable,
            "disclaimer":"Amostras do MP4 final; quadros escuros podem pertencer ao original."}
