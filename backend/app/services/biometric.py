"""Realtime RS9n ADMS protocol formatting, parsing, and access-control sync service."""

from datetime import date, datetime, timedelta, timezone
import logging
import re
from typing import Any

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.audit import record_audit
from app.models import (
    AttendanceLog,
    BiometricCommand,
    BiometricDevice,
    BiometricIdentity,
    BiometricRawLog,
    Member,
    Setting,
)
from app.presenters import get_latest_membership
from app.services.membership import IST, STATUS_FROZEN, today_ist
from app.services.reminders import get_or_create_settings

logger = logging.getLogger(__name__)

DEVICE_ONLINE_WINDOW_SECONDS = 180
MAX_RAW_LOGS = 50


def is_device_online(device: BiometricDevice | None, now_utc: datetime | None = None) -> bool:
    """Return True if the device pinged /iclock/ within the active heartbeat window."""
    if device is None or not device.is_active or device.last_seen_at is None:
        return False
    now = now_utc or datetime.now(timezone.utc)
    seen = (
        device.last_seen_at
        if device.last_seen_at.tzinfo is not None
        else device.last_seen_at.replace(tzinfo=timezone.utc)
    )
    return (now - seen).total_seconds() <= DEVICE_ONLINE_WINDOW_SECONDS


def get_primary_device(db: Session, active_only: bool = True) -> BiometricDevice | None:
    """Return the configured Realtime RS9n device (first active or first registered)."""
    stmt = select(BiometricDevice).order_by(BiometricDevice.id.asc())
    if active_only:
        stmt = stmt.where(BiometricDevice.is_active.is_(True))
    return db.scalar(stmt.limit(1))


def get_next_shared_user_code(db: Session) -> int:
    """Compute next sequential #User ID across GlaDesk members and known RS9n pins."""
    max_member_code = db.scalar(select(func.max(Member.user_code))) or 0
    max_device_pin = db.scalar(select(func.max(BiometricDevice.highest_device_pin))) or 0
    max_ident_pin = db.scalar(select(func.max(BiometricIdentity.device_pin))) or 0
    return max(max_member_code, max_device_pin, max_ident_pin, 100) + 1


def compute_member_access_window(
    db: Session,
    member: Member,
    device: BiometricDevice,
    setting: Setting,
    today: date | None = None,
) -> tuple[bool, date | None, date | None]:
    """Compute (is_allowed, valid_from, valid_until) for RS9n gate access."""
    ref_today = today or today_ist()
    latest = get_latest_membership(db, member.id)
    if member.is_archived or latest is None or latest.status_override == STATUS_FROZEN:
        return (
            False,
            latest.start_date if latest else None,
            latest.end_date if latest else None,
        )

    grace = max(0, setting.grace_period_days) if device.honor_grace_period else 0
    effective_end = latest.end_date + timedelta(days=grace)

    if device.block_expired_enabled and ref_today > effective_end:
        return False, latest.start_date, effective_end

    return True, latest.start_date, effective_end


def _format_adms_date(d: date, fmt: str, is_end: bool) -> str:
    if fmt == "COMPACT_DATE":
        return d.strftime("%Y%m%d")
    suffix = "23:59:59" if is_end else "00:00:00"
    return f"{d.isoformat()} {suffix}"


def _sanitize_device_name(name: str) -> str:
    cleaned = re.sub(r"[\t\r\n]+", " ", (name or "").strip())
    return cleaned[:24]


def build_userinfo_adms_command(
    pin: int,
    name: str,
    valid_from: date | None,
    valid_until: date | None,
    is_allowed: bool,
    device: BiometricDevice,
) -> str:
    """Build an ADMS DATA UPDATE USERINFO command respecting UI-configured protocol options."""
    ref_today = today_ist()
    if is_allowed:
        eff_start = valid_from or ref_today
        eff_end = valid_until or (ref_today + timedelta(days=30))
        disable_flag = "0"
    else:
        eff_start = date(2000, 1, 1)
        eff_end = date(2000, 1, 2)
        disable_flag = "1"

    parts = [
        f"PIN={pin}",
        f"Name={_sanitize_device_name(name) or f'Member {pin}'}",
        "Pri=0",
    ]
    if device.adms_block_mode in ("BOTH", "DISABLE_FLAG"):
        parts.append(f"Disable={disable_flag}")
    if device.adms_block_mode in ("BOTH", "DATE_EXPIRY"):
        parts.append(f"StartDatetime={_format_adms_date(eff_start, device.adms_date_format, False)}")
        parts.append(f"EndDatetime={_format_adms_date(eff_end, device.adms_date_format, True)}")

    return "DATA UPDATE USERINFO " + "\t".join(parts)


