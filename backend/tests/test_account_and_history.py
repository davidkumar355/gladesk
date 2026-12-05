"""Comprehensive tests for Update 1 (Account/Staff), Update 2 (Migration/History/Edit/Void), and Update 3 (Reports)."""

from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import sqlite3

from alembic import command
from alembic.config import Config
import pytest
from sqlalchemy import select

from app.auth import hash_password
from app.models import AuditLog, Member, Membership, Payment, Plan, ReminderLog, Setting, User
from app.services.history import apply_history_edit
from app.services.membership import today_ist
from app.services.reminders import generate_daily_reminders
from app.schemas import HistoryEditRequest
from tests.conftest import auth_headers


# --- UPDATE 1: ACCOUNT & STAFF MANAGEMENT ---


def test_username_uniqueness_is_case_insensitive(client):
    owner_hdrs = auth_headers(client, "owner", "owner123")
    staff_hdrs = auth_headers(client, "desk", "staff123")

    # Staff cannot take 'OWNER' (case-insensitive collision with 'owner')
    resp = client.patch(
        "/api/account/username",
        headers=staff_hdrs,
        json={"new_username": "OWNER", "current_password": "staff123"},
    )
    assert resp.status_code == 409

    # Owner cannot create a staff user with 'Desk'
    resp2 = client.post(
        "/api/users",
        headers=owner_hdrs,
        json={"name": "Another Desk", "username": "Desk", "password": "password123", "role": "STAFF"},
    )
    assert resp2.status_code == 409

    # Valid mixed-case username normalizes to lowercase and logs in case-insensitively
    ok = client.patch(
        "/api/account/username",
        headers=staff_hdrs,
        json={"new_username": "Desk.Front1", "current_password": "staff123"},
    )
    assert ok.status_code == 200
    assert ok.json()["user"]["username"] == "desk.front1"

    login_upper = client.post(
        "/api/auth/login",
        json={"username": "DESK.FRONT1", "password": "staff123"},
    )
    assert login_upper.status_code == 200


def test_wrong_current_password_counts_toward_15m_lockout(client):
    staff_hdrs = auth_headers(client, "desk", "staff123")

    for _ in range(5):
        r = client.patch(
            "/api/account/password",
            headers=staff_hdrs,
            json={"current_password": "wrong-password", "new_password": "newpass123"},
        )
        assert r.status_code == 400

    # 6th attempt is locked out for 15 minutes even with the RIGHT current password
    locked = client.patch(
        "/api/account/username",
        headers=staff_hdrs,
        json={"new_username": "desk_new", "current_password": "staff123"},
    )
    assert locked.status_code == 429


def test_password_change_invalidates_old_token_and_keeps_current_session(client):
    token1_hdrs = auth_headers(client, "desk", "staff123")
    token2_hdrs = auth_headers(client, "desk", "staff123")

    res = client.patch(
        "/api/account/password",
        headers=token1_hdrs,
        json={"current_password": "staff123", "new_password": "NewStrongPass99"},
    )
    assert res.status_code == 200
    fresh_token = res.json()["access_token"]
    fresh_hdrs = {"Authorization": f"Bearer {fresh_token}"}

    # Both previous tokens (including token1 and token2 from another device) are now invalid
    assert client.get("/api/auth/me", headers=token1_hdrs).status_code == 401
    assert client.get("/api/auth/me", headers=token2_hdrs).status_code == 401

    # Fresh token returned on password change keeps current session signed in
    assert client.get("/api/auth/me", headers=fresh_hdrs).status_code == 200
    assert client.get("/api/dashboard", headers=fresh_hdrs).status_code == 200


