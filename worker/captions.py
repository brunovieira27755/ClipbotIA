"""Readable, transcript-grounded portrait captions for the Studio renderer."""
import math
import re
from pathlib import Path
import unicodedata

_LINE = 32
_WORDS = 9
_PREFERRED_WORDS = 6
_PROTECTED_GROUPS = (("não", "é", "possível"), ("de", "jeito", "nenhum"), ("nunca", "mais"))
_SECONDS = 3.4
_PAUSE = .48
_EDGE = .035
_WORD_GLUE = frozenset("a o as os um uma de da do das dos em no na nos nas por para com que e se".split())
_TERMINATOR = re.compile(r'[.!?…]+[”"’»)]?$')


def _fields(row):
    if not isinstance(row, dict):
        return None
    a, b, text = row.get("start"), row.get("end"), row.get("text")
    if (type(a) not in (float, int) or type(b) not in (float, int)
        or not math.isfinite(a) or not math.isfinite(b) or b <= a
        or not isinstance(text, str) or not text.strip()):
        return None
    return a, b, " ".join(text.split())


def _join(words):
    text = " ".join(words)
    return re.sub(r"\s+([,.;:!?…%])", r"\1", text)


def _plain(word):
    return word.casefold().strip(".,!?…:;()\"'“”«»")


def _protected_boundaries(words):
    """Keep compact PT-BR phrases and negation attached when there is room."""
    normalized = tuple(map(_plain, words))
    keep = {i + 1 for i, word in enumerate(normalized[:-1])
            if word == "não" and normalized[i + 1]}
    for phrase in _PROTECTED_GROUPS:
        for i in range(len(words) - len(phrase) + 1):
            if normalized[i:i+len(phrase)] == phrase:
                keep.update(range(i + 1, i + len(phrase)))
    return keep


def _prefers_boundary(size, index, protected, tokens):
    if size < 3 or index in protected or len(tokens) - index < 3:
        return False
    # Start a protected phrase together instead of leaving a single orphan.
    # Prefer a slightly longer cue to one or two words before a sentence ends.
    if any(_TERMINATOR.search(token) for token in tokens[index:index + 2]):
        return False
    take = 1
    while take < _PREFERRED_WORDS and index + take in protected:
        take += 1
    return size + take > _PREFERRED_WORDS


def _wrap(words, editorial=False):
    text = _join(words)
    if len(text) <= _LINE or len(words) == 1:
        return (text,)
    candidates = []
    protected = _protected_boundaries(words) if editorial else set()
    for i in range(1, len(words)):
        if words[i][0] in ',.;:!?…%':
            continue
        left, right = _join(words[:i]), _join(words[i:])
        if len(left) <= _LINE and len(right) <= _LINE:
            orphan = words[i-1].casefold() in _WORD_GLUE
            break_at_pause = left.endswith((",", ";", ":"))
            candidates.append((i in protected, orphan * 16 - break_at_pause * 8 + abs(len(left)-len(right)),
                               i, left, right))
    if not candidates:
        return None
    _, _, _, left, right = min(candidates)
    return left, right


def _valid_timed(seg, bounds):
    sa, sb, _ = bounds
    words = []
    for w in seg.get("words") or ():
        fields = _fields(w)
        if fields:
            a, b, token = fields
            a, b = max(sa, a), min(sb, b)
            if b > a:
                words.append((a, b, token))
    return words


def corrected_speech(segments, terms):
    """Apply explicit one-token substitutions once, preserving every measured time."""
    if not terms:
        return segments
    corrections = {key.casefold(): value for key, value in terms.items()}
    def replace(row):
        return {**row, "text":re.sub(r"\w+", lambda m: corrections.get(m[0].casefold(), m[0]), row["text"])}
    return [{**replace(seg), "words":[replace(w) for w in seg.get("words") or []]} for seg in segments]