def build_fingertmp_adms_command(pin: int, tpl: dict[str, Any]) -> str:
    """Build an ADMS DATA UPDATE FINGERTMP command from a backed-up template dict."""
    fid = int(tpl.get("fid", 0))
    size = int(tpl.get("size", 0))
    valid = int(tpl.get("valid", 1))
    tmp = str(tpl.get("tmp", ""))
    return f"DATA UPDATE FINGERTMP PIN={pin}\tFID={fid}\tSize={size}\tValid={valid}\tTMP={tmp}"


def _cancel_stale_member_commands(db: Session, device_id: int, member_id: int, types: tuple[str, ...]) -> None:
    stale = db.scalars(
        select(BiometricCommand).where(
            BiometricCommand.device_id == device_id,
            BiometricCommand.member_id == member_id,
            BiometricCommand.status == "PENDING",
            BiometricCommand.command_type.in_(types),
        )
    ).all()
    for cmd in stale:
        cmd.status = "CANCELLED"


def queue_member_sync(
    db: Session,
    member: Member,
    device: BiometricDevice | None = None,
    actor_user_id: int | None = None,
    trigger: str = "MANUAL",
    restore_templates: bool = False,
) -> BiometricIdentity | None:
    """Upsert BiometricIdentity and queue ADMS SYNC_USER/BLOCK_USER command for a member."""
    target_device = device or get_primary_device(db, active_only=True)
    if target_device is None:
        return None

    setting = get_or_create_settings(db)
    is_allowed, valid_from, valid_until = compute_member_access_window(db, member, target_device, setting)

    identity = db.scalar(
        select(BiometricIdentity).where(
            BiometricIdentity.device_id == target_device.id,
            BiometricIdentity.member_id == member.id,
        )
    )

    if member.user_code is None:
        member.user_code = get_next_shared_user_code(db)
        db.flush()

    pin = member.user_code
    if identity is None:
        by_pin = db.scalar(
            select(BiometricIdentity).where(
                BiometricIdentity.device_id == target_device.id,
                BiometricIdentity.device_pin == pin,
            )
        )
        if by_pin is not None:
            if by_pin.privilege != 0:
                raise HTTPException(
                    status_code=409,
                    detail=f"RS9n User ID #{pin} is an Admin profile on the device and cannot be overwritten.",
                )
            if by_pin.member_id is not None and by_pin.member_id != member.id:
                raise HTTPException(
                    status_code=409,
                    detail=f"RS9n User ID #{pin} is already linked to another member.",
                )
            identity = by_pin
            identity.member_id = member.id
        else:
            identity = BiometricIdentity(
                device_id=target_device.id,
                member_id=member.id,
                device_pin=pin,
                device_name=_sanitize_device_name(member.full_name),
                privilege=0,
                template_backup=[],
            )
            db.add(identity)

    if identity.privilege != 0:
        identity.sync_error = "Protected Admin PIN (Pri != 0) cannot be modified by GlaDesk."
        identity.access_status = "SYNC_ERROR"
        db.flush()
        return identity

    # Handle #user_code edit
    if identity.device_pin != pin:
        conflict = db.scalar(
            select(BiometricIdentity).where(
                BiometricIdentity.device_id == target_device.id,
                BiometricIdentity.device_pin == pin,
                BiometricIdentity.id != identity.id,
            )
        )
        if conflict is not None:
            raise HTTPException(
                status_code=409,
                detail=f"RS9n User ID #{pin} already exists on the device.",
            )
        identity.device_pin = pin

    target_device.highest_device_pin = max(target_device.highest_device_pin, pin)

    payload_text = build_userinfo_adms_command(
        pin=pin,
        name=member.full_name,
        valid_from=valid_from,
        valid_until=valid_until,
        is_allowed=is_allowed,
        device=target_device,
    )
    cmd_type = "SYNC_USER" if is_allowed else "BLOCK_USER"

    _cancel_stale_member_commands(db, target_device.id, member.id, ("SYNC_USER", "BLOCK_USER"))
    cmd = BiometricCommand(
        device_id=target_device.id,
        member_id=member.id,
        command_type=cmd_type,
        payload_text=payload_text,
        status="PENDING",
    )
    db.add(cmd)

    if restore_templates and is_allowed and identity.template_backup:
        for tpl in identity.template_backup:
            if tpl.get("tmp"):
                db.add(
                    BiometricCommand(
                        device_id=target_device.id,
                        member_id=member.id,
                        command_type="RESTORE_FP",
                        payload_text=build_fingertmp_adms_command(pin, tpl),
                        status="PENDING",
                    )
                )

    identity.device_name = _sanitize_device_name(member.full_name)
    identity.valid_from = valid_from
    identity.valid_until = valid_until
    identity.access_status = "PENDING_SYNC"
    identity.sync_error = None
    db.flush()

    if actor_user_id is not None:
        record_audit(
            db,
            actor_user_id,
            f"BIOMETRIC_{cmd_type}",
            "member",
            member.id,
            {"pin": pin, "trigger": trigger, "allowed": is_allowed},
        )
    return identity


