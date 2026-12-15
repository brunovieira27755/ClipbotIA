"""Títulos curtos e fiéis às falas, sem APIs pagas.

A palavra 'IA' aqui não indica que treinamos um modelo para títulos:
os títulos são produzidos por uma seleção heurística de frases transcritas.
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

MAX_TITLE = 62
HIGHLIGHT = {"nunca", "ninguém", "segredo", "verdade", "erro", "mudou", "impossível", "descobri", "inacreditável", "jamais", "porquê", "surpreendeu", "consegui", "perdi", "ganhou", "melhor", "pior", "perigo", "absurdo"}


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


# Punctuation is a necessary (not sufficient) boundary. In doubtful cases,
# skip the automatic text instead of completing a person's words ourselves.
DEPENDENT_START = re.compile(
    r"^(?:e|mas|porém|contudo|porque|pois|que|se|quando|embora|enquanto|apesar\s+de)\b", re.I
)
OPEN_END = re.compile(
    r"\b(?:e|ou|mas|porque|que|se|com|sem|de|da|do|para|pra|um|uma|muito|muita|tão)\W*$", re.I
)
CLOSED = re.compile(r"[.!?][”'\")]?$")
SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?])\s+(?=[“\"'A-ZÀ-ÖØ-Þa-zà-öø-ÿ])")
TITLE_RED = "#FF706B"  # warm, legible on a matte charcoal backing, no glow
FALLBACK_TITLE = "Trecho da conversa"


def complete_quotes(text: str, max_chars: int = MAX_TITLE):
    """Return plausible standalone verbatim sentences, never string prefixes."""
    text = " ".join(str(text or "").split())
    for raw in SENTENCE_BOUNDARY.split(text):
        quote = raw.strip(" \"“”'–—")
        if (not quote or len(quote) > max_chars or "..." in quote or "…" in quote
                or not CLOSED.search(quote) or DEPENDENT_START.match(quote)
                or OPEN_END.search(quote)):
            continue
        words = re.findall(r"[^\W_]+", quote, re.UNICODE)
        if len(words) < 4:
            continue
        yield quote


def quote_passages(segments, start, end):
    """Join nearby fully audible ASR segments; don't bridge cuts or long pauses."""
    group, began, previous = [], None, None
    for seg in segments:
        a, b = seg["start"], seg["end"]
        if a < start or b > end or b <= a:
            continue
        if group and (a < previous-.05 or a-previous > .70):
            yield began, previous, " ".join(group)
            group = []
        if not group:
            began = a
        group.append(str(seg.get("text") or ""))
        previous = b
        if CLOSED.search(group[-1].strip()) or "…" in group[-1]:
            yield began, previous, " ".join(group)
            group = []
    if group:
        yield began, previous, " ".join(group)


def generate_title(transcript: str, category: str = 'neutro') -> str:
    """Select a complete source quote. Empty means use a neutral UI label."""
    return rank_title_quotes(complete_quotes(transcript))


def rank_title_quotes(quotes):
    scored = []
    for idx, quote in enumerate(quotes):
        words = re.findall(r"[^\W_]+", quote.casefold())
        score = min(8, len(set(words) & HIGHLIGHT)*3)
        score += 3 if quote.endswith('?') else 2 if quote.endswith('!') else 0
        score += 2 if 6<=len(words)<=13 else 0
        score += 1.5 if idx < 3 else 0
        scored.append((score, -idx, clean_title(quote)))
    return max(scored)[2] if scored else ""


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


def _title_font_size(lines: str) -> int:
    """Fit two uppercase lines in mobile safe area without changing the words."""
    def width(line):
        letters = unicodedata.normalize("NFKD", line)
        units = {"I": .48, "J": .50, "L": .63, "M": 1.02, "W": 1.13, " ": .39,
                 "!": .53, "'": .35, ".": .39, ",": .39, "-": .52, "?": .66}
        return sum(units.get(c, .88) for c in letters if not unicodedata.combining(c))
    widest = max(width(line) for line in lines.split(r"\N"))
    return min(36, int(582 / max(widest, 1)))


def make_title_ass(title: str, duration: float, output: str | Path, mode: str='auto') -> Path:
    """Legenda de título fixa no topo com tarja preta sem cobrir as legendas faladas."""
    output=Path(output)
    text = clean_title(title)
    if not text or mode == 'off':
        raise ValueError('Não é necessário renderizar ASS de título vazio')
    # BorderStyle=3 desenha uma caixa discreta atrás do texto.
    escaped=break_lines(_ass_escape(text))
    size = _title_font_size(escaped)
    red = '&H00' + TITLE_RED[5:7] + TITLE_RED[3:5] + TITLE_RED[1:3]
    ass=f'''[Script Info]
ScriptType: v4.00+
PlayResX: 720
PlayResY: 1280
WrapStyle: 2
ScaledBorderAndShadow: yes
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Headline,DejaVu Sans,{size},{red},{red},&H221E1718,&H221E1718,-1,0,0,0,100,100,0,0,3,5,0,8,54,54,140,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
'''
    ass+=f'Dialogue: 0,0:00:00.00,{_ass_time(duration)},Headline,,0,0,0,,{escaped}\n'
    output.write_text(ass,encoding='utf-8-sig')
    return output