def test_must_change_password_forces_change_before_any_other_action(client, db_session):
    owner_hdrs = auth_headers(client, "owner", "owner123")
    staff = db_session.scalar(select(User).where(User.username == "desk"))

    # Owner resets staff password -> sets must_change_password = True
    reset_resp = client.post(
        f"/api/users/{staff.id}/reset-password",
        headers=owner_hdrs,
        json={"temporary_password": "TempPass123"},
    )
    assert reset_resp.status_code == 200
    assert reset_resp.json()["must_change_password"] is True

    staff_hdrs = auth_headers(client, "desk", "TempPass123")

    # Blocked from dashboard and members until password is changed
    dash_resp = client.get("/api/dashboard", headers=staff_hdrs)
    assert dash_resp.status_code == 403
    assert dash_resp.json()["detail"]["code"] == "MUST_CHANGE_PASSWORD"
    assert client.get("/api/members", headers=staff_hdrs).status_code == 403

    # Allowed to fetch /api/auth/me and change password
    assert client.get("/api/auth/me", headers=staff_hdrs).json()["must_change_password"] is True
    change_resp = client.patch(
        "/api/account/password",
        headers=staff_hdrs,
        json={"current_password": "TempPass123", "new_password": "StaffPermanent99"},
    )
    assert change_resp.status_code == 200
    new_hdrs = {"Authorization": f"Bearer {change_resp.json()['access_token']}"}
    assert change_resp.json()["user"]["must_change_password"] is False
    assert client.get("/api/dashboard", headers=new_hdrs).status_code == 200


def test_cannot_deactivate_self_or_last_active_owner(client, db_session):
    owner_hdrs = auth_headers(client, "owner", "owner123")
    owner = db_session.scalar(select(User).where(User.username == "owner"))
    staff = db_session.scalar(select(User).where(User.username == "desk"))

    # Cannot deactivate self
    self_resp = client.patch(
        f"/api/users/{owner.id}",
        headers=owner_hdrs,
        json={"is_active": False},
    )
    assert self_resp.status_code == 400

    # Cannot demote the last active OWNER
    demote_resp = client.patch(
        f"/api/users/{owner.id}",
        headers=owner_hdrs,
        json={"role": "STAFF"},
    )
    assert demote_resp.status_code == 400

    # Can deactivate and reactivate staff; deactivated staff cannot log in
    deact = client.patch(
        f"/api/users/{staff.id}",
        headers=owner_hdrs,
        json={"is_active": False},
    )
    assert deact.status_code == 200
    assert deact.json()["is_active"] is False
    assert client.post("/api/auth/login", json={"username": "desk", "password": "staff123"}).status_code == 401

    react = client.patch(
        f"/api/users/{staff.id}",
        headers=owner_hdrs,
        json={"is_active": True},
    )
    assert react.status_code == 200
    assert react.json()["is_active"] is True


# --- UPDATE 2 & 3: MIGRATION BACKFILL, HISTORY, EDIT/VOID & REPORTS ---


