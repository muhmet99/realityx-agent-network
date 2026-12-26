"""Owner-only inbound SIP voice gateway for MAHDYAR.

The gateway accepts calls only from an environment-configured allowlist.
Caller ID is not strong authentication; sensitive owner actions remain disabled
until a separate spoken/PIN verification and audited tool authorization flow is
configured.
"""
import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import re
import time
from datetime import datetime, timezone

import httpx
import websockets
from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from auth import Base, SessionLocal, pwd_context

router = APIRouter(tags=["owner voice"])
logger = logging.getLogger(__name__)
_sideband_tasks: set[asyncio.Task] = set()


class VoiceCallAudit(Base):
    __tablename__ = "voice_call_audit"
    event_id: Mapped[str] = mapped_column(String(160), primary_key=True)
    session_id: Mapped[str] = mapped_column(String(160), index=True)
    caller_number: Mapped[str] = mapped_column(String(32), index=True)
    status: Mapped[str] = mapped_column(String(24), default="received")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )

def _valid_owner_pin(pin: str, pin_hash: str) -> bool:
    if not pin_hash or not re.fullmatch(r"[0-9]{6,12}", pin):
        return False
    try:
        return pwd_context.verify(pin, pin_hash)
    except (ValueError, TypeError):
        return False


async def _monitor_live_session(session_id: str, event_id: str, api_key: str) -> None:
    """Attach to the call and require a keypad PIN before owner-only access."""

    uri = f"wss://api.openai.com/v1/live/sessions/{session_id}/attach"
    try:
        async with websockets.connect(
            uri,
            additional_headers={"Authorization": f"Bearer {api_key}"},
            ping_interval=20,
            ping_timeout=20,
            close_timeout=5,
            max_size=2 * 1024 * 1024,
        ) as socket:
            pin_hash = os.getenv("VOICE_OWNER_PIN_HASH", "")
            pin_buffer = ""
            attempts = 0
            authenticated = False
            deadline = time.monotonic() + 60
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                try:
                    raw_message = await asyncio.wait_for(socket.recv(), timeout=remaining)
                except asyncio.TimeoutError:
                    break
                try:
                    event = json.loads(raw_message)
                except (TypeError, ValueError):
                    logger.warning("Ignoring malformed Live sideband event")
                    continue
                event_type = event.get("type") if isinstance(event, dict) else None
                if event_type == "session.closed":
                    with SessionLocal() as db:
                        row = db.get(VoiceCallAudit, event_id)
                        if row:
                            row.status = "closed"
                            db.commit()
                    return
                if event_type == "transport.dtmf.received" and not authenticated:
                    key = event.get("event")
                    if key == "*":
                        pin_buffer = ""
                    elif key == "#":
                        if _valid_owner_pin(pin_buffer, pin_hash):
                            authenticated = True
                            with SessionLocal() as db:
                                row = db.get(VoiceCallAudit, event_id)
                                if row:
                                    row.status = "authenticated"
                                    db.commit()
                            await socket.send(json.dumps({
                                "type": "session.update",
                                "session": {"instructions":
                                    "هویت مدیر اصلی با PIN صفحه‌کلید تأیید شد. "
                                    "ابزارهای داده و عملیات مدیریتی هنوز فعال نیستند؛ "
                                    "اطلاعات شعب را حدس نزن و هیچ تغییری اجرا نکن."}
                            }))
                        else:
                            attempts += 1
                            pin_buffer = ""
                            if attempts >= 3:
                                break
                    elif isinstance(key, str) and len(key) == 1 and key.isdigit():
                        if len(pin_buffer) < 12:
                            pin_buffer += key
                if event_type == "error":
                    logger.warning("Live sideband reported an error for call %s", event_id)
            if not authenticated:
                try:
                    async with httpx.AsyncClient(timeout=10.0) as client:
                        await client.post(
                            f"https://api.openai.com/v1/live/sessions/{session_id}/hangup",
                            headers={"Authorization": f"Bearer {api_key}"},
                        )
                except httpx.HTTPError:
                    logger.exception("Could not hang up unauthenticated call %s", event_id)
                with SessionLocal() as db:
                    row = db.get(VoiceCallAudit, event_id)
                    if row:
                        row.status = "pin_failed"
                        db.commit()
    except asyncio.CancelledError:
        raise
    except Exception:
        logger.exception("Could not maintain Live sideband for call %s", event_id)


def _allowed_callers() -> set[str]:
    return {
        item.strip() for item in os.getenv("VOICE_OWNER_ALLOWLIST", "").split(",")
        if item.strip()
    }

def _caller_from_sip_headers(headers: object) -> str | None:
    if not isinstance(headers, list):
        return None
    for header in headers:
        if not isinstance(header, dict) or str(header.get("name", "")).lower() != "from":
            continue
        value = str(header.get("value", ""))
        match = re.search(r"sip:(\+?[0-9]{7,15})@", value, re.IGNORECASE)
        if match:
            return match.group(1)
    return None

