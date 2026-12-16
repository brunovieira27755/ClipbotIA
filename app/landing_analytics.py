"""Clarity is restricted to the public landing and narrowly defined campaign URLs."""
import os
import re

PROJECT_ID = "zu4dmz4jg4"
ALLOWED_QUERY = {
    "utm_source": re.compile(r"instagram|facebook|meta|tiktok|youtube|google"),
    "utm_medium": re.compile(r"paid_social|cpc"),
    "utm_campaign": re.compile(r"rabbit_planos|rabbit_teste"),
    "utm_content": re.compile(r"a0[1-6][ab]"),
}

def landing_analytics_allowed(request):
    if os.getenv("RABBIT_CLARITY_LANDING", "1") != "1" or request.url.path != "/":
        return False
    query = request.url.query
    if not query:
        return True
    # The raw URL can be visible in recordings. Accept only the pre-defined,
    # non-identifying marketing labels, not arbitrary text or ad click IDs.
    pairs = query.split("&")
    if len(pairs) != len(ALLOWED_QUERY):
        return False
    seen = set()
    for part in pairs:
        key, sep, value = part.partition("=")
        if not sep or key in seen or key not in ALLOWED_QUERY or not ALLOWED_QUERY[key].fullmatch(value):
            return False
        seen.add(key)
    return True
