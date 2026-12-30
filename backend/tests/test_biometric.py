"""Tests for Realtime RS9n ADMS protocol, bidirectional onboarding, expiry/grace/freeze blocking, and check-ins."""

from datetime import timedelta
from pathlib import Path
import sqlite3

from alembic import command
from alembic.config import Config
from sqlalchemy import select

from app.config import get_config
from app.models import AttendanceLog, BiometricCommand, BiometricDevice, BiometricIdentity, User
from app.services.biometric import run_daily_biometric_expiry_sweep
from app.services.membership import today_ist
from tests.conftest import auth_headers


def test_migration_0005_biometric_tables_reversible(tmp_path: Path):
    db_file = tmp_path / "mig_0005.db"
    alembic_ini = Path(__file__).resolve().parent.parent / "alembic.ini"
    cfg = Config(str(alembic_ini))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_file.as_posix()}")

    command.upgrade(cfg, "head")
    with sqlite3.connect(db_file) as conn:
        tables = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        assert {
            "biometric_devices",
            "biometric_identities",
            "biometric_commands",
            "attendance_logs",
            "biometric_raw_logs",
        }.issubset(tables)

    command.downgrade(cfg, "0004_optional_member_phone")
    with sqlite3.connect(db_file) as conn:
        tables_after = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        assert "biometric_devices" not in tables_after


