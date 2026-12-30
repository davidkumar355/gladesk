"""Authenticated biometric device management, member enrollment, check-ins, and unlinked inbox APIs."""

from datetime import date, datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit import record_audit
from app.auth import get_current_user, require_owner
from app.config import get_config
from app.database import get_db
from app.models import (
    AttendanceLog,
    BiometricCommand,
    BiometricDevice,
    BiometricIdentity,
    BiometricRawLog,
    Member,
    User,
)
from app.schemas import (
    AttendanceLogOut,
    BiometricCommandOut,
    BiometricDeviceOut,
    BiometricDeviceUpdate,
    BiometricEnrollRequest,
    BiometricIdentityOut,
    BiometricMemberSummaryOut,
    BiometricRawLogOut,
    BiometricStatusOut,
    LinkBiometricUserRequest,
)
from app.services.biometric import (
    get_primary_device,
    is_device_online,
    queue_member_sync,
    queue_remote_enroll,
)
from app.services.membership import IST, today_ist

router = APIRouter(prefix="/api/biometric", tags=["biometric"])


def _serialize_device(device: BiometricDevice) -> BiometricDeviceOut:
    return BiometricDeviceOut(
        id=device.id,
        name=device.name,
        serial_number=device.serial_number,
        is_active=device.is_active,
        is_online=is_device_online(device),
        last_seen_at=device.last_seen_at,
        firmware_info=device.firmware_info,
        highest_device_pin=device.highest_device_pin,
        auto_sync_enabled=device.auto_sync_enabled,
        block_expired_enabled=device.block_expired_enabled,
        honor_grace_period=device.honor_grace_period,
        adms_date_format=device.adms_date_format,  # type: ignore[arg-type]
        adms_block_mode=device.adms_block_mode,  # type: ignore[arg-type]
        sync_interval_sec=device.sync_interval_sec,
        default_finger_id=device.default_finger_id,
        enroll_retry_count=device.enroll_retry_count,
        relay_secret_configured=bool(get_config().biometric_relay_secret.strip()),
    )


def _serialize_identity(ident: BiometricIdentity) -> BiometricIdentityOut:
    return BiometricIdentityOut(
        id=ident.id,
        device_id=ident.device_id,
        member_id=ident.member_id,
        member_name=ident.member.full_name if ident.member else None,
        device_pin=ident.device_pin,
        device_name=ident.device_name,
        privilege=ident.privilege,
        has_fingerprint=ident.has_fingerprint,
        finger_count=ident.finger_count,
        access_status=ident.access_status,
        valid_from=ident.valid_from,
        valid_until=ident.valid_until,
        last_synced_at=ident.last_synced_at,
        sync_error=ident.sync_error,
        updated_at=ident.updated_at,
    )