def test_migration_0002_backfill_and_downgrade_reversibility(tmp_path: Path):
    db_file = tmp_path / "mig_test.db"
    alembic_ini = Path(__file__).resolve().parent.parent / "alembic.ini"
    cfg = Config(str(alembic_ini))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_file.as_posix()}")

    # 1. Start at 0001_initial_schema
    command.upgrade(cfg, "0001_initial_schema")

    # 2. Populate realistic 0001 data (owner, staff, member with 2 memberships: 1 with payment from staff, 1 without payment)
    with sqlite3.connect(db_file) as conn:
        conn.execute(
            "INSERT INTO users (id, name, username, password_hash, role, is_active) VALUES (1, 'Owner', 'owner', 'h', 'OWNER', 1)"
        )
        conn.execute(
            "INSERT INTO users (id, name, username, password_hash, role, is_active) VALUES (2, 'Desk', 'desk', 'h', 'STAFF', 1)"
        )
        conn.execute(
            "INSERT INTO plans (id, name, duration_days, price, is_active) VALUES (1, 'Monthly', 30, 1000, 1)"
        )
        conn.execute(
            "INSERT INTO members (id, full_name, phone, joined_on, notes, whatsapp_opt_in, is_archived, created_at, updated_at) "
            "VALUES (1, 'Migrated Member', '+919800000001', '2026-10-01', '', 1, 0, '2026-10-01T00:00:00Z', '2026-10-01T00:00:00Z')"
        )
        conn.execute(
            "INSERT INTO memberships (id, member_id, plan_id, plan_name, duration_days, start_date, end_date, amount_due, created_at) "
            "VALUES (10, 1, 1, 'Monthly', 30, '2026-10-01', '2026-10-30', 1000, '2026-10-01T04:00:00Z')"
        )
        conn.execute(
            "INSERT INTO memberships (id, member_id, plan_id, plan_name, duration_days, start_date, end_date, amount_due, created_at) "
            "VALUES (11, 1, 1, 'Monthly', 30, '2026-10-31', '2026-11-29', 1000, '2026-10-31T04:00:00Z')"
        )
        # Only membership 10 has a payment (received_by staff=2); membership 11 has no payment
        conn.execute(
            "INSERT INTO payments (id, member_id, membership_id, amount_paid, method, paid_on, received_by, note) "
            "VALUES (100, 1, 10, 1000, 'UPI', '2026-10-01T04:00:00Z', 2, 'ok')"
        )
        conn.execute(
            "INSERT INTO reminders_log (id, member_id, membership_id, reminder_type, channel, status, attempts, generated_on) "
            "VALUES (200, 1, 11, 'EXPIRY_DAY', 'WHATSAPP_LINK', 'PENDING', 0, '2026-11-29')"
        )
        conn.commit()

    # 3. Upgrade to head (0002) and verify backfill
    command.upgrade(cfg, "head")
    with sqlite3.connect(db_file) as conn:
        m10 = conn.execute("SELECT created_by, event_type, note FROM memberships WHERE id = 10").fetchone()
        m11 = conn.execute("SELECT created_by, event_type, note FROM memberships WHERE id = 11").fetchone()
        r200 = conn.execute("SELECT target_end_date FROM reminders_log WHERE id = 200").fetchone()
        assert m10 == (2, "NEW_JOIN", "")
        assert m11 == (1, "RENEWAL", "backfilled")
        assert r200 == ("2026-11-29",)

    # 4. Downgrade back to 0001 and re-upgrade to confirm reversibility
    command.downgrade(cfg, "0001_initial_schema")
    command.upgrade(cfg, "head")
    with sqlite3.connect(db_file) as conn:
        count = conn.execute("SELECT COUNT(*) FROM memberships").fetchone()[0]
        assert count == 2


