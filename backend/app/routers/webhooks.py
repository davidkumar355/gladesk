"""Meta WhatsApp Business Cloud API webhook verification and delivery status receiver."""

from datetime import datetime, timezone
import hashlib
import hmac
import json
import logging
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_config
from app.database import get_db
from app.models import ReminderLog
from app.services.reminders import get_or_create_settings

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/webhooks", tags=["webhooks"])

_STATUS_RANK: dict[str, int] = {
    "PENDING": 0,
    "SENT": 1,
    "DELIVERED": 2,
    "READ": 3,
}


def verify_meta_signature(raw_body: bytes, signature_header: str | None, app_secret: str) -> bool:
    """Validate Meta's X-Hub-Signature-256 header against WHATSAPP_APP_SECRET."""
    if not app_secret or not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(
        app_secret.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, signature_header.strip())


def _parse_meta_timestamp(raw_ts: str | int | None) -> datetime:
    if raw_ts is not None:
        try:
            return datetime.fromtimestamp(int(raw_ts), tz=timezone.utc)
        except (TypeError, ValueError, OSError):
            pass
    return datetime.now(timezone.utc)


def apply_webhook_status_event(db: Session, status_event: dict[str, Any]) -> bool:
    """Apply a single Meta status event monotonically to reminders_log.

    Returns True if a reminder row was matched and updated.
    """
    wamid = status_event.get("id")
    incoming_raw = (status_event.get("status") or "").strip().upper()
    if not wamid or incoming_raw not in ("SENT", "DELIVERED", "READ", "FAILED"):
        return False

    reminder = db.scalar(
        select(ReminderLog).where(ReminderLog.provider_message_id == wamid)
    )
    if reminder is None:
        return False

    event_ts = _parse_meta_timestamp(status_event.get("timestamp"))
    current = reminder.status

    if incoming_raw == "FAILED":
        # Never downgrade DELIVERED or READ to FAILED
        if current in ("DELIVERED", "READ"):
            return False
        reminder.status = "FAILED"
        errors = status_event.get("errors") or []
        if errors:
            first_err = errors[0]
            reminder.error_code = str(first_err.get("code") or "WEBHOOK_FAILED")
            err_msg = first_err.get("title") or first_err.get("message") or "Delivery failed"
            details = (first_err.get("error_data") or {}).get("details")
            reminder.error_message = f"{err_msg} ({details})" if details else str(err_msg)
        return True

    # Monotonic progression: PENDING -> SENT -> DELIVERED -> READ
    current_rank = _STATUS_RANK.get(current, -1)
    incoming_rank = _STATUS_RANK[incoming_raw]
    if incoming_rank <= current_rank:
        return False

    reminder.status = incoming_raw
    reminder.error_code = None
    reminder.error_message = None

    if incoming_raw == "SENT" and reminder.sent_at is None:
        reminder.sent_at = event_ts
    elif incoming_raw in ("DELIVERED", "READ"):
        if reminder.sent_at is None:
            reminder.sent_at = event_ts
        if reminder.delivered_at is None:
            reminder.delivered_at = event_ts

    return True


@router.get("/whatsapp", response_class=PlainTextResponse)
def verify_whatsapp_webhook(
    hub_mode: Annotated[str | None, Query(alias="hub.mode")] = None,
    hub_verify_token: Annotated[str | None, Query(alias="hub.verify_token")] = None,
    hub_challenge: Annotated[str | None, Query(alias="hub.challenge")] = None,
):
    """Answer Meta's webhook verification handshake."""
    cfg = get_config()
    expected_token = cfg.whatsapp_verify_token.strip()
    if (
        hub_mode == "subscribe"
        and expected_token
        and hub_verify_token is not None
        and hmac.compare_digest(hub_verify_token, expected_token)
        and hub_challenge is not None
    ):
        return PlainTextResponse(content=hub_challenge, status_code=200)

    raise HTTPException(status_code=403, detail="Webhook verification failed.")


@router.post("/whatsapp")
async def receive_whatsapp_webhook(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    """Validate X-Hub-Signature-256 and process Meta WhatsApp delivery status events."""
    cfg = get_config()
    raw_body = await request.body()
    sig = request.headers.get("X-Hub-Signature-256")

    if not verify_meta_signature(raw_body, sig, cfg.whatsapp_app_secret.strip()):
        raise HTTPException(status_code=403, detail="Invalid webhook signature.")

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON payload.") from exc

    setting = get_or_create_settings(db)
    setting.last_webhook_at = datetime.now(timezone.utc)

    updated = 0
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            value = change.get("value") or {}
            for status_event in value.get("statuses") or []:
                if apply_webhook_status_event(db, status_event):
                    updated += 1

    db.commit()
    return {"status": "ok", "updated": updated}