def sync_member_after_change(db: Session, member_id: int, actor_user_id: int | None, trigger: str) -> None:
    """Safely queue biometric sync after a member/membership commit when auto_sync_enabled is ON."""
    try:
        device = get_primary_device(db, active_only=True)
        if device is None or not device.auto_sync_enabled:
            return
        member = db.get(Member, member_id)
        if member is None:
            return
        queue_member_sync(db, member, device=device, actor_user_id=actor_user_id, trigger=trigger)
        db.commit()
    except Exception:
        logger.exception("Biometric post-commit sync failed for member %s (%s)", member_id, trigger)
        db.rollback()


def queue_remote_enroll(
    db: Session,
    member: Member,
    finger_id: int | None,
    actor_user_id: int,
) -> tuple[BiometricIdentity, BiometricCommand]:
    """Ensure member userinfo exists on RS9n and queue ADMS ENROLL_FP prompt."""
    device = get_primary_device(db, active_only=True)
    if device is None:
        raise HTTPException(
            status_code=400,
            detail="No active Realtime RS9n device is configured in Settings.",
        )

    identity = queue_member_sync(
        db,
        member,
        device=device,
        actor_user_id=actor_user_id,
        trigger="ENROLL_PREP",
    )
    assert identity is not None
    if identity.privilege != 0:
        raise HTTPException(status_code=409, detail="Cannot overwrite Admin PIN on device.")

    fid = device.default_finger_id if finger_id is None else finger_id
    retries = max(1, device.enroll_retry_count)
    enroll_payload = f"ENROLL_FP PIN={identity.device_pin}\tFID={fid}\tRETRY={retries}\tOVERWRITE=1"
    enroll_cmd = BiometricCommand(
        device_id=device.id,
        member_id=member.id,
        command_type="ENROLL_FP",
        payload_text=enroll_payload,
        status="PENDING",
    )
    db.add(enroll_cmd)
    record_audit(
        db,
        actor_user_id,
        "BIOMETRIC_QUEUE_ENROLL",
        "member",
        member.id,
        {"pin": identity.device_pin, "finger_id": fid},
    )
    db.flush()
    return identity, enroll_cmd


def run_daily_biometric_expiry_sweep(db: Session, today: date | None = None) -> dict[str, int]:
    """Block expired members whose RS9n access is still marked ACTIVE."""
    device = get_primary_device(db, active_only=True)
    if device is None or not device.block_expired_enabled:
        return {"checked": 0, "blocked": 0}

    ref_today = today or today_ist()
    setting = get_or_create_settings(db)
    identities = db.scalars(
        select(BiometricIdentity).where(
            BiometricIdentity.device_id == device.id,
            BiometricIdentity.member_id.is_not(None),
            BiometricIdentity.privilege == 0,
        )
    ).all()

    checked = 0
    blocked = 0
    for ident in identities:
        member = ident.member
        if member is None:
            continue
        checked += 1
        is_allowed, valid_from, valid_until = compute_member_access_window(
            db, member, device, setting, today=ref_today
        )
        if not is_allowed and ident.access_status != "BLOCKED":
            queue_member_sync(db, member, device=device, actor_user_id=None, trigger="DAILY_SWEEP")
            blocked += 1

    db.commit()
    return {"checked": checked, "blocked": blocked}


