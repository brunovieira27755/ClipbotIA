"""Readable, transcript-grounded portrait captions for the Studio renderer."""
import math
import re

_LINE = 32
_WORDS = 9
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


def _wrap(words):
    text = _join(words)
    if len(text) <= _LINE or len(words) == 1:
        return (text,)
    candidates = []
    for i in range(1, len(words)):
        if words[i][0] in ',.;:!?…%':
            continue
        left, right = _join(words[:i]), _join(words[i:])
        if len(left) <= _LINE and len(right) <= _LINE:
            orphan = words[i-1].casefold() in _WORD_GLUE
            break_at_pause = left.endswith((",", ";", ":"))
            candidates.append((orphan * 16 - break_at_pause * 8 + abs(len(left)-len(right)), i, left, right))
    if not candidates:
        return None
    _, _, left, right = min(candidates)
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


def portrait_cues(segments, start, end):
    """Keep measured words, no subtitles from outside a reviewed cut.

    Do not estimate timings from untimed transcript at a cut edge. For a full
    untimed segment keep the source text and timing instead of guessing.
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
                lines = _wrap(text.split()) or (text,)
                cues.append((max(start, a), min(end, b), lines))
            continue
        for wa, wb, token in timed:
            if wa >= start-_EDGE and wb <= end+_EDGE and min(end, wb)>max(start, wa):
                words.append((max(start, wa), min(end, wb), token))
    words.sort(key=lambda w: (w[0], w[1]))
    group = []

    def emit():
        if group:
            lines = _wrap([w[2] for w in group])
            cues.append((group[0][0], max(w[1] for w in group), lines))
            group.clear()

    for word in words:
        if group:
            prev = group[-1]
            mark_only = bool(re.fullmatch(r"[,.;:!?…%]+", word[2]))
            previous_sentence = bool(_TERMINATOR.search(prev[2])) and not mark_only
            if (word[0]-prev[1] >= _PAUSE or previous_sentence
                or (not mark_only and (len(group) >= _WORDS or word[1]-group[0][0] > _SECONDS))
                or not _wrap([w[2] for w in group]+[word[2]])):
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
