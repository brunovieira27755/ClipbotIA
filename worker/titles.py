"""Títulos curtos e fiéis às falas, sem APIs pagas.

A palavra 'IA' aqui não indica que treinamos um modelo para títulos:
os títulos são produzidos por uma seleção heurística de frases transcritas.
"""
from __future__ import annotations

import re
from pathlib import Path

MAX_TITLE = 62
HIGHLIGHT = {"nunca", "ninguém", "segredo", "verdade", "erro", "mudou", "impossível", "descobri", "inacreditável", "jamais", "porquê", "surpreendeu", "consegui", "perdi", "ganhou", "melhor", "pior", "perigo", "absurdo"}
FILLER = ("tipo assim", "tá ligado", "entendeu", "né", "é isso", "então", "olha só", "cara", "mano")


def clean_title(text: str, max_chars: int = MAX_TITLE) -> str:
    """Limpa formatação e mantém texto curto, legível e com no máximo duas linhas."""
    t = re.sub(r'\s+', ' ', str(text or '')).strip().strip(' ".:;,-–—')
    t = re.sub(r'[{}\\<>\[\]]', '', t)
    t = re.sub(r'\s+([!?.,])', r'\1', t)
    if len(t) > max_chars:
        words = t.split()
        out = []
        for word in words:
            if len(' '.join(out + [word])) > max_chars - 1: break
            out.append(word)
        t = ' '.join(out).rstrip(',:;–—') if out else t[:max_chars-1]
        if t and t[-1] not in '!?.': t += '…'
    return t.upper()


def generate_title(transcript: str, category: str = 'neutro') -> str:
    """Seleciona uma frase real do áudio, sem inventar notícia/afirmação.

    Não promete viralidade; o usuário pode substituir o título manualmente.
    """
    text = re.sub(r'\s+', ' ', str(transcript or '')).strip()
    if not text: return ''
    candidates = re.split(r'(?<=[.!?])\s+|(?<=;)\s+', text)
    candidates += [text]
    scored = []
    for idx, raw in enumerate(candidates):
        c = raw.strip(' "\'–—')
        low = c.lower()
        for f in FILLER:
            if low.startswith(f + ' '):
                c = c[len(f):].lstrip(' ,.-');low=c.lower()
        words = re.findall(r'\b[\wÀ-ÿ-]+\b',c)
        if len(words) < 4: continue
        short = clean_title(c,MAX_TITLE)
        wlow = [w.lower() for w in words]
        score = min(8, len(set(wlow) & HIGHLIGHT)*3)
        score += 3 if '?' in c else 0
        score += 2 if '!' in c else 0
        score += 2 if 6<=len(words)<=13 else 0
        score += 1 if len(c)<=MAX_TITLE else 0
        score += 1.5 if idx < 3 else 0
        # Frase truncada tem menor qualidade como chamada.
        score -= 3 if len(c)>MAX_TITLE else 0
        scored.append((score, -idx, short))
    if not scored:
        return clean_title(text)
    return max(scored)[2]


def _ass_time(seconds: float) -> str:
    n = int(max(0.0, seconds)*100 + .5)
    hh, rem = divmod(n, 360000)
    mm, rem = divmod(rem, 6000)
    ss, cc = divmod(rem, 100)
    return f'{hh}:{mm:02d}:{ss:02d}.{cc:02d}'


def _ass_escape(value: str) -> str:
    return str(value).replace('\\','').replace('{','').replace('}','').replace('\n',' ')


def break_lines(text: str, limit: int = 24) -> str:
    """Quebra até duas linhas de forma previsível para 720 px."""
    words=text.split()
    if len(text)<=limit: return text
    n=len(words)
    candidates=[]
    for i in range(1,n):
        a,b=' '.join(words[:i]),' '.join(words[i:])
        candidates.append((max(len(a),len(b)),abs(len(a)-len(b)),a,b))
    if not candidates:return text
    _,_,a,b=min(candidates)
    return a+r'\N'+b


def make_title_ass(title: str, duration: float, output: str | Path, mode: str='auto') -> Path:
    """Legenda de título fixa no topo com tarja preta sem cobrir as legendas faladas."""
    output=Path(output)
    text = clean_title(title)
    if not text or mode == 'off':
        raise ValueError('Não é necessário renderizar ASS de título vazio')
    # BorderStyle=3 desenha uma caixa discreta atrás do texto.
    escaped=break_lines(_ass_escape(text))
    ass='''[Script Info]
ScriptType: v4.00+
PlayResX: 720
PlayResY: 1280
WrapStyle: 2
ScaledBorderAndShadow: yes
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Headline,Arial,41,&H00FFFFFF,&H00FFFFFF,&H00000000,&H8D000000,-1,0,0,0,100,100,0,0,3,3,0,8,32,32,27,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
'''
    ass+=f'Dialogue: 0,0:00:00.00,{_ass_time(duration)},Headline,,0,0,0,,{escaped}\n'
    output.write_text(ass,encoding='utf-8-sig')
    return output
