"""Clip-relative, transcript-grounded captions. No external lookups.

The SRT and burned-in ASS share the same phrase boundaries. The latter uses a
fixed, mobile-safe anchor and optional color-only emphasis at measured word times.
"""
from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

FONT_SIZE = 48
LINE_BUDGET = 700  # 1080px vertical canvas, with space for the right-hand UI rail.
ANCHOR = (506, 1502)  # Bottom center above common bottom controls. Same for every cue.
PAUSE = .46
TAIL = .12
MIN_CUE = .22

_SENTENCE = re.compile(r"(?:[!?…]|(?<!\d)\.)(?:[”’\")\]]*)$")
_CLAUSE = re.compile(r"[,;:](?:[”’\")\]]*)$")
_CONNECT = {"mas", "porém", "então", "porque", "quando", "embora", "contudo"}
_GLUE = {"a", "as", "o", "os", "de", "do", "dos", "da", "das", "dá", "em", "no",
         "na", "num", "pra", "por", "para", "um", "uma", "se", "sem", "com", "que"}
_EMPHASIS = {"atenção", "mudou", "nunca", "jamais", "segredo", "verdade", "resultado", "descobri"}
_ASPECT = (
    "[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\n"
    "WrapStyle: 2\nScaledBorderAndShadow: yes\n\n[V4+ Styles]\n"
    "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
    "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
    "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
    f"Style: Podcast,DejaVu Sans,{FONT_SIZE},&H00FFFFFF,&H00FFFFFF,&H000B1016,"
    "&H88000000,-1,0,0,0,100,100,0,0,1,4,2,2,0,0,0,1\n\n[Events]\n"
    "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
)


@dataclass(frozen=True)
class Word:
    text: str
    start: float
    end: float
    precise: bool


@dataclass(frozen=True)
class Cue:
    start_ms: int
    end_ms: int
    lines: tuple[tuple[Word, ...], ...]


def _num(value):
    return float(value) if type(value) in (float, int) and math.isfinite(value) else None


def _plain(text):
    if not isinstance(text, str):
        return ""
    # Neutralize subtitle markup and directional formatting from untrusted transcript.
    text = unicodedata.normalize("NFC", text).translate(str.maketrans({"<": "‹", ">": "›"}))
    return " ".join("".join(c for c in text if c.isspace() or unicodedata.category(c) not in {"Cc", "Cf"})
                    .split())


def _key(text):
    return "".join(c for c in text.casefold() if c.isalnum())


def _width(text):
    """Conservative font advance estimate; avoid runtime font dependencies."""
    units = sum(
        0 if unicodedata.combining(c) else .40 if c == " " or c in "ilI.,:;'!|’"
        else 1.10 if c in "MW@%&" or unicodedata.east_asian_width(c) in {"W", "F"}
        else .95 if c in "mwQGO" or c.isupper()
        else .72 if c.isalnum() else .65 for c in text
    )
    return units * FONT_SIZE


def _split_oversize(words):
    # Rare long domains or compound words do not spill into the platform UI.
    for word in words:
        if _width(word.text) <= LINE_BUDGET:
            yield word
            continue
        chunks, current = [], ""
        for ch in word.text:
            if current and not unicodedata.combining(ch) and _width(current + ch) > LINE_BUDGET:
                chunks.append(current)
                current = ch
            else:
                current += ch
        if current:
            chunks.append(current)
        span = word.end - word.start
        for i, part in enumerate(chunks):
            yield Word(part, word.start + span * i / len(chunks),
                       word.start + span * (i+1) / len(chunks), False)


