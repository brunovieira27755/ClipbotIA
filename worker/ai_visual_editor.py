"""AI Studio 4.3.2: concrete, auditable visual decisions (not a neural editor).

Preserves source speed and soundtrack. Extracts labels only from recognized speech,
and chooses hard visual cuts at grounded sentence/reaction boundaries.
No external images, model downloads, or unsafe network calls.
"""
from __future__ import annotations
import json
import math
import re
from pathlib import Path

EDIT_SCHEMA = 'visual-432-v1'


def _clean(text):
    return re.sub(r'\s+', ' ', str(text or '')).strip()


def _seconds(segment, key):
    return float(segment.get(key, 0.))


def _quote(text, limit=44):
    """Only use verbatim words from source transcription, no AI hallucination."""
    txt = _clean(text).strip(' ,;:.!')
    chunks = txt.split()
    if not chunks:
        return ''
    take = []
    for word in chunks:
        if len(' '.join(take+[word])) > limit:
            break
        take.append(word)
    return ' '.join(take).rstrip(' ,;:.!')


def plan_visual_actions(clip, segments, source_width, source_height, focus='auto'):
    """Plan sparse, justified shot changes after real phrases and contextual text.

    1x speed mandatory. No time removal or gameplay modification. Zoom only
    allowed for near-portrait sources to avoid cropping HUD or landscape gameplay.
    """
    start, end = float(clip['start']), float(clip['end'])
    if end <= start:
        raise ValueError('Intervalo inválido')
    duration = end-start
    spoken = [s for s in segments if _seconds(s,'end')>start and _seconds(s,'start')<end and _clean(s.get('text'))]
    actions=[]
    # Contextual phrase cards are literal fragments actually spoken, not new claims.
    quotes=[]
    for s in spoken:
        phrase=_clean(s.get('text'))
        a=max(0.,_seconds(s,'start')-start)
        b=min(duration,_seconds(s,'end')-start)
        if b-a<.45 or len(phrase.split())<3 or a < 1.0 or a>duration-1.5:
            continue
        score = 1 if re.search(r'[!?]|\b(não acredito|impossível|caraca|absurdo|surpresa|pior|melhor|segredo|nunca)\b',phrase,re.I) else 0
        quotes.append((score,a,b,phrase))
    quotes.sort(key=lambda x:(-x[0],x[1]))
    used=[]
    for _,a,b,phrase in quotes:
        if any(abs(a-t)<5.0 for t in used):continue
        display=_quote(phrase,38)
        if not display:continue
        # No more than two editorial labels per short clip.
        actions.append({'type':'speech_highlight','start':round(a,3),
                        'end':round(min(duration,a+min(2.2,max(1.2,b-a))),3),
                        'text':display,'reason':'frase literal do áudio transcrito'})
        used.append(a)
        if len(used)>=2:break
    # Short sentences near clip start deserve a real text treatment too.
    if not any(x['type']=='speech_highlight' for x in actions) and spoken:
        s=spoken[0]
        a=max(0.,_seconds(s,'start')-start)
        text=_quote(s.get('text',''),38)
        if text and duration-a>=1.0:
            actions.append({'type':'speech_highlight','start':round(a,3),
                            'end':round(min(duration,a+2.0),3),'text':text,
                            'reason':'frase literal do áudio transcrito'})
    # Hard visual cuts are allowed only for genuine portrait footage that can
    # tolerate a small crop; for landscape gameplay use safer static frame.
    portrait = source_height>0 and source_width/source_height<=0.78
    focus_is_gameplay = focus in ('esporte','gameplay')
    if portrait and not focus_is_gameplay:
        candidates=[]
        for s in spoken:
            t=_seconds(s,'end')-start
            text=_clean(s.get('text'))
            if t<2.0 or t>duration-2.3:continue
            score=(3 if re.search(r'[!?]$',text) else 1)+ (2 if re.search(r'\b(cara|caraca|não|nunca|absurdo|sério)\b',text,re.I) else 0)
            candidates.append((score,t,text))
        candidates.sort(key=lambda v:(-v[0],v[1]))
        chosen=[]
        for score,t,text in candidates:
            if any(abs(t-p)<5. for p in chosen):continue
            actions.append({'type':'camera_cut','start':round(t,3),
                            'end':round(min(duration-.1,t+min(2.0,duration-t-.15)),3),
                            'zoom':1.065,'reason':'reenquadramento seco após frase/reação transcrita'})
            chosen.append(t)
            if len(chosen)>=max(1,min(3,int(duration/12))):break
    return sorted(actions,key=lambda a:(a['start'],a['type']))