def test_created_by_event_type_history_permissions_and_by_staff_report(client, db_session):
    owner_hdrs = auth_headers(client, "owner", "owner123")
    staff_hdrs = auth_headers(client, "desk", "staff123")
    owner = db_session.scalar(select(User).where(User.username == "owner"))
    staff = db_session.scalar(select(User).where(User.username == "desk"))
    plans = client.get("/api/plans", headers=owner_hdrs).json()
    monthly = next(p for p in plans if p["name"] == "Monthly")

    # 1. Staff adds a member (NEW_JOIN, created_by=staff)
    m_resp = client.post(
        "/api/members",
        headers=staff_hdrs,
        json={
            "full_name": "Staff Created Member",
            "phone": "9811100001",
            "plan_id": monthly["id"],
            "amount_paid": 1000,
            "method": "UPI",
        },
    )
    assert m_resp.status_code == 201
    m_id = m_resp.json()["id"]
    first_mship_id = m_resp.json()["current_membership"]["id"]
    assert m_resp.json()["current_membership"]["event_type"] == "NEW_JOIN"
    assert m_resp.json()["current_membership"]["created_by"] == staff.id

    # 2. Owner renews that member (RENEWAL, created_by=owner)
    r_resp = client.post(
        f"/api/members/{m_id}/renew",
        headers=owner_hdrs,
        json={"plan_id": monthly["id"], "amount_paid": 1000, "method": "CASH"},
    )
    assert r_resp.status_code == 200
    second_mship_id = r_resp.json()["current_membership"]["id"]
    assert r_resp.json()["current_membership"]["event_type"] == "RENEWAL"
    assert r_resp.json()["current_membership"]["created_by"] == owner.id

    # 3. Bulk import records created_by and event_type
    today = today_ist()
    imp_resp = client.post(
        "/api/import/commit",
        headers=staff_hdrs,
        json={
            "rows": [
                {
                    "name": "Bulk Entry One",
                    "phone": "9811100002",
                    "plan_id": monthly["id"],
                    "plan_name": "Monthly",
                    "start_date": today.isoformat(),
                    "end_date": (today + timedelta(days=29)).isoformat(),
                    "amount_paid": 1000,
                }
            ]
        },
    )
    assert imp_resp.status_code == 200

    # 4. STAFF sees ONLY entries they created, and cannot open owner's entry detail
    staff_hist = client.get("/api/history", headers=staff_hdrs).json()
    assert staff_hist["staff_options"] == []
    assert len(staff_hist["items"]) == 2
    assert all(item["created_by"] == staff.id for item in staff_hist["items"])
    assert client.get(f"/api/history/{second_mship_id}", headers=staff_hdrs).status_code == 403

    # Member detail history for STAFF also hides owner's renewal
    staff_member_detail = client.get(f"/api/members/{m_id}", headers=staff_hdrs).json()
    assert len(staff_member_detail["history"]) == 1
    assert staff_member_detail["history"][0]["id"] == first_mship_id

    # 5. OWNER sees all 3 entries and accurate Reports -> By Staff
    owner_hist = client.get("/api/history", headers=owner_hdrs).json()
    assert owner_hist["summary"]["total_events"] == 3
    assert owner_hist["summary"]["new_members"] == 2
    assert owner_hist["summary"]["renewals"] == 1
    assert owner_hist["summary"]["total_collected"] == 3000

    reports = client.get("/api/reports", headers=owner_hdrs).json()
    by_staff_map = {row["user_id"]: row for row in reports["by_staff"]}
    assert by_staff_map[staff.id]["events"] == 2
    assert by_staff_map[staff.id]["total_collected"] == 2000
    assert by_staff_map[owner.id]["events"] == 1
    assert by_staff_map[owner.id]["total_collected"] == 1000


def test_staff_24h_edit_window_and_processed_by_restriction(client, db_session):
    owner_hdrs = auth_headers(client, "owner", "owner123")
    staff_hdrs = auth_headers(client, "desk", "staff123")
    owner = db_session.scalar(select(User).where(User.username == "owner"))
    plans = client.get("/api/plans", headers=staff_hdrs).json()
    monthly = next(p for p in plans if p["name"] == "Monthly")

    created = client.post(
        "/api/members",
        headers=staff_hdrs,
        json={
            "full_name": "Edit Window Member",
            "phone": "9811100011",
            "plan_id": monthly["id"],
            "amount_paid": 1000,
            "method": "UPI",
        },
    ).json()
    mship_id = created["current_membership"]["id"]

    # Staff cannot change processed_by even within 24h
    bad_proc = client.patch(
        f"/api/history/{mship_id}",
        headers=staff_hdrs,
        json={"processed_by": owner.id, "edit_reason": "Trying to reassign"},
    )
    assert bad_proc.status_code == 403

    # Backdate membership.created_at by 25 hours
    mship = db_session.get(Membership, mship_id)
    mship.created_at = datetime.now(timezone.utc) - timedelta(hours=25)
    db_session.commit()

    # Detail says disabled with exact message; PATCH returns 403 for STAFF
    detail = client.get(f"/api/history/{mship_id}", headers=staff_hdrs).json()
    assert detail["can_edit"] is False
    assert detail["edit_disabled_reason"] == "Ask the owner to edit this entry."

    staff_edit = client.patch(
        f"/api/history/{mship_id}",
        headers=staff_hdrs,
        json={"amount_paid": 1200, "edit_reason": "Late edit"},
    )
    assert staff_edit.status_code == 403

    # OWNER can still edit after 24h and edit trail records before/after + reason
    owner_edit = client.patch(
        f"/api/history/{mship_id}",
        headers=owner_hdrs,
        json={"amount_paid": 1200, "method": "CASH", "edit_reason": "Owner corrected cash"},
    )
    assert owner_edit.status_code == 200
    body = owner_edit.json()
    assert body["entry"]["amount_paid"] == 1200
    assert body["entry"]["method"] == "CASH"
    assert body["latest_edit_reason"] == "Owner corrected cash"
    assert body["edit_trail"][0]["before"]["amount_paid"] == 1000
    assert body["edit_trail"][0]["after"]["amount_paid"] == 1200


