"""Deterministic, transcript-grounded opening signals; not audience predictions."""
from bisect import bisect_left
import math
import re

from .dialogue import norm

HORIZONS = (1, 3, 5, 10)
_GREETING = re.compile(r"^(?:oi|ola|e ai|fala)[ ,]+(?:gente|pessoal|galera)\b|^(?:oi|ola|bom dia|boa tarde|boa noite)[,.! ]*(?:tudo bem\b|$)|^(?:sejam? bem[- ]vind[oa]s?|antes de comecar)\b")
_FILLER = re.compile(r"^(?:(?:ah|hum|aham|eh|bom|bem)[,.! ]+)+")
_REFERENCE = re.compile(r"^(?:mas|porque|pois|portanto|por isso|isso|esse|essa|como eu disse|e ai que|tambem)\b")
_REVEAL = re.compile(r"\b(?:descobri|descobrimos|ningu[e]m esperava|deu errado|deu certo|de repente|do nada|nunca imaginei|o problema era)\b")
_QUESTION = re.compile(r"^(?:voce ja|ja pensou|e se|por que|como voce|qual foi|o que|sera que)\b")
_CLAIM = re.compile(r"\b(?:o segredo|vou mostrar|vou contar|vou explicar|o motivo|a verdade)\b")
_WORD = re.compile(r"\w+")


def _prefix_features(text):
    cleaned = norm(text).strip()
    tokens = _WORD.findall(cleaned)
    signals = []
    if _GREETING.search(cleaned):
        signals.append("cumprimento")
    if _FILLER.search(cleaned) or (len(tokens) <= 2 and cleaned.rstrip(".!? ") in {"ah", "hum", "aham", "eh", "bom", "bem"}):
        signals.append("hesitação")
    if _REFERENCE.search(cleaned):
        signals.append("referência ao contexto anterior")
    if len(tokens) >= 4:
        if _REVEAL.search(cleaned):
            signals.append("virada ou revelação")
        if _QUESTION.search(cleaned) or cleaned.endswith("?"):
            signals.append("pergunta")
        if _CLAIM.search(cleaned):
            signals.append("promessa de informação")
    return signals


def analyze_openings(segments):
    """Evaluate each segment start once, using only complete, timed words.

    When word timings are absent, don't infer what was spoken at 1/3/5/10s.
    Unknown gaps are not treated as silence. No raw text leaves this module.
    """
    words, uncertain = [], []
    for segment in segments:
        start, end = segment["start"], segment["end"]
        timed = []
        for word in segment.get("words") or ():
            if not isinstance(word, dict):
                continue
            a, b, token = word.get("start"), word.get("end"), word.get("text")
            if (type(a) in (int, float) and type(b) in (int, float)
                    and math.isfinite(a) and math.isfinite(b) and start <= a < b <= end
                    and isinstance(token, str) and token.strip()):
                timed.append((a, b, token.strip()))
        if timed:
            words.extend(timed)
        else:
            uncertain.append(start)
    words.sort()
    starts = [w[0] for w in words]
    uncertain.sort()
    reports = []
    for segment in segments:
        start = segment["start"]
        begin = bisect_left(starts, start)
        missing = bisect_left(uncertain, start)
        horizons = {}
        for seconds in HORIZONS:
            stop = start + seconds
            if missing < len(uncertain) and uncertain[missing] < stop:
                horizons[str(seconds)] = {"status": "sem evidência suficiente", "sinais": []}
                continue
            last = bisect_left(starts, stop, lo=begin)
            phrase = " ".join(token for _, b, token in words[begin:last] if b <= stop)
            horizons[str(seconds)] = {"status": "analisado", "sinais": _prefix_features(phrase)}
        reports.append(horizons)
    return reports


def evaluate_opening(horizons, *, has_payoff):
    """Prefer a timely, grounded opening without overpowering narrative quality."""
    early = horizons["3"]
    late = horizons["5"]
    first = set(early["sinais"])
    next_signals = set(late["sinais"])
    weak = {"cumprimento", "hesitação", "referência ao contexto anterior"}
    strong = {"virada ou revelação", "pergunta", "promessa de informação"}
    penalty = 10 if first & weak else (5 if next_signals & weak else 0)
    bonus = 0
    if not penalty:
        if "virada ou revelação" in first:
            bonus = 9
        elif has_payoff and first & strong:
            bonus = 8
        elif has_payoff and next_signals & strong:
            bonus = 4
    return bonus - penalty