def _verify_webhook(body: bytes, headers, secret: str) -> bool:
    delivery_id = headers.get("webhook-id", "")
    timestamp = headers.get("webhook-timestamp", "")
    signatures = headers.get("webhook-signature", "")
    if not delivery_id or not timestamp.isascii() or not timestamp.isdecimal() or not signatures:
        return False
    if abs(int(time.time()) - int(timestamp)) > 300 or not secret.startswith("whsec_"):
        return False
    try:
        key = base64.b64decode(secret.removeprefix("whsec_"), validate=True)
    except (ValueError, TypeError):
        return False
    signed = f"{delivery_id}.{timestamp}.".encode("utf-8") + body
    digest = hmac.new(key, signed, hashlib.sha256).digest()
    expected = "v1," + base64.b64encode(digest).decode("ascii")
    return any(hmac.compare_digest(part, expected) for part in signatures.split())

@router.post("/webhooks/openai/voice")
async def incoming_owner_voice_call(request: Request):
    """Accept an allowlisted owner call and start a Persian GPT-Live session."""
    webhook_secret = os.getenv("OPENAI_WEBHOOK_SECRET", "")
    api_key = os.getenv("OPENAI_API_KEY", "")
    allowlist = _allowed_callers()
    if not webhook_secret or not api_key or not allowlist:
        raise HTTPException(status_code=503, detail="درگاه تماس مدیر هنوز پیکربندی نشده است.")

    body = await request.body()
    if not _verify_webhook(body, request.headers, webhook_secret):
        raise HTTPException(status_code=401, detail="امضای وب‌هوک معتبر نیست.")
    try:
        event = json.loads(body)
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(status_code=400, detail="بدنه وب‌هوک معتبر نیست.")

    if event.get("type") != "live.transport.incoming":
        return {"status": "ignored"}
    data = event.get("data") or {}
    if data.get("type") != "sip":
        return {"status": "ignored"}
    session_id = data.get("session_id")
    event_id = request.headers.get("webhook-id", "")
    if not isinstance(session_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,160}", session_id):
        raise HTTPException(status_code=400, detail="شناسه تماس معتبر نیست.")
    caller = _caller_from_sip_headers(data.get("sip_headers"))
    if not caller or caller not in allowlist:
        # Never disclose whether a caller is on the owner allowlist.
        async with httpx.AsyncClient(timeout=15.0) as client:
            await client.post(
                f"https://api.openai.com/v1/live/sessions/{session_id}/reject",
                json={"status_code": 603},
                headers={"Authorization": f"Bearer {api_key}"},
            )
        return {"status": "rejected"}

    with SessionLocal() as db:
        existing = db.get(VoiceCallAudit, event_id)
        if existing and existing.status in {"accepted", "accepting"}:
            return {"status": existing.status}
        if existing:
            existing.status = "accepting"
            existing.session_id = session_id
            existing.caller_number = caller
        else:
            db.add(VoiceCallAudit(
                event_id=event_id, session_id=session_id,
                caller_number=caller, status="accepting"
            ))
        db.commit()

    if not os.getenv("VOICE_OWNER_PIN_HASH", ""):
        with SessionLocal() as db:
            row = db.get(VoiceCallAudit, event_id)
            if row:
                row.status = "pin_not_configured"
                db.commit()
        async with httpx.AsyncClient(timeout=10.0) as client:
            await client.post(
                f"https://api.openai.com/v1/live/sessions/{session_id}/reject",
                json={"status_code": 503},
                headers={"Authorization": f"Bearer {api_key}"},
            )
        return {"status": "pin_not_configured"}

    instructions = (
        "تو دستیار صوتی فارسی مهدیار هستی. با فارسی روان و کوتاه پاسخ بده. "
        "قبل از هر دسترسی اختصاصی، از تماس‌گیرنده بخواه PIN شش تا دوازده رقمی را "
        "با صفحه‌کلید تلفن وارد کند و سپس # بزند؛ PIN را شفاهی نپرس. "
        "تا زمان تأیید سرور فقط راهنمایی عمومی ارائه کن. "
        "به داده شعب و اطلاعات مالی دسترسی نداری و هیچ تغییری اجرا نکن. "
        "در آغاز تماس بگو: سلام، دستیار تلفنی مهدیار هستم. برای احراز هویت PIN را وارد کنید و سپس مربع را بزنید."
    )
    accepted = False
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=10.0)) as client:
            response = await client.post(
                f"https://api.openai.com/v1/live/sessions/{session_id}/accept",
                json={"session": {
                    "type": "live",
                    "model": os.getenv("OPENAI_LIVE_MODEL", "gpt-live-1.1"),
                    "instructions": instructions,
                    "audio": {"output": {"voice": os.getenv("OPENAI_LIVE_VOICE", "marin")}},
                }},
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            )
            response.raise_for_status()
            accepted = True
    except httpx.HTTPError:
        with SessionLocal() as db:
            row = db.get(VoiceCallAudit, event_id)
            if row:
                row.status = "failed"
                db.commit()
        raise HTTPException(status_code=502, detail="برقراری تماس با دستیار صوتی ناموفق بود.")

    if accepted:
        with SessionLocal() as db:
            row = db.get(VoiceCallAudit, event_id)
            if row:
                row.status = "accepted"
                db.commit()
        # Attach immediately so server-side controls can observe the call.
        # No private business tools are exposed until PIN authorization exists.
        task = asyncio.create_task(_monitor_live_session(session_id, event_id, api_key))
        _sideband_tasks.add(task)
        task.add_done_callback(_sideband_tasks.discard)
    return {"status": "accepted"}