def test_overlapping_date_edit_rejected_with_nothing_saved(client, db_session):
    owner_hdrs = auth_headers(client, "owner", "owner123")
    plans = client.get("/api/plans", headers=owner_hdrs).json()
    monthly = next(p for p in plans if p["name"] == "Monthly")
    today = today_ist()

    m_resp = client.post(
        "/api/members",
        headers=owner_hdrs,
        json={
            "full_name": "Overlap Tester",
            "phone": "9811100022",
            "plan_id": monthly["id"],
            "start_date": (today - timedelta(days=20)).isoformat(),
            "amount_paid": 1000,
            "method": "UPI",
        },
    ).json()
    member_id = m_resp["id"]

    r_resp = client.post(
        f"/api/members/{member_id}/renew",
        headers=owner_hdrs,
        json={"plan_id": monthly["id"], "amount_paid": 1000, "method": "UPI"},
    ).json()
    renewal_id = r_resp["current_membership"]["id"]
    orig_start = r_resp["current_membership"]["start_date"]

    # Try shifting renewal start_date back so it overlaps the initial membership
    bad = client.patch(
        f"/api/history/{renewal_id}",
        headers=owner_hdrs,
        json={
            "start_date": (today - timedelta(days=10)).isoformat(),
            "amount_paid": 1500,
            "edit_reason": "Invalid overlap shift",
        },
    )
    assert bad.status_code == 422

    # Nothing partially saved
    db_session.expire_all()
    mship = db_session.get(Membership, renewal_id)
    pay = db_session.scalar(select(Payment).where(Payment.membership_id == renewal_id))
    assert mship.start_date.isoformat() == orig_start
    assert pay.amount_paid == 1000


def test_payment_and_membership_update_atomically_rollback_on_failure(client, db_session, monkeypatch):
    owner_hdrs = auth_headers(client, "owner", "owner123")
    owner = db_session.scalar(select(User).where(User.username == "owner"))
    plans = client.get("/api/plans", headers=owner_hdrs).json()
    monthly = next(p for p in plans if p["name"] == "Monthly")

    created = client.post(
        "/api/members",
        headers=owner_hdrs,
        json={
            "full_name": "Atomic Rollback",
            "phone": "9811100033",
            "plan_id": monthly["id"],
            "amount_paid": 1000,
            "method": "UPI",
        },
    ).json()
    mship_id = created["current_membership"]["id"]

    # Simulate failure right after membership + payment flush (at audit step)
    def boom(*_args, **_kwargs):
        raise RuntimeError("Simulated mid-transaction failure")

    monkeypatch.setattr("app.services.history.record_audit", boom)

    with pytest.raises(RuntimeError, match="Simulated mid-transaction failure"):
        apply_history_edit(
            db_session,
            mship_id,
            HistoryEditRequest(amount_paid=2500, method="CASH", edit_reason="Should roll back"),
            owner,
        )

    db_session.expire_all()
    mship = db_session.get(Membership, mship_id)
    pay = db_session.scalar(select(Payment).where(Payment.membership_id == mship_id))
    assert mship.edited_at is None
    assert pay.amount_paid == 1000
    assert pay.method == "UPI"