def portrait_cues(segments, start, end, *, editorial=False, reveal_times=()):
    """Keep measured words, no subtitles from outside a reviewed cut.

    Do not estimate timings from untimed transcript at a cut edge. For a full
    untimed segment keep the source text and timing instead of guessing.
    In editorial mode, an explicit reveal must match a measured word onset.
    """
    cues, words = [], []
    for seg in segments:
        bounds = _fields(seg)
        if not bounds:
            continue
        a, b, text = bounds
        if b <= start or a >= end:
            continue
        timed = _valid_timed(seg, bounds)
        if not timed:
            if a >= start-_EDGE and b <= end+_EDGE:
                lo, hi = max(start, a), min(end, b)
                blocks, group = [], []
                tokens = text.split()
                keep = _protected_boundaries(tokens) if editorial else set()
                for i, token in enumerate(tokens):
                    soft_break = editorial and _prefers_boundary(len(group), i, keep, tokens)
                    if group and (soft_break or len(group) >= _WORDS or not _wrap(group+[token], editorial)):
                        blocks.append(group)
                        group = []
                    group.append(token)
                if group:
                    blocks.append(group)
                total = sum(map(len, blocks))
                seen = 0
                for block in blocks:
                    begin = lo + (hi-lo)*seen/total
                    seen += len(block)
                    finish = lo + (hi-lo)*seen/total
                    cues.append((begin, finish, _wrap(block, editorial)))
            continue
        for wa, wb, token in timed:
            if wa >= start-_EDGE and wb <= end+_EDGE and min(end, wb)>max(start, wa):
                words.append((max(start, wa), min(end, wb), token))
    words.sort(key=lambda w: (w[0], w[1]))
    group = []
    tokens = [w[2] for w in words] if editorial else []
    keep = _protected_boundaries(tokens)
    reveals = {round(t * 1000) for t in reveal_times
               if type(t) in (int, float) and math.isfinite(t) and start <= t < end} if editorial else set()

    def emit():
        if group:
            lines = _wrap([w[2] for w in group], editorial)
            cues.append((group[0][0], max(w[1] for w in group), lines))
            group.clear()

    for i, word in enumerate(words):
        if group:
            prev = group[-1]
            mark_only = bool(re.fullmatch(r"[,.;:!?…%]+", word[2]))
            previous_sentence = bool(_TERMINATOR.search(prev[2])) and not mark_only
            reveal = not mark_only and round(word[0] * 1000) in reveals
            soft_break = editorial and _prefers_boundary(len(group), i, keep, tokens)
            if (reveal or word[0]-prev[1] >= _PAUSE or previous_sentence
                or (not mark_only and (soft_break or len(group) >= _WORDS or word[1]-group[0][0] > _SECONDS))
                or not _wrap([w[2] for w in group]+[word[2]], editorial)):
                emit()
        group.append(word)
    emit()

    output = []
    for a, b, lines in sorted(cues, key=lambda cue:(cue[0],cue[1])):
        if output and a < output[-1]["end"]:
            if a <= output[-1]["start"]:
                # Same-start ASR alternatives: keep the first proposal.
                continue
            output[-1]["end"] = a
        if round(b*1000) > round(a*1000):
            output.append({"start":a,"end":b,"text":" ".join(lines),"lines":lines})
    if editorial:
        # ASS can represent only centiseconds. Round both outputs to that same
        # grid and never display an observed word before its measured onset.
        last = max(0, math.floor((end - start) * 100 + 1e-7))
        quantized = []
        for cue in output:
            lo = max(0, math.ceil((cue["start"] - start) * 100 - 1e-7))
            hi = min(last, math.ceil((cue["end"] - start) * 100 - 1e-7))
            if hi > lo:
                quantized.append({**cue, "start": start + lo / 100, "end": start + hi / 100})
        return quantized
    return [cue for cue in output if round((cue["end"]-start)*1000)>round((cue["start"]-start)*1000)]


def context_in_cut(segments, start, end):
    """Give title/direction/reports only context actually inside the export."""
    for seg in segments:
        bounds = _fields(seg)
        if not bounds:
            continue
        a, b, _ = bounds
        if b <= start or a >= end:
            continue
        if a >= start and b <= end:
            yield seg
            continue
        kept = [(wa, wb, token) for wa, wb, token in _valid_timed(seg, bounds)
                if wa >= start and wb <= end]
        if kept:
            yield {**seg, "start":min(w[0] for w in kept), "end":max(w[1] for w in kept),
                   "text":_join([w[2] for w in kept]),
                   "words":[{"start":wa,"end":wb,"text":token} for wa,wb,token in kept]}


# Keep final typography independent of FFmpeg's implicit SRT/ASS canvas.
# In the 360x640 reference pane, the single-line glyphs are ~13px tall and
# sit over the chest, around 77% of the frame, leaving space for app chrome.
PORTRAIT_CAPTION_FS = 52
_CAPTION_ASS_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2
ScaledBorderAndShadow: yes
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Caption,DejaVu Sans,52,&H00FFFFFF,&H00FFFFFF,&H00100E0D,&H00000000,-1,0,0,0,100,100,0,0,1,4,0,2,110,110,421,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

def _ass_time(centis):
    hours, centis = divmod(centis,360000)
    minutes, centis = divmod(centis,6000)
    seconds, centis = divmod(centis,100)
    return f"{hours}:{minutes:02d}:{seconds:02d}.{centis:02d}"

def _caption_width_units(line):
    # A conservative advance bound for proportional DejaVu Sans Bold.
    return sum(1.10 if unicodedata.east_asian_width(ch) in ("W","F")
               else 1.15 if ch in "WMwm@%"
               else .70 if ch.isupper() or ch.isdigit()
               else .35 if ch in " il.,!:;|'"
               else .64 for ch in line)

def write_portrait_caption_ass(cues, start, end, path):
    """Burn the same timed words as the SRT, without interpreting ASS commands."""
    duration = max(0, round((end-start)*100))
    events = []
    for cue in cues:
        a = max(0,round((cue["start"]-start)*100))
        b = min(duration,round((cue["end"]-start)*100))
        if b<=a:
            continue
        lines = tuple(line.replace("\\","＼").replace("{","｛").replace("}","｝")
                          for line in cue["lines"])
        units = max((_caption_width_units(line) for line in lines),default=0)
        size = min(PORTRAIT_CAPTION_FS,max(10, int(830/max(1,units))))
        prefix = r"{\fs" + str(size) + "}" if size<PORTRAIT_CAPTION_FS else ""
        body = prefix + r"\N".join(lines)
        events.append(f"Dialogue: 0,{_ass_time(a)},{_ass_time(b)},Caption,,0,0,0,,{body}\n")
    if not events:
        return False
    Path(path).write_text(_CAPTION_ASS_HEADER + "".join(events),encoding="utf-8-sig")
    return True

def transcription_review_times(segments, start, end, *, maximum=4):
    """Flag low-confidence words using source context; don't guess replacement text."""
    times = set()
    for segment in segments:
        for word in segment.get("words", []):
            confidence = word.get("confidence")
            time = word.get("start")
            if (type(confidence) not in (int, float) or not 0 <= confidence < 0.40
                    or type(time) not in (int, float) or not start <= time < end):
                continue
            token = str(word.get("text", "")).strip(" .,!?:;—–").casefold()
            if len(token) >= 3 or (len(token) > 0 and token.isdigit()):
                times.add(int(time - start))
    return sorted(times)[:maximum]