def test_rs9n_adms_lifecycle_sync_enroll_block_and_checkins(client, db_session, monkeypatch):
    owner_hdrs = auth_headers(client, "owner", "owner123")
    staff_hdrs = auth_headers(client, "desk", "staff123")
    monkeypatch.setenv("BIOMETRIC_RELAY_SECRET", "relay-secret-123")
    get_config.cache_clear()

    try:
        # 1. Owner configures RS9n device via UI settings API
        dev_resp = client.put(
            "/api/biometric/device",
            headers=owner_hdrs,
            json={
                "name": "Main Gate RS9n",
                "serial_number": "RS9N001",
                "is_active": True,
                "auto_sync_enabled": True,
                "block_expired_enabled": True,
                "honor_grace_period": True,
                "adms_date_format": "ISO_DATETIME",
                "adms_block_mode": "BOTH",
                "sync_interval_sec": 10,
                "default_finger_id": 0,
                "enroll_retry_count": 3,
            },
        )
        assert dev_resp.status_code == 200
        assert dev_resp.json()["relay_secret_configured"] is True

        # Relay secret is enforced on /iclock/*
        assert client.get("/iclock/cdata?SN=RS9N001").status_code == 403
        hs = client.get(
            "/iclock/cdata?SN=RS9N001&pushver=2.4.1",
            headers={"X-Relay-Secret": "relay-secret-123"},
        )
        assert hs.status_code == 200
        assert "TimeZone=330" in hs.text
        assert "Realtime=1" in hs.text

        # 2. Add a new member -> automatically queues ADMS USERINFO sync with validity dates
        plans = client.get("/api/plans", headers=owner_hdrs).json()
        monthly = next(p for p in plans if p["name"] == "Monthly")
        today = today_ist()
        m_resp = client.post(
            "/api/members",
            headers=staff_hdrs,
            json={
                "full_name": "Arjun Gate",
                "user_code": 187,
                "plan_id": monthly["id"],
                "start_date": today.isoformat(),
                "end_date": (today + timedelta(days=29)).isoformat(),
                "amount_paid": 1000,
                "method": "UPI",
            },
        )
        assert m_resp.status_code == 201
        m_id = m_resp.json()["id"]

        # Queue remote fingerprint enrollment (STAFF allowed)
        enroll_resp = client.post(
            f"/api/biometric/members/{m_id}/enroll",
            headers=staff_hdrs,
            json={"finger_id": 0},
        )
        assert enroll_resp.status_code == 200

        # RS9n polls /iclock/getrequest -> receives SYNC_USER and ENROLL_FP commands
        poll1 = client.get(
            "/iclock/getrequest?SN=RS9N001",
            headers={"X-Relay-Secret": "relay-secret-123"},
        )
        assert poll1.status_code == 200
        assert "DATA UPDATE USERINFO PIN=187" in poll1.text
        assert "Disable=0" in poll1.text
        assert "ENROLL_FP PIN=187" in poll1.text

        # Extract command IDs and send device acks
        cmd_ids = [
            int(line.split(":")[1])
            for line in poll1.text.strip().splitlines()
            if line.startswith("C:")
        ]
        ack_body = "\n".join(f"ID={cid}&Return=0&CMD=DATA" for cid in cmd_ids)
        ack_resp = client.post(
            "/iclock/devicecmd?SN=RS9N001",
            headers={"X-Relay-Secret": "relay-secret-123"},
            content=ack_body,
        )
        assert ack_resp.status_code == 200

        # Identity is now ACTIVE
        bio_detail = client.get(f"/api/biometric/members/{m_id}", headers=staff_hdrs).json()
        assert bio_detail["identity"]["access_status"] == "ACTIVE"

        # 3. Freeze member -> immediately queues BLOCK_USER (Disable=1)
        assert client.post(f"/api/members/{m_id}/freeze", headers=staff_hdrs).status_code == 200
        poll2 = client.get(
            "/iclock/getrequest?SN=RS9N001",
            headers={"X-Relay-Secret": "relay-secret-123"},
        )
        assert "Disable=1" in poll2.text
        assert "StartDatetime=2000-01-01" in poll2.text

        # Unfreeze -> immediately restores ACTIVE validity
        assert client.post(f"/api/members/{m_id}/unfreeze", headers=staff_hdrs).status_code == 200
        poll3 = client.get(
            "/iclock/getrequest?SN=RS9N001",
            headers={"X-Relay-Secret": "relay-secret-123"},
        )
        assert "Disable=0" in poll3.text

        # 4. Inbound ATTLOG check-in (idempotent) and OPERLOG unlinked user + template backup
        ts_str = f"{today.isoformat()} 07:30:00"
        att_resp = client.post(
            "/iclock/cdata?SN=RS9N001&table=ATTLOG",
            headers={"X-Relay-Secret": "relay-secret-123"},
            content=f"187\t{ts_str}\t0\t1\n187\t{ts_str}\t0\t1\n",
        )
        assert att_resp.status_code == 200
        checkins = client.get(
            f"/api/biometric/checkins?date={today.isoformat()}", headers=staff_hdrs
        ).json()
        assert len(checkins) == 1
        assert checkins[0]["member_id"] == m_id
        assert checkins[0]["verify_status"] == "ALLOWED"

        # Unlinked RS9n user #188 + Admin RFID #1 (Pri=14) pushed via OPERLOG
        op_body = (
            "USER PIN=188\tName=Walkin Biometric\tPri=0\n"
            "FP PIN=188\tFID=0\tSize=12\tValid=1\tTMP=AAAA1111BBBB\n"
            "USER PIN=1\tName=Owner RFID\tPri=14\n"
        )
        op_resp = client.post(
            "/iclock/cdata?SN=RS9N001&table=OPERLOG",
            headers={"X-Relay-Secret": "relay-secret-123"},
            content=op_body,
        )
        assert op_resp.status_code == 200

        # Unlinked inbox shows #188 (and NEVER Admin #1)
        unlinked = client.get("/api/biometric/unlinked", headers=staff_hdrs).json()
        assert [u["device_pin"] for u in unlinked] == [188]
        assert unlinked[0]["finger_count"] == 1

        # Next suggested #User ID skips past #188 -> 189
        assert client.get("/api/members/next-code", headers=staff_hdrs).json()["next_user_code"] == 189

        # Daily expiry sweep blocks members expired past grace period
        sweep = run_daily_biometric_expiry_sweep(db_session, today=today + timedelta(days=45))
        assert sweep["blocked"] >= 1
    finally:
        get_config.cache_clear()