def test_editing_current_end_date_skips_pending_reminders_and_regenerates(client, db_session):
    owner_hdrs = auth_headers(client, "owner", "owner123")
    plans = client.get("/api/plans", headers=owner_hdrs).json()
    monthly = next(p for p in plans if p["name"] == "Monthly")
    today = today_ist()

    # Membership ending in 2 days (start = today - 27, end = today + 2)
    created = client.post(
        "/api/members",
        headers=owner_hdrs,
        json={
            "full_name": "Reminder Shift",
            "phone": "9811100044",
            "plan_id": monthly["id"],
            "start_date": (today - timedelta(days=27)).isoformat(),
            "amount_paid": 1000,
            "method": "UPI",
        },
    ).json()
    mship_id = created["current_membership"]["id"]
    member_id = created["id"]

    # Daily job creates PENDING T_MINUS_2
    summary1 = generate_daily_reminders(db_session, today=today)
    assert summary1["pending"] >= 1
    old_rem = db_session.scalar(
        select(ReminderLog).where(ReminderLog.membership_id == mship_id, ReminderLog.reminder_type == "T_MINUS_2")
    )
    assert old_rem is not None and old_rem.status == "PENDING"

    # Also simulate an already SENT reminder that must NOT be altered
    sent_rem = ReminderLog(
        member_id=member_id,
        membership_id=mship_id,
        reminder_type="T_MINUS_5",
        target_end_date=today + timedelta(days=2),
        channel="WHATSAPP_LINK",
        status="SENT",
        generated_on=today - timedelta(days=3),
        sent_at=datetime.now(timezone.utc) - timedelta(days=3),
    )
    db_session.add(sent_rem)
    db_session.commit()

    # Edit start_date forward by 3 days so new end_date = today + 5
    edit_resp = client.patch(
        f"/api/history/{mship_id}",
        headers=owner_hdrs,
        json={
            "start_date": (today - timedelta(days=24)).isoformat(),
            "edit_reason": "Shifted start date forward 3 days",
        },
    )
    assert edit_resp.status_code == 200

    db_session.expire_all()
    assert db_session.get(ReminderLog, old_rem.id).status == "SKIPPED"
    assert db_session.get(ReminderLog, old_rem.id).skip_reason == "membership edited"
    assert db_session.get(ReminderLog, sent_rem.id).status == "SENT"

    # Next daily job run generates T_MINUS_5 for new end_date (and later T_MINUS_2 without colliding!)
    summary2 = generate_daily_reminders(db_session, today=today)
    assert summary2["pending"] >= 1
    new_t5 = db_session.scalar(
        select(ReminderLog).where(
            ReminderLog.membership_id == mship_id,
            ReminderLog.reminder_type == "T_MINUS_5",
            ReminderLog.target_end_date == today + timedelta(days=5),
        )
    )
    assert new_t5 is not None and new_t5.status == "PENDING"

    # Simulate 3 days later (new_end_date is 2 days away) -> new T_MINUS_2 is generated despite old skipped T_MINUS_2
    summary3 = generate_daily_reminders(db_session, today=today + timedelta(days=3))
    assert summary3["pending"] >= 1
    new_t2 = db_session.scalar(
        select(ReminderLog).where(
            ReminderLog.membership_id == mship_id,
            ReminderLog.reminder_type == "T_MINUS_2",
            ReminderLog.target_end_date == today + timedelta(days=5),
        )
    )
    assert new_t2 is not None and new_t2.status == "PENDING"