def _extract(segment, start, end, text):
    words = []
    embedded = segment.get("words")
    for raw in embedded if isinstance(embedded, (list, tuple)) else ():
        if not isinstance(raw, dict):
            continue
        a, b, token = _num(raw.get("start")), _num(raw.get("end")), _plain(raw.get("text"))
        if a is not None and b is not None and b > a and token:
            if not _key(token) and re.fullmatch(r"[!?.…,;:%”’\)\]]+", token) and words:
                last = words[-1]
                words[-1] = Word(last.text + token, last.start, last.end, True)
            else:
                words.append(Word(token, a, b, True))
    tokens = text.split()
    # Keep spelling, punctuation and numbers from the displayed transcript.
    # Whisper sometimes yields zero-duration words, which the worker omits from
    # its timing list. Keep exact neighboring anchors instead of approximating
    # the whole phrase because one interjection is unmarked.
    anchors = {}
    if len(tokens) <= 450 and len(words) <= 450 and all(
            right.start >= left.start for left, right in zip(words, words[1:])):
        matches = SequenceMatcher(lambda key: not key,
                                  [_key(t) for t in tokens], [_key(w.text) for w in words],
                                  autojunk=False).get_matching_blocks()
        if sum(block.size for block in matches) * 2 >= len(tokens):
            anchors = {block.a+i: words[block.b+i] for block in matches for i in range(block.size)}
    result, cursor, previous = [], 0, None
    for i, fixed in [*sorted(anchors.items()), (len(tokens), None)]:
        gap = tokens[cursor:i]
        left = previous.end if previous else start
        right = max(left, fixed.start if fixed else end)
        weights = [max(1, len(token)) for token in gap]
        total = sum(weights)
        elapsed = 0
        for token, weight in zip(gap, weights):
            a = left + (right-left) * elapsed / total
            elapsed += weight
            b = left + (right-left) * elapsed / total
            result.append(Word(token, a, b, False))
        if fixed:
            result.append(Word(tokens[i], fixed.start, fixed.end, True))
        cursor, previous = i + 1, fixed
    return result


def _wrap(words):
    def width(seq):
        return _width(" ".join(w.text for w in seq))
    if width(words) <= LINE_BUDGET:
        return (tuple(words),)
    candidates = []
    for i in range(1, len(words)):
        a, b = width(words[:i]), width(words[i:])
        if max(a, b) <= LINE_BUDGET:
            split_cost = abs(a-b)
            if _key(words[i-1].text) in _GLUE:
                split_cost += 72
            if _CLAUSE.search(words[i-1].text):
                split_cost -= 45
            candidates.append((split_cost, i))
    if not candidates:
        return None
    _, split = min(candidates)
    return (tuple(words[:split]), tuple(words[split:]))


def _groups(words):
    """Prefer complete phrases while bounding display width and exposure."""
    n = len(words)
    # Dynamic programming avoids producing long blocks with a one-word tail.
    best = [float("inf")] * n + [0.0]
    choice = [None] * n
    for i in range(n - 1, -1, -1):
        for j in range(i+1, min(n, i+11)+1):
            if j > i+1 and words[j-1].start - words[j-2].end >= PAUSE:
                break
            chunk = words[i:j]
            wrapped = _wrap(chunk)
            if wrapped is None:
                break
            dur = chunk[-1].end - chunk[0].start
            if dur > 3.9 and len(chunk) > 1:
                break
            last, nex = chunk[-1].text, words[j] if j < n else None
            gap = nex.start - chunk[-1].end if nex else 1
            score = 4 + max(0, .78 - dur) * 6 + max(0, dur - 2.9) * 4
            score += max(0, sum(len(w.text) for w in chunk) - 22 * max(.35, dur)) * .12
            if len(chunk) == 1:
                score += 2.5
            # Respect hard stops, soft clauses, and pauses. Discourage splitting
            # after articles, prepositions, or in the middle of a proper name.
            if _SENTENCE.search(last) or gap >= PAUSE:
                score -= 1.9
            elif _CLAUSE.search(last) or nex and _key(nex.text) in _CONNECT:
                score -= 1
            if nex and gap < PAUSE:
                if _key(last) in _GLUE:
                    score += 4
                if (j > i+1 and not _SENTENCE.search(last) and not _CLAUSE.search(last)
                        and last[:1].isupper() and nex.text[:1].isupper()):
                    score += 3
            if any(_SENTENCE.search(w.text) for w in chunk[:-1]):
                score += 4
            if score + best[j] < best[i]:
                best[i], choice[i] = score + best[j], (j, wrapped)
    i = 0
    while i < n:
        if choice[i] is None:  # Defensive fallback for unrenderable characters.
            yield ((words[i],),)
            i += 1
        else:
            i, wrapped = choice[i]
            yield wrapped