def _parse_kv_tokens(line: str) -> dict[str, str]:
    tokens: dict[str, str] = {}
    for part in line.split("\t"):
        if "=" in part:
            k, v = part.split("=", 1)
            tokens[k.strip()] = v.strip()
    return tokens


def _parse_ist_timestamp_to_utc(raw_ts: str) -> datetime | None:
    text = raw_ts.strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            naive = datetime.strptime(text[:19], fmt)
            return naive.replace(tzinfo=IST).astimezone(timezone.utc)
        except ValueError:
            continue
    return None


def _map_verify_mode(raw_mode: str) -> str:
    val = raw_mode.strip()
    if val in ("1", "FP", "15"):
        return "FP"
    if val in ("4", "2", "CARD"):
        return "CARD"
    if val in ("3", "PIN", "PWD"):
        return "PIN"
    return "OTHER"


def _upsert_device_user_record(db: Session, device: BiometricDevice, kv: dict[str, str]) -> int:
    pin_str = kv.get("PIN") or kv.get("Pin") or ""
    if not pin_str.isdigit():
        return 0
    pin = int(pin_str)
    name = (kv.get("Name") or "").strip()
    pri_str = kv.get("Pri") or "0"
    privilege = int(pri_str) if pri_str.isdigit() else 0

    device.highest_device_pin = max(device.highest_device_pin, pin)

    ident = db.scalar(
        select(BiometricIdentity).where(
            BiometricIdentity.device_id == device.id,
            BiometricIdentity.device_pin == pin,
        )
    )
    if ident is None:
        matched_member = (
            db.scalar(
                select(Member).where(Member.user_code == pin, Member.is_archived.is_(False))
            )
            if privilege == 0
            else None
        )
        ident = BiometricIdentity(
            device_id=device.id,
            member_id=matched_member.id if matched_member else None,
            device_pin=pin,
            device_name=name,
            privilege=privilege,
            template_backup=[],
            access_status="ACTIVE" if matched_member else "UNLINKED",
        )
        db.add(ident)
    else:
        if name and ident.member_id is None:
            ident.device_name = name
        ident.privilege = privilege
        if ident.member_id is None and privilege == 0:
            matched_member = db.scalar(
                select(Member).where(Member.user_code == pin, Member.is_archived.is_(False))
            )
            if matched_member is not None:
                ident.member_id = matched_member.id
                ident.access_status = "ACTIVE"
    db.flush()
    return 1


def _upsert_fingerprint_record(db: Session, device: BiometricDevice, kv: dict[str, str]) -> int:
    pin_str = kv.get("PIN") or kv.get("Pin") or ""
    if not pin_str.isdigit():
        return 0
    pin = int(pin_str)
    fid_str = kv.get("FID") or kv.get("Fid") or "0"
    fid = int(fid_str) if fid_str.isdigit() else 0
    size_str = kv.get("Size") or "0"
    size = int(size_str) if size_str.isdigit() else 0
    valid_str = kv.get("Valid") or "1"
    valid = int(valid_str) if valid_str.isdigit() else 1
    tmp = kv.get("TMP") or kv.get("Tmp") or ""

    device.highest_device_pin = max(device.highest_device_pin, pin)

    ident = db.scalar(
        select(BiometricIdentity).where(
            BiometricIdentity.device_id == device.id,
            BiometricIdentity.device_pin == pin,
        )
    )
    if ident is None:
        matched_member = db.scalar(
            select(Member).where(Member.user_code == pin, Member.is_archived.is_(False))
        )
        ident = BiometricIdentity(
            device_id=device.id,
            member_id=matched_member.id if matched_member else None,
            device_pin=pin,
            device_name="",
            privilege=0,
            template_backup=[],
            access_status="ACTIVE" if matched_member else "UNLINKED",
        )
        db.add(ident)
        db.flush()

    existing = [dict(item) for item in (ident.template_backup or []) if item.get("fid") != fid]
    existing.append({"fid": fid, "size": size or len(tmp), "valid": valid, "tmp": tmp})
    existing.sort(key=lambda item: int(item.get("fid", 0)))
    ident.template_backup = existing
    ident.has_fingerprint = True
    ident.finger_count = len(existing)
    if ident.member_id is not None and ident.access_status == "UNLINKED":
        ident.access_status = "ACTIVE"
    db.flush()
    return 1