def test_voided_entries_excluded_from_totals_and_status_computation(client):
    owner_hdrs = auth_headers(client, "owner", "owner123")
    plans = client.get("/api/plans", headers=owner_hdrs).json()
    monthly = next(p for p in plans if p["name"] == "Monthly")

    created = client.post(
        "/api/members",
        headers=owner_hdrs,
        json={
            "full_name": "Void Tester",
            "phone": "9811100055",
            "plan_id": monthly["id"],
            "amount_paid": 1500,
            "method": "UPI",
        },
    ).json()
    member_id = created["id"]
    mship_id = created["current_membership"]["id"]

    assert client.get("/api/dashboard", headers=owner_hdrs).json()["collected_today"] == 1500
    assert client.get("/api/dashboard", headers=owner_hdrs).json()["active_count"] == 1

    # Void entry as owner
    void_resp = client.post(
        f"/api/history/{mship_id}/void",
        headers=owner_hdrs,
        json={"reason": "Entered wrong member by mistake"},
    )
    assert void_resp.status_code == 200
    assert void_resp.json()["entry"]["is_voided"] is True

    # Excluded from dashboard totals and active member status
    dash = client.get("/api/dashboard", headers=owner_hdrs).json()
    assert dash["collected_today"] == 0
    assert dash["active_count"] == 0

    reports = client.get("/api/reports", headers=owner_hdrs).json()
    assert reports["total_collected"] == 0
    assert reports["by_staff"] == []

    member_detail = client.get(f"/api/members/{member_id}", headers=owner_hdrs).json()
    assert member_detail["current_membership"] is None

    # Remains visible in History with VOIDED flag
    hist = client.get("/api/history", headers=owner_hdrs).json()
    assert len(hist["items"]) == 1
    assert hist["items"][0]["is_voided"] is True
    assert hist["summary"]["total_collected"] == 0


def test_migration_0003_promotes_desk_and_multi_owner_equal_access(tmp_path: Path, client):
    # 1. Verify Alembic 0003 promotes existing 'desk' account to OWNER and downgrades cleanly
    db_file = tmp_path / "mig_0003.db"
    alembic_ini = Path(__file__).resolve().parent.parent / "alembic.ini"
    cfg = Config(str(alembic_ini))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_file.as_posix()}")

    command.upgrade(cfg, "0002_account_and_history")
    with sqlite3.connect(db_file) as conn:
        conn.execute(
            "INSERT INTO users (id, name, username, password_hash, role, is_active) "
            "VALUES (1, 'Owner', 'owner', 'h', 'OWNER', 1)"
        )
        conn.execute(
            "INSERT INTO users (id, name, username, password_hash, role, is_active) "
            "VALUES (2, 'Desk', 'desk', 'h', 'STAFF', 1)"
        )
        conn.commit()

    command.upgrade(cfg, "head")
    with sqlite3.connect(db_file) as conn:
        role_after_up = conn.execute("SELECT role FROM users WHERE username = 'desk'").fetchone()[0]
        assert role_after_up == "OWNER"

    command.downgrade(cfg, "0002_account_and_history")
    with sqlite3.connect(db_file) as conn:
        role_after_down = conn.execute("SELECT role FROM users WHERE username = 'desk'").fetchone()[0]
        assert role_after_down == "STAFF"

    # 2. Verify a 3rd partner created with role="OWNER" sees and can edit another owner's entries
    owner_hdrs = auth_headers(client, "owner", "owner123")
    plans = client.get("/api/plans", headers=owner_hdrs).json()
    monthly = next(p for p in plans if p["name"] == "Monthly")

    partner_resp = client.post(
        "/api/users",
        headers=owner_hdrs,
        json={"name": "Partner 3", "username": "partner3", "password": "password123", "role": "OWNER"},
    )
    assert partner_resp.status_code == 201
    assert partner_resp.json()["role"] == "OWNER"

    created = client.post(
        "/api/members",
        headers=owner_hdrs,
        json={
            "full_name": "Shared Partner Member",
            "phone": "9811100088",
            "plan_id": monthly["id"],
            "amount_paid": 1000,
            "method": "UPI",
        },
    ).json()
    mship_id = created["current_membership"]["id"]

    partner_hdrs = auth_headers(client, "partner3", "password123")
    partner_hist = client.get("/api/history", headers=partner_hdrs)
    assert partner_hist.status_code == 200
    assert any(item["id"] == mship_id for item in partner_hist.json()["items"])

    edit_resp = client.patch(
        f"/api/history/{mship_id}",
        headers=partner_hdrs,
        json={"amount_paid": 1200, "edit_reason": "Partner 3 adjusted fee"},
    )
    assert edit_resp.status_code == 200
    assert edit_resp.json()["entry"]["amount_paid"] == 1200

    assert client.get("/api/reports", headers=partner_hdrs).status_code == 200
    assert client.get("/api/settings", headers=partner_hdrs).status_code == 200