def caption_cues(segments, clip_start, clip_end):
    """Return sorted, non-overlapping, clip-relative cues in milliseconds."""
    raw = []
    for segment in segments:
        if not isinstance(segment, dict):
            continue
        a, b = _num(segment.get("start")), _num(segment.get("end"))
        text = _plain(segment.get("text"))
        if a is None or b is None or b <= max(a, clip_start) or a >= clip_end or not text:
            continue
        words = [w for w in _split_oversize(_extract(segment, a, b, text))
                 if w.end > clip_start and w.start < clip_end]
        for lines in _groups(words):
            left = max(clip_start, lines[0][0].start)
            right = min(clip_end, max(word.end for line in lines for word in line) + TAIL)
            if right > left:
                raw.append((left, right, lines))
    raw.sort(key=lambda item: (item[0], item[1]))
    cues = []
    for index, (a, b, lines) in enumerate(raw):
        # Preserve actual onsets of the next phrase (including another speaker).
        # Genuine simultaneous speech has a deterministic single-track policy.
        if index+1 < len(raw):
            b = min(b, raw[index+1][0])
        if b <= a or (b - a < MIN_CUE and index+1 < len(raw)
                     and raw[index+1][0] < max(w.end for line in lines for w in line)):
            continue
        start_ms, end_ms = round((a-clip_start)*1000), round((b-clip_start)*1000)
        if end_ms > start_ms:
            relative = tuple(tuple(Word(w.text, w.start-clip_start, w.end-clip_start, w.precise)
                                    for w in line) for line in lines)
            cues.append(Cue(start_ms, end_ms, relative))
    return cues


def _time(ms, ass=False):
    if ass:
        n = max(0, round(ms / 10))
        h, n = divmod(n, 360000)
        m, n = divmod(n, 6000)
        s, n = divmod(n, 100)
        return f"{h}:{m:02d}:{s:02d}.{n:02d}"
    h, n = divmod(ms, 3600000)
    m, n = divmod(n, 60000)
    s, n = divmod(n, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{n:03d}"


def write_caption_srt(cues, dest):
    items = []
    for i, cue in enumerate(cues, 1):
        lines = "\n".join(" ".join(w.text for w in line) for line in cue.lines)
        items.append(f"{i}\n{_time(cue.start_ms)} --> {_time(cue.end_ms)}\n{lines}\n")
    Path(dest).write_text("\n".join(items), encoding="utf-8")


def _ass_escape(text):
    return text.translate(str.maketrans({"\\": "＼", "{": "｛", "}": "｝"}))


def _accent(cue):
    def quality(word):
        text = word.text.strip("!?,.;:()“”\"")
        if not word.precise or word.end - word.start < .15:
            return 0
        if re.search(r"\d", text):
            return 3
        if text.casefold() in _EMPHASIS or len(text) >= 2 and text.isalpha() and text.isupper():
            return 2
        return 0
    candidates = [w for line in cue.lines for w in line if quality(w)]
    return max(candidates, key=quality, default=None)


def write_caption_ass(cues, dest, *, dynamic=False):
    x, y = ANCHOR
    events = []
    for cue in cues:
        accent = _accent(cue) if dynamic else None
        boundaries = [cue.start_ms, cue.end_ms]
        if accent is not None:
            boundaries += [max(cue.start_ms, min(cue.end_ms, round(accent.start*1000))),
                           max(cue.start_ms, min(cue.end_ms, round(accent.end*1000)))]
        boundaries = sorted(set(boundaries))
        for a, b in zip(boundaries, boundaries[1:]):
            t0, t1 = _time(a, ass=True), _time(b, ass=True)
            if t0 == t1:
                continue
            colored = (accent is not None and a >= round(accent.start*1000)-1
                       and b <= round(accent.end*1000)+1)
            lines = []
            for line in cue.lines:
                words = []
                for word in line:
                    token = _ass_escape(word.text)
                    if colored and word is accent:
                        token = r"{\1c&H71E6FA&}" + token + r"{\1c&HFFFFFF&}"
                    words.append(token)
                lines.append(" ".join(words))
            txt = rf"{{\an2\pos({x},{y})}}" + r"\N".join(lines)
            events.append(f"Dialogue: 0,{t0},{t1},Podcast,,0,0,0,,{txt}")
    Path(dest).write_text(_ASPECT + "\n".join(events) + "\n", encoding="utf-8-sig")
    return bool(events)