def process_cdata_post(
    db: Session,
    device: BiometricDevice,
    table: str,
    raw_body: str,
) -> int:
    """Parse inbound ADMS ATTLOG/RTLOG/OPERLOG/USERINFO/FINGERTMP payloads."""
    table_upper = table.strip().upper()
    setting = get_or_create_settings(db)
    today = today_ist()
    processed = 0
    seen_attlogs: set[tuple[int, datetime]] = set()

    for raw_line in raw_body.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        if table_upper in ("ATTLOG", "RTLOG"):
            pin: int | None = None
            checked_utc: datetime | None = None
            verify_raw = "1"
            status_raw = "0"

            if "=" in line and ("PIN=" in line or "Pin=" in line):
                kv = _parse_kv_tokens(line)
                pin_s = kv.get("PIN") or kv.get("Pin") or ""
                if pin_s.isdigit():
                    pin = int(pin_s)
                checked_utc = _parse_ist_timestamp_to_utc(kv.get("Time") or kv.get("time") or "")
                verify_raw = kv.get("Verify") or kv.get("Verified") or "1"
                status_raw = kv.get("Status") or kv.get("Event") or "0"
            else:
                cols = line.split("\t")
                if len(cols) >= 2 and cols[0].strip().isdigit():
                    pin = int(cols[0].strip())
                    checked_utc = _parse_ist_timestamp_to_utc(cols[1])
                    if len(cols) >= 3:
                        status_raw = cols[2].strip()
                    if len(cols) >= 4:
                        verify_raw = cols[3].strip()

            if pin is None or checked_utc is None:
                continue

            if (pin, checked_utc) in seen_attlogs:
                processed += 1
                continue
            seen_attlogs.add((pin, checked_utc))

            device.highest_device_pin = max(device.highest_device_pin, pin)
            ident = db.scalar(
                select(BiometricIdentity).where(
                    BiometricIdentity.device_id == device.id,
                    BiometricIdentity.device_pin == pin,
                )
            )
            member = ident.member if ident else db.scalar(select(Member).where(Member.user_code == pin))

            dup = db.scalar(
                select(AttendanceLog).where(
                    AttendanceLog.device_id == device.id,
                    AttendanceLog.device_pin == pin,
                    AttendanceLog.checked_in_at == checked_utc,
                )
            )
            if dup is not None:
                processed += 1
                continue

            verify_status = "ALLOWED"
            if member is not None:
                allowed, _, _ = compute_member_access_window(db, member, device, setting, today=today)
                if not allowed:
                    verify_status = "DENIED"
            elif status_raw in ("255", "DENIED", "EXPIRED"):
                verify_status = "DENIED"

            db.add(
                AttendanceLog(
                    device_id=device.id,
                    member_id=member.id if member else None,
                    device_pin=pin,
                    checked_in_at=checked_utc,
                    verify_mode=_map_verify_mode(verify_raw),
                    verify_status=verify_status,
                    raw_line=line[:500],
                )
            )
            processed += 1

        elif table_upper in ("OPERLOG", "USERINFO", "USER", "FINGERTMP", "BIODATA"):
            if line.startswith("USER ") or table_upper in ("USERINFO", "USER"):
                body_part = line[5:].strip() if line.startswith("USER ") else line
                processed += _upsert_device_user_record(db, device, _parse_kv_tokens(body_part))
            elif line.startswith("FP ") or table_upper in ("FINGERTMP", "BIODATA"):
                body_part = line[3:].strip() if line.startswith("FP ") else line
                processed += _upsert_fingerprint_record(db, device, _parse_kv_tokens(body_part))
            elif line.startswith("OPLOG "):
                processed += 1

    db.flush()
    return processed


def record_raw_protocol_log(
    db: Session,
    device_sn: str,
    method: str,
    path: str,
    query_string: str,
    body_preview: str,
    response_preview: str,
) -> None:
    """Append to capped 50-entry diagnostic protocol buffer."""
    db.add(
        BiometricRawLog(
            device_sn=device_sn[:80],
            method=method[:10],
            path=path[:120],
            query_string=query_string[:500],
            body_preview=body_preview[:1000],
            response_preview=response_preview[:1000],
        )
    )
    db.flush()
    cutoff_id = db.scalar(
        select(BiometricRawLog.id)
        .order_by(BiometricRawLog.id.desc())
        .offset(MAX_RAW_LOGS)
        .limit(1)
    )
    if cutoff_id is not None:
        db.execute(delete(BiometricRawLog).where(BiometricRawLog.id <= cutoff_id))
