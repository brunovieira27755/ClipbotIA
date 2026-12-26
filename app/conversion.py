"""Coarse first-party conversion diagnostics; no client identifiers or ad vendors."""
import logging
import re

from fastapi import APIRouter, HTTPException, Request, Response

router = APIRouter()
logger = logging.getLogger("uvicorn.error")
PUBLIC_ORIGINS = {"https://app.rabbitdesign.com.br", "https://rabbitdesign.com.br"}
SIGNAL = re.compile(rb"(landing_view|guide_view|guide_cta|guide_login_cta|trial_cta|plans_view|demo_play|demo_progress|demo_plan_cta|demo_trial_cta|signup_cta|signup_response|signup_confirmation_required|auth_session|studio_ready|upload_attempt|upload_complete|upload_error|download_click|login_complete|buy_starter|buy_essencial|buy_creator|buy_login|catalog_unavailable|checkout_error):(meta|google|tiktok|other|none)")
ORDERS = {"starter", "essencial", "creator"}


@router.post("/api/public/conversion", status_code=204)
async def conversion_signal(request: Request):
    if request.headers.get("origin") not in PUBLIC_ORIGINS or request.headers.get("sec-fetch-site", "same-origin") != "same-origin":
        raise HTTPException(403)
    if request.headers.get("content-type", "").split(";", 1)[0].strip() != "text/plain":
        raise HTTPException(415)
    body = bytearray()
    async for part in request.stream():
        if len(body) + len(part) > 64:
            raise HTTPException(413)
        body.extend(part)
    match = SIGNAL.fullmatch(body)
    if not match:
        raise HTTPException(422)
    name, channel = (x.decode("ascii") for x in match.groups())
    logger.info("rabbit_conversion event=%s channel=%s", name, channel)
    return Response(status_code=204)


def checkout_milestone(event, package):
    if event in {"checkout_link_issued", "purchase_confirmed"} and package in ORDERS:
        logger.info("rabbit_conversion_server event=%s package=%s", event, package)
