"""ADMS / iClock HTTP Push endpoints for the Realtime RS9n (via static-IP VPS relay)."""

from datetime import datetime, timezone
from typing import Annotated
from urllib.parse import parse_qs

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_config
from app.database import get_db
from app.models import BiometricCommand, BiometricDevice, BiometricIdentity
from app.services.biometric import (
    compute_member_access_window,
    process_cdata_post,
    record_raw_protocol_log,
)
from app.services.reminders import get_or_create_settings

router = APIRouter(prefix="/iclock", tags=["biometric-iclock"])


def _verify_relay_secret(request: Request) -> None:
    expected = get_config().biometric_relay_secret.strip()
    if expected:
        provided = request.headers.get("x-relay-secret", "").strip()
        if provided != expected:
            raise HTTPException(status_code=403, detail="Forbidden: invalid relay secret")


def _get_registered_device(db: Session, sn: str) -> BiometricDevice | None:
    if not sn:
        return None
    return db.scalar(
        select(BiometricDevice).where(
            BiometricDevice.serial_number == sn,
            BiometricDevice.is_active.is_(True),
        )
    )


@router.get("/cdata", response_class=PlainTextResponse)
def iclock_handshake(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    """RS9n initial registration and configuration handshake."""
    _verify_relay_secret(request)
    sn = request.query_params.get("SN", "").strip()
    device = _get_registered_device(db, sn)

    if device is None:
        resp_text = "ERROR: UNKNOWN DEVICE"
        record_raw_protocol_log(
            db, sn, "GET", "/iclock/cdata", str(request.query_params), "", resp_text
        )
        db.commit()
        return PlainTextResponse(resp_text, status_code=200)

    device.last_seen_at = datetime.now(timezone.utc)
    pushver = request.query_params.get("pushver", "")
    options = request.query_params.get("options", "")
    if pushver or options:
        device.firmware_info = f"pushver={pushver} options={options}"[:250]

    interval = max(2, device.sync_interval_sec)
    resp_lines = [
        f"GET OPTION FROM: {sn}",
        "ATTLOGStamp=None",
        "OPERLOGStamp=9999",
        "ATTPHOTOStamp=None",
        f"ErrorDelay=30",
        f"Delay={interval}",
        "TransTimes=00:00;14:05",
        "TransInterval=1",
        "TransFlag=1111111111",
        "TimeZone=330",
        "Realtime=1",
        "Encrypt=0",
    ]
    resp_text = "\n".join(resp_lines) + "\n"
    record_raw_protocol_log(db, sn, "GET", "/iclock/cdata", str(request.query_params), "", resp_text)
    db.commit()
    return PlainTextResponse(resp_text)


@router.post("/cdata", response_class=PlainTextResponse)
async def iclock_cdata_upload(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    """Receive attendance punches (ATTLOG/rtlog) and user/template pushes (OPERLOG) from RS9n."""
    _verify_relay_secret(request)
    sn = request.query_params.get("SN", "").strip()
    table = request.query_params.get("table", "").strip()
    raw_bytes = await request.body()
    raw_body = raw_bytes.decode("utf-8", errors="replace")

    device = _get_registered_device(db, sn)
    if device is None:
        resp_text = "ERROR: UNKNOWN DEVICE"
        record_raw_protocol_log(
            db, sn, "POST", "/iclock/cdata", str(request.query_params), raw_body, resp_text
        )
        db.commit()
        return PlainTextResponse(resp_text, status_code=200)

    device.last_seen_at = datetime.now(timezone.utc)
    count = process_cdata_post(db, device, table, raw_body)
    resp_text = f"OK: {count}"
    record_raw_protocol_log(
        db, sn, "POST", "/iclock/cdata", str(request.query_params), raw_body, resp_text
    )
    db.commit()
    return PlainTextResponse(resp_text)


@router.get("/getrequest", response_class=PlainTextResponse)
def iclock_poll_commands(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    """RS9n heartbeat polling endpoint returning queued ADMS commands."""
    _verify_relay_secret(request)
    sn = request.query_params.get("SN", "").strip()
    device = _get_registered_device(db, sn)

    if device is None:
        resp_text = "OK"
        record_raw_protocol_log(
            db, sn, "GET", "/iclock/getrequest", str(request.query_params), "", resp_text
        )
        db.commit()
        return PlainTextResponse(resp_text)

    now_utc = datetime.now(timezone.utc)
    device.last_seen_at = now_utc

    pending = db.scalars(
        select(BiometricCommand)
        .where(BiometricCommand.device_id == device.id, BiometricCommand.status == "PENDING")
        .order_by(BiometricCommand.id.asc())
        .limit(10)
    ).all()

    if not pending:
        resp_text = "OK"
        # Avoid flooding raw logs with empty OK heartbeats when nothing happened
        db.commit()
        return PlainTextResponse(resp_text)

    lines: list[str] = []
    for cmd in pending:
        cmd.status = "SENT"
        cmd.attempts += 1
        cmd.sent_at = now_utc
        lines.append(f"C:{cmd.id}:{cmd.payload_text}")

    resp_text = "\n".join(lines) + "\n"
    record_raw_protocol_log(
        db, sn, "GET", "/iclock/getrequest", str(request.query_params), "", resp_text
    )
    db.commit()
    return PlainTextResponse(resp_text)


@router.post("/devicecmd", response_class=PlainTextResponse)
async def iclock_device_ack(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
):
    """Receive command execution acknowledgments (ID=<id>&Return=<code>) from RS9n."""
    _verify_relay_secret(request)
    sn = request.query_params.get("SN", "").strip()
    raw_bytes = await request.body()
    raw_body = raw_bytes.decode("utf-8", errors="replace")

    device = _get_registered_device(db, sn)
    if device is None:
        return PlainTextResponse("OK")

    now_utc = datetime.now(timezone.utc)
    device.last_seen_at = now_utc
    setting = get_or_create_settings(db)

    for line in raw_body.splitlines():
        text = line.strip()
        if not text:
            continue
        parsed = parse_qs(text, keep_blank_values=True)
        cmd_id_raw = (parsed.get("ID") or [""])[0].strip()
        ret_raw = (parsed.get("Return") or ["0"])[0].strip()
        if not cmd_id_raw.isdigit():
            continue

        cmd = db.get(BiometricCommand, int(cmd_id_raw))
        if cmd is None or cmd.device_id != device.id:
            continue

        cmd.acked_at = now_utc
        cmd.result_code = ret_raw
        if ret_raw in ("0", "OK", ""):
            cmd.status = "ACK"
            cmd.error_message = None
            if cmd.member_id is not None and cmd.command_type in ("SYNC_USER", "BLOCK_USER"):
                ident = db.scalar(
                    select(BiometricIdentity).where(
                        BiometricIdentity.device_id == device.id,
                        BiometricIdentity.member_id == cmd.member_id,
                    )
                )
                if ident is not None and ident.member is not None:
                    allowed, _, _ = compute_member_access_window(db, ident.member, device, setting)
                    ident.access_status = "ACTIVE" if allowed else "BLOCKED"
                    ident.last_synced_at = now_utc
                    ident.sync_error = None
        else:
            cmd.status = "FAILED"
            cmd.error_message = f"RS9n returned code {ret_raw}"
            if cmd.member_id is not None:
                ident = db.scalar(
                    select(BiometricIdentity).where(
                        BiometricIdentity.device_id == device.id,
                        BiometricIdentity.member_id == cmd.member_id,
                    )
                )
                if ident is not None:
                    ident.access_status = "SYNC_ERROR"
                    ident.sync_error = cmd.error_message

    record_raw_protocol_log(
        db, sn, "POST", "/iclock/devicecmd", str(request.query_params), raw_body, "OK"
    )
    db.commit()
    return PlainTextResponse("OK")