@router.get("/status", response_model=BiometricStatusOut)
def get_biometric_status(
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    """Summary widget status for Dashboard & Header."""
    device = get_primary_device(db, active_only=False)
    if device is None:
        return BiometricStatusOut(device_configured=False, device_online=False)

    today = today_ist()
    start_utc = datetime.combine(today, datetime.min.time(), tzinfo=IST).astimezone(timezone.utc)
    end_utc = start_utc + timedelta(days=1)

    pending_cnt = (
        db.scalar(
            select(func.count(BiometricCommand.id)).where(
                BiometricCommand.device_id == device.id,
                BiometricCommand.status.in_(["PENDING", "SENT"]),
            )
        )
        or 0
    )
    failed_cnt = (
        db.scalar(
            select(func.count(BiometricCommand.id)).where(
                BiometricCommand.device_id == device.id,
                BiometricCommand.status == "FAILED",
            )
        )
        or 0
    )
    unlinked_cnt = (
        db.scalar(
            select(func.count(BiometricIdentity.id)).where(
                BiometricIdentity.device_id == device.id,
                BiometricIdentity.member_id.is_(None),
                BiometricIdentity.privilege == 0,
            )
        )
        or 0
    )
    checkins_cnt = (
        db.scalar(
            select(func.count(AttendanceLog.id)).where(
                AttendanceLog.device_id == device.id,
                AttendanceLog.checked_in_at >= start_utc,
                AttendanceLog.checked_in_at < end_utc,
            )
        )
        or 0
    )

    return BiometricStatusOut(
        device_configured=True,
        device_online=is_device_online(device),
        device_name=device.name,
        serial_number=device.serial_number,
        last_seen_at=device.last_seen_at,
        pending_commands=pending_cnt,
        failed_commands=failed_cnt,
        unlinked_users=unlinked_cnt,
        today_checkins=checkins_cnt,
    )


@router.get("/device", response_model=BiometricDeviceOut | None)
def get_biometric_device(
    _: Annotated[User, Depends(require_owner)],
    db: Annotated[Session, Depends(get_db)],
):
    """Get configured Realtime RS9n settings (OWNER only)."""
    device = get_primary_device(db, active_only=False)
    return _serialize_device(device) if device else None


@router.put("/device", response_model=BiometricDeviceOut)
def upsert_biometric_device(
    payload: BiometricDeviceUpdate,
    owner: Annotated[User, Depends(require_owner)],
    db: Annotated[Session, Depends(get_db)],
):
    """Create or update Realtime RS9n configuration and protocol toggles from UI (OWNER only)."""
    sn = payload.serial_number.strip()
    device = get_primary_device(db, active_only=False)
    if device is None:
        device = BiometricDevice(
            name=payload.name.strip(),
            serial_number=sn,
            is_active=payload.is_active,
            auto_sync_enabled=payload.auto_sync_enabled,
            block_expired_enabled=payload.block_expired_enabled,
            honor_grace_period=payload.honor_grace_period,
            adms_date_format=payload.adms_date_format,
            adms_block_mode=payload.adms_block_mode,
            sync_interval_sec=payload.sync_interval_sec,
            default_finger_id=payload.default_finger_id,
            enroll_retry_count=payload.enroll_retry_count,
        )
        db.add(device)
    else:
        device.name = payload.name.strip()
        device.serial_number = sn
        device.is_active = payload.is_active
        device.auto_sync_enabled = payload.auto_sync_enabled
        device.block_expired_enabled = payload.block_expired_enabled
        device.honor_grace_period = payload.honor_grace_period
        device.adms_date_format = payload.adms_date_format
        device.adms_block_mode = payload.adms_block_mode
        device.sync_interval_sec = payload.sync_interval_sec
        device.default_finger_id = payload.default_finger_id
        device.enroll_retry_count = payload.enroll_retry_count

    db.flush()
    record_audit(
        db,
        owner.id,
        "UPDATE_BIOMETRIC_DEVICE",
        "biometric_device",
        device.id,
        {"serial_number": sn, "is_active": device.is_active},
    )
    db.commit()
    db.refresh(device)
    return _serialize_device(device)


@router.post("/device/pull-users", response_model=BiometricCommandOut)
def pull_users_from_device(
    owner: Annotated[User, Depends(require_owner)],
    db: Annotated[Session, Depends(get_db)],
):
    """Queue ADMS commands to request existing RS9n users and fingerprint templates (OWNER only)."""
    device = get_primary_device(db, active_only=True)
    if device is None:
        raise HTTPException(status_code=400, detail="No active RS9n device configured.")

    cmd_users = BiometricCommand(
        device_id=device.id,
        command_type="PULL_USERS",
        payload_text="DATA QUERY USERINFO",
        status="PENDING",
    )
    cmd_fps = BiometricCommand(
        device_id=device.id,
        command_type="PULL_TEMPLATES",
        payload_text="DATA QUERY FINGERTMP",
        status="PENDING",
    )
    db.add(cmd_users)
    db.add(cmd_fps)
    db.flush()
    record_audit(db, owner.id, "BIOMETRIC_PULL_USERS", "biometric_device", device.id, {})
    db.commit()
    db.refresh(cmd_users)
    return BiometricCommandOut(
        id=cmd_users.id,
        device_id=cmd_users.device_id,
        member_id=None,
        member_name=None,
        command_type=cmd_users.command_type,
        payload_text=cmd_users.payload_text,
        status=cmd_users.status,
        attempts=cmd_users.attempts,
        created_at=cmd_users.created_at,
        sent_at=cmd_users.sent_at,
        acked_at=cmd_users.acked_at,
        result_code=cmd_users.result_code,
        error_message=cmd_users.error_message,
    )


@router.post("/device/sync-all")
def sync_all_members_to_device(
    owner: Annotated[User, Depends(require_owner)],
    db: Annotated[Session, Depends(get_db)],
):
    """Re-queue ADMS sync/block commands for all non-archived members (OWNER only)."""
    device = get_primary_device(db, active_only=True)
    if device is None:
        raise HTTPException(status_code=400, detail="No active RS9n device configured.")

    members = db.scalars(select(Member).where(Member.is_archived.is_(False))).all()
    queued = 0
    skipped_admin = 0
    for m in members:
        try:
            queue_member_sync(db, m, device=device, actor_user_id=None, trigger="SYNC_ALL")
            queued += 1
        except HTTPException:
            skipped_admin += 1

    record_audit(
        db,
        owner.id,
        "BIOMETRIC_SYNC_ALL",
        "biometric_device",
        device.id,
        {"queued": queued, "skipped": skipped_admin},
    )
    db.commit()
    return {"queued": queued, "skipped": skipped_admin}


@router.post("/device/sync-time", response_model=BiometricCommandOut)
def sync_device_clock(
    owner: Annotated[User, Depends(require_owner)],
    db: Annotated[Session, Depends(get_db)],
):
    """Queue ADMS clock/timezone sync command to IST (OWNER only)."""
    device = get_primary_device(db, active_only=True)
    if device is None:
        raise HTTPException(status_code=400, detail="No active RS9n device configured.")

    now_ist = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S")
    cmd = BiometricCommand(
        device_id=device.id,
        command_type="SYNC_TIME",
        payload_text=f"SET OPTION DateTime={now_ist}\tTimeZone=330",
        status="PENDING",
    )
    db.add(cmd)
    db.flush()
    record_audit(db, owner.id, "BIOMETRIC_SYNC_TIME", "biometric_device", device.id, {"ist": now_ist})
    db.commit()
    db.refresh(cmd)
    return BiometricCommandOut(
        id=cmd.id,
        device_id=cmd.device_id,
        member_id=None,
        member_name=None,
        command_type=cmd.command_type,
        payload_text=cmd.payload_text,
        status=cmd.status,
        attempts=cmd.attempts,
        created_at=cmd.created_at,
        sent_at=cmd.sent_at,
        acked_at=cmd.acked_at,
        result_code=cmd.result_code,
        error_message=cmd.error_message,
    )


@router.get("/members/{member_id}", response_model=BiometricMemberSummaryOut)
def get_member_biometric_summary(
    member_id: int,
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    """Fetch a member's RS9n access status and recent check-ins."""
    member = db.get(Member, member_id)
    if member is None:
        raise HTTPException(status_code=404, detail="Member not found.")

    device = get_primary_device(db, active_only=False)
    if device is None:
        return BiometricMemberSummaryOut(device_configured=False, device_online=False)

    ident = db.scalar(
        select(BiometricIdentity).where(
            BiometricIdentity.device_id == device.id,
            BiometricIdentity.member_id == member.id,
        )
    )
    logs = db.scalars(
        select(AttendanceLog)
        .where(AttendanceLog.device_id == device.id, AttendanceLog.member_id == member.id)
        .order_by(AttendanceLog.checked_in_at.desc())
        .limit(15)
    ).all()

    return BiometricMemberSummaryOut(
        device_configured=True,
        device_online=is_device_online(device),
        identity=_serialize_identity(ident) if ident else None,
        recent_checkins=[
            AttendanceLogOut(
                id=l.id,
                device_id=l.device_id,
                member_id=l.member_id,
                member_name=member.full_name,
                member_user_code=member.user_code,
                device_pin=l.device_pin,
                checked_in_at=l.checked_in_at,
                verify_mode=l.verify_mode,
                verify_status=l.verify_status,
            )
            for l in logs
        ],
    )


@router.post("/members/{member_id}/sync", response_model=BiometricIdentityOut)
def sync_single_member_biometric(
    member_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    """Immediately queue current access window (active/blocked) for a member."""
    member = db.get(Member, member_id)
    if member is None:
        raise HTTPException(status_code=404, detail="Member not found.")
    ident = queue_member_sync(db, member, actor_user_id=current_user.id, trigger="MANUAL_SYNC")
    if ident is None:
        raise HTTPException(status_code=400, detail="No active RS9n device configured.")
    db.commit()
    db.refresh(ident)
    return _serialize_identity(ident)


@router.post("/members/{member_id}/enroll", response_model=BiometricIdentityOut)
def enroll_member_biometric(
    member_id: int,
    payload: BiometricEnrollRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    """Queue remote fingerprint enrollment prompt (ENROLL_FP) on RS9n for a member."""
    member = db.get(Member, member_id)
    if member is None:
        raise HTTPException(status_code=404, detail="Member not found.")
    ident, _cmd = queue_remote_enroll(
        db, member=member, finger_id=payload.finger_id, actor_user_id=current_user.id
    )
    db.commit()
    db.refresh(ident)
    return _serialize_identity(ident)


@router.get("/unlinked", response_model=list[BiometricIdentityOut])
def list_unlinked_biometric_users(
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    """List normal RS9n users (Pri=0) not yet linked to a GlaDesk member."""
    device = get_primary_device(db, active_only=False)
    if device is None:
        return []
    rows = db.scalars(
        select(BiometricIdentity)
        .where(
            BiometricIdentity.device_id == device.id,
            BiometricIdentity.member_id.is_(None),
            BiometricIdentity.privilege == 0,
        )
        .order_by(BiometricIdentity.device_pin.asc())
    ).all()
    return [_serialize_identity(r) for r in rows]


@router.post("/unlinked/{identity_id}/link", response_model=BiometricIdentityOut)
def link_biometric_user_to_member(
    identity_id: int,
    payload: LinkBiometricUserRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    """Link an unlinked RS9n #User ID to an existing GlaDesk member and sync dates."""
    ident = db.get(BiometricIdentity, identity_id)
    if ident is None:
        raise HTTPException(status_code=404, detail="Biometric user record not found.")
    if ident.privilege != 0:
        raise HTTPException(status_code=409, detail="Admin profiles on the RS9n cannot be linked.")

    member = db.get(Member, payload.member_id)
    if member is None:
        raise HTTPException(status_code=404, detail="Target member not found.")

    other_code = db.scalar(
        select(Member).where(Member.user_code == ident.device_pin, Member.id != member.id)
    )
    if other_code is not None:
        raise HTTPException(
            status_code=409,
            detail=f"User ID #{ident.device_pin} is already assigned to {other_code.full_name}.",
        )

    member.user_code = ident.device_pin
    ident.member_id = member.id
    db.flush()

    queue_member_sync(
        db,
        member,
        device=ident.device,
        actor_user_id=current_user.id,
        trigger="LINK_UNLINKED",
    )
    db.commit()
    db.refresh(ident)
    return _serialize_identity(ident)


@router.get("/checkins", response_model=list[AttendanceLogOut])
def list_biometric_checkins(
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    target_date: date | None = Query(default=None, alias="date"),
    limit: int = Query(default=100, ge=1, le=500),
):
    """List RS9n check-ins for a given IST date (default today)."""
    ref_date = target_date or today_ist()
    start_utc = datetime.combine(ref_date, datetime.min.time(), tzinfo=IST).astimezone(timezone.utc)
    end_utc = start_utc + timedelta(days=1)

    logs = db.scalars(
        select(AttendanceLog)
        .where(
            AttendanceLog.checked_in_at >= start_utc,
            AttendanceLog.checked_in_at < end_utc,
        )
        .order_by(AttendanceLog.checked_in_at.desc())
        .limit(limit)
    ).all()

    return [
        AttendanceLogOut(
            id=l.id,
            device_id=l.device_id,
            member_id=l.member_id,
            member_name=l.member.full_name if l.member else None,
            member_user_code=l.member.user_code if l.member else None,
            device_pin=l.device_pin,
            checked_in_at=l.checked_in_at,
            verify_mode=l.verify_mode,
            verify_status=l.verify_status,
        )
        for l in logs
    ]


@router.get("/commands", response_model=list[BiometricCommandOut])
def list_biometric_commands(
    _: Annotated[User, Depends(require_owner)],
    db: Annotated[Session, Depends(get_db)],
    limit: int = Query(default=50, ge=1, le=200),
):
    """View recent outbound ADMS commands queued for the RS9n (OWNER only)."""
    cmds = db.scalars(
        select(BiometricCommand).order_by(BiometricCommand.id.desc()).limit(limit)
    ).all()
    member_ids = {c.member_id for c in cmds if c.member_id is not None}
    names = (
        {
            m.id: m.full_name
            for m in db.scalars(select(Member).where(Member.id.in_(member_ids))).all()
        }
        if member_ids
        else {}
    )
    return [
        BiometricCommandOut(
            id=c.id,
            device_id=c.device_id,
            member_id=c.member_id,
            member_name=names.get(c.member_id) if c.member_id else None,
            command_type=c.command_type,
            payload_text=c.payload_text,
            status=c.status,
            attempts=c.attempts,
            created_at=c.created_at,
            sent_at=c.sent_at,
            acked_at=c.acked_at,
            result_code=c.result_code,
            error_message=c.error_message,
        )
        for c in cmds
    ]


@router.post("/commands/{cmd_id}/retry", response_model=BiometricCommandOut)
def retry_biometric_command(
    cmd_id: int,
    owner: Annotated[User, Depends(require_owner)],
    db: Annotated[Session, Depends(get_db)],
):
    """Reset a SENT/FAILED command back to PENDING so the RS9n retries it (OWNER only)."""
    cmd = db.get(BiometricCommand, cmd_id)
    if cmd is None:
        raise HTTPException(status_code=404, detail="Command not found.")
    cmd.status = "PENDING"
    cmd.error_message = None
    record_audit(db, owner.id, "BIOMETRIC_RETRY_COMMAND", "biometric_command", cmd.id, {})
    db.commit()
    db.refresh(cmd)
    m = db.get(Member, cmd.member_id) if cmd.member_id else None
    return BiometricCommandOut(
        id=cmd.id,
        device_id=cmd.device_id,
        member_id=cmd.member_id,
        member_name=m.full_name if m else None,
        command_type=cmd.command_type,
        payload_text=cmd.payload_text,
        status=cmd.status,
        attempts=cmd.attempts,
        created_at=cmd.created_at,
        sent_at=cmd.sent_at,
        acked_at=cmd.acked_at,
        result_code=cmd.result_code,
        error_message=cmd.error_message,
    )


@router.get("/debug-logs", response_model=list[BiometricRawLogOut])
def list_biometric_debug_logs(
    _: Annotated[User, Depends(require_owner)],
    db: Annotated[Session, Depends(get_db)],
):
    """Return last 50 raw /iclock/* exchanges for UI Protocol Inspector (OWNER only)."""
    rows = db.scalars(select(BiometricRawLog).order_by(BiometricRawLog.id.desc()).limit(50)).all()
    return [
        BiometricRawLogOut(
            id=r.id,
            device_sn=r.device_sn,
            method=r.method,
            path=r.path,
            query_string=r.query_string,
            body_preview=r.body_preview,
            response_preview=r.response_preview,
            created_at=r.created_at,
        )
        for r in rows
    ]