def validate_actions(actions, duration):
    if not isinstance(actions,list) or len(actions)>20:
        raise ValueError('Plano de direção visual inválido ou excessivo')
    clean=[]
    for action in actions:
        if not isinstance(action,dict) or action.get('type') not in ('speech_highlight','camera_cut'):
            raise ValueError('Ação visual não autorizada')
        start=float(action.get('start',-1));end=float(action.get('end',-1))
        if not math.isfinite(start) or not math.isfinite(end) or not 0<=start<end<=duration+.03:
            raise ValueError('Tempos da direção visual inválidos')
        row={'type':action['type'],'start':round(start,3),'end':round(end,3),
             'reason':_clean(action.get('reason'))[:140]}
        if row['type']=='camera_cut':
            z=float(action.get('zoom',0))
            if not 1.0<=z<=1.09:raise ValueError('Zoom excessivo ou inválido')
            row['zoom']=round(z,4)
        else:
            txt=_clean(action.get('text'))
            if not txt or len(txt)>50:raise ValueError('Destaque textual inválido')
            row['text']=txt
        clean.append(row)
    shots=sorted((a for a in clean if a['type']=='camera_cut'),key=lambda a:a['start'])
    if any(a['end']>b['start']+.01 for a,b in zip(shots,shots[1:])):
        raise ValueError('Enquadramentos sobrepostos')
    return clean


def camera_filter(base_label,actions,width,height):
    """Return FFmpeg filter parts and new label; hard (instant) cuts, 1x speed.

    Input frame must already be scaled to the target. The bottom half is not
    processed separately, and this mode is NOT used for split-screen gameplay.
    """
    cuts=sorted((a for a in actions if a['type']=='camera_cut'),key=lambda a:a['start'])
    if not cuts:return [],base_label
    # The planner uses the same restrained zoom for every cut in this version.
    z=cuts[0]['zoom'];cutw=max(2,int(width/z)//2*2);cuth=max(2,int(height/z)//2*2)
    expr='+'.join(f'between(t,{a["start"]:.3f},{a["end"]:.3f})' for a in cuts)
    return [f'{base_label}split=2[ai_base][ai_close_src]',
            f'[ai_close_src]crop={cutw}:{cuth}:(iw-ow)/2:(ih-oh)/2,'
            f'scale={width}:{height}:flags=lanczos[ai_close]',
            f"[ai_base][ai_close]overlay=0:0:enable='{expr}':shortest=1[ai_visual]"], '[ai_visual]'


def _ass_time(t):
    n=int(max(0,float(t))*100+.5);h,n=divmod(n,360000);m,n=divmod(n,6000);s,cs=divmod(n,100)
    return f'{h}:{m:02d}:{s:02d}.{cs:02d}'


def _ass_escape(text):
    return _clean(text).replace('\\','').replace('{','(').replace('}',')').replace('\n',' ')


def write_highlight_ass(actions,path,design=None):
    """Creates restrained source-grounded labels, no fabricated data."""
    highlights=[a for a in actions if a['type']=='speech_highlight']
    if not highlights:return False
    header='''[Script Info]
ScriptType: v4.00+
PlayResX: 720
PlayResY: 1280
WrapStyle: 2
ScaledBorderAndShadow: yes
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Focus,Arial,32,&H0000FFFF,&H0000FFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,3,2,0,8,80,80,340,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
'''
    # Apply the approved design accent only to added highlights.
    if design:
        color=str((design.get('palette') or {}).get('accent','#F4D35E'))
        if re.fullmatch(r'#[0-9a-fA-F]{6}',color):
            bgr='&H00'+color[5:7]+color[3:5]+color[1:3]
            header=header.replace('&H0000FFFF,&H0000FFFF',bgr+','+bgr,1)
    lines=[]
    for a in highlights:
        txt=_ass_escape(a['text'])
        # An explicit fade: subtle visual motion without speed or audio changes.
        lines.append(f'Dialogue: 0,{_ass_time(a["start"])},{_ass_time(a["end"])},Focus,,0,0,0,,{{\\fad(120,120)}}{txt}')
    Path(path).write_text(header+'\n'.join(lines)+'\n',encoding='utf-8-sig')
    return True
