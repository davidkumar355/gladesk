"""API integration tests for auth, RBAC, members, renewals, reminders, bulk import, and backups."""

from datetime import timedelta

from sqlalchemy import select

from app.auth import login_rate_limiter
from app.models import AuditLog, Member
from app.services.membership import today_ist
from tests.conftest import auth_headers


def test_login_rate_limiting(client):
    # 5 invalid attempts return 401; 6th triggers 429
    for _ in range(5):
        resp = client.post("/api/auth/login", json={"username": "owner", "password": "wrong"})
        assert resp.status_code == 401

    rate_limited = client.post("/api/auth/login", json={"username": "owner", "password": "wrong"})
    assert rate_limited.status_code == 429

    # Different username from same IP is not blocked
    staff_hdrs = auth_headers(client, "desk", "staff123")
    assert client.get("/api/auth/me", headers=staff_hdrs).status_code == 200

    login_rate_limiter.clear()


def test_rbac_and_reports_enforcement(client):
    staff_hdrs = auth_headers(client, "desk", "staff123")
    owner_hdrs = auth_headers(client, "owner", "owner123")

    # Staff is blocked from OWNER-only routes
    assert client.get("/api/reports", headers=staff_hdrs).status_code == 403
    assert client.get("/api/settings", headers=staff_hdrs).status_code == 403
    assert client.post("/api/reminders/run-daily", headers=staff_hdrs).status_code == 403
    assert client.get("/api/backups/download", headers=staff_hdrs).status_code == 403
    assert client.post(
        "/api/plans",
        headers=staff_hdrs,
        json={"name": "TwoYear", "duration_days": 730, "price": 15000},
    ).status_code == 403

    # Owner succeeds on OWNER-only routes and dashboard works for both
    assert client.get("/api/dashboard", headers=staff_hdrs).status_code == 200
    assert client.get("/api/reports", headers=owner_hdrs).status_code == 200
    assert client.get("/api/settings", headers=owner_hdrs).status_code == 200


def test_add_member_duplicate_phone_search_renew_freeze_and_soft_delete(client, db_session):
    staff_hdrs = auth_headers(client, "desk", "staff123")
    owner_hdrs = auth_headers(client, "owner", "owner123")

    plans = client.get("/api/plans", headers=staff_hdrs).json()
    quarterly = next(p for p in plans if p["name"] == "Quarterly")

    # Create member with preset plan and User ID #186
    create_resp = client.post(
        "/api/members",
        headers=staff_hdrs,
        json={
            "full_name": "Karan Malhotra",
            "user_code": 186,
            "phone": "98765 43210",
            "plan_id": quarterly["id"],
            "amount_paid": 2700,
            "method": "UPI",
            "whatsapp_opt_in": True,
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    created = create_resp.json()
    assert created["phone"] == "+919876543210"
    assert created["user_code"] == 186
    assert created["current_membership"]["plan_name"] == "Quarterly"
    member_id = created["id"]

    # Create second member with Custom plan (Stitch form support)
    custom_resp = client.post(
        "/api/members",
        headers=staff_hdrs,
        json={
            "full_name": "Custom Plan Member",
            "user_code": 187,
            "phone": "9811122334",
            "custom_months": 6,
            "custom_price": 5000,
            "amount_paid": 5000,
            "method": "CASH",
        },
    )
    assert custom_resp.status_code == 201, custom_resp.text
    assert custom_resp.json()["current_membership"]["plan_name"] == "Custom (6 mo)"
    assert custom_resp.json()["current_membership"]["duration_days"] == 180

    # Duplicate phone blocked with 409 linking to existing member
    dup_resp = client.post(
        "/api/members",
        headers=staff_hdrs,
        json={
            "full_name": "Duplicate Karan",
            "phone": "+919876543210",
            "plan_id": quarterly["id"],
            "amount_paid": 2700,
            "method": "CASH",
        },
    )
    assert dup_resp.status_code == 409
    assert dup_resp.json()["detail"]["existing_member"]["id"] == member_id

    # Instant search by #user_code, phone, and name
    assert len(client.get("/api/members?q=186", headers=staff_hdrs).json()) == 1
    assert len(client.get("/api/members?q=98765", headers=staff_hdrs).json()) == 1
    assert len(client.get("/api/members?q=Karan", headers=staff_hdrs).json()) == 1

    # Preview and confirm renewal
    monthly = next(p for p in plans if p["name"] == "Monthly")
    preview = client.get(
        f"/api/members/{member_id}/renew-preview?plan_id={monthly['id']}",
        headers=staff_hdrs,
    )
    assert preview.status_code == 200
    renew = client.post(
        f"/api/members/{member_id}/renew",
        headers=staff_hdrs,
        json={"plan_id": monthly["id"], "amount_paid": 1000, "method": "CASH"},
    )
    assert renew.status_code == 200
    assert len(renew.json()["memberships"]) == 2
    assert len(renew.json()["payments"]) == 2

    # Freeze and unfreeze
    frozen = client.post(f"/api/members/{member_id}/freeze", headers=staff_hdrs)
    assert frozen.status_code == 200
    assert frozen.json()["current_membership"]["computed_status"] == "FROZEN"

    unfrozen = client.post(f"/api/members/{member_id}/unfreeze", headers=staff_hdrs)
    assert unfrozen.status_code == 200
    assert unfrozen.json()["current_membership"]["computed_status"] == "ACTIVE"

    # Staff cannot delete; owner soft-deletes (is_archived = True)
    assert client.delete(f"/api/members/{member_id}", headers=staff_hdrs).status_code == 403
    archived = client.delete(f"/api/members/{member_id}", headers=owner_hdrs)
    assert archived.status_code == 200
    assert archived.json()["is_archived"] is True

    # Row still exists in DB (soft delete only)
    db_member = db_session.get(Member, member_id)
    assert db_member is not None and db_member.is_archived is True

    # Audit entries recorded
    audits = db_session.scalars(select(AuditLog)).all()
    assert len(audits) >= 5


def test_settings_blocks_api_mode_when_env_vars_missing(client):
    owner_hdrs = auth_headers(client, "owner", "owner123")
    resp = client.patch(
        "/api/settings",
        headers=owner_hdrs,
        json={"messaging_channel": "api"},
    )
    assert resp.status_code == 400
    detail = resp.json()["detail"]
    assert "WHATSAPP_ACCESS_TOKEN" in detail["missing_env_vars"]
    assert "WHATSAPP_APP_SECRET" in detail["missing_env_vars"]

    # Channel stays on link
    current = client.get("/api/settings", headers=owner_hdrs).json()
    assert current["messaging_channel"] == "link"


def test_csv_import_preview_commit_and_backup_download(client):
    owner_hdrs = auth_headers(client, "owner", "owner123")
    csv_body = (
        "name,phone,plan,start_date,end_date,amount_paid\n"
        "Asha Patel,9820011223,Monthly,2026-12-01,2026-12-30,1000\n"
        "Bad Phone,12345,Monthly,2026-12-01,2026-12-30,1000\n"
    )
    preview = client.post(
        "/api/import/preview-csv",
        headers=owner_hdrs,
        files={"file": ("diary.csv", csv_body.encode("utf-8"), "text/csv")},
    )
    assert preview.status_code == 200
    pdata = preview.json()
    assert pdata["valid_count"] == 1
    assert pdata["invalid_count"] == 1

    valid_row = pdata["rows"][0]
    commit = client.post(
        "/api/import/commit",
        headers=owner_hdrs,
        json={
            "rows": [
                {
                    "name": valid_row["name"],
                    "phone": valid_row["normalized_phone"],
                    "plan_id": valid_row["plan_id"],
                    "plan_name": valid_row["plan"],
                    "start_date": valid_row["start_date"],
                    "end_date": valid_row["end_date"],
                    "amount_paid": valid_row["amount_paid"],
                }
            ]
        },
    )
    assert commit.status_code == 200
    assert commit.json()["imported_count"] == 1

    # Backup download produces a real SQLite file
    backup = client.get("/api/backups/download", headers=owner_hdrs)
    assert backup.status_code == 200
    assert backup.content.startswith(b"SQLite format 3")


def test_optional_phone_overdue_renewal_custom_plan_and_editable_dates(client):
    owner_hdrs = auth_headers(client, "owner", "owner123")
    plans = client.get("/api/plans", headers=owner_hdrs).json()
    monthly = next(p for p in plans if p["name"] == "Monthly")
    today = today_ist()

    # 1. Multiple members can be created without a phone number
    m1_resp = client.post(
        "/api/members",
        headers=owner_hdrs,
        json={
            "full_name": "No Phone Member One",
            "plan_id": monthly["id"],
            "start_date": (today - timedelta(days=41)).isoformat(),
            "end_date": (today - timedelta(days=12)).isoformat(),
            "amount_paid": 1000,
            "method": "CASH",
        },
    )
    assert m1_resp.status_code == 201
    m1 = m1_resp.json()
    assert m1["phone"] is None
    assert m1["current_membership"]["end_date"] == (today - timedelta(days=12)).isoformat()

    m2_resp = client.post(
        "/api/members",
        headers=owner_hdrs,
        json={
            "full_name": "No Phone Member Two",
            "phone": "",
            "plan_id": monthly["id"],
            "amount_paid": 1000,
            "method": "UPI",
        },
    )
    assert m2_resp.status_code == 201
    assert m2_resp.json()["phone"] is None

    # Search, history, daily reminders, and direct WhatsApp guard all handle phone=None cleanly
    assert len(client.get("/api/members?q=No+Phone", headers=owner_hdrs).json()) == 2
    assert len(client.get("/api/history?q=No+Phone", headers=owner_hdrs).json()["items"]) == 2
    assert client.post("/api/reminders/run-daily", headers=owner_hdrs).status_code == 200
    assert (
        client.post(
            "/api/reminders/direct-link",
            headers=owner_hdrs,
            json={"member_id": m1["id"]},
        ).status_code
        == 400
    )

    # 2. Overdue renewal preview starts from expiry + 1 day (today - 11 days), not today
    prev_monthly = client.get(
        f"/api/members/{m1['id']}/renew-preview?plan_id={monthly['id']}",
        headers=owner_hdrs,
    )
    assert prev_monthly.status_code == 200
    expected_start = (today - timedelta(days=11)).isoformat()
    assert prev_monthly.json()["start_date"] == expected_start

    # 3. Custom plan preview + editable start/end dates on renew
    prev_custom = client.get(
        f"/api/members/{m1['id']}/renew-preview?custom_months=2&custom_price=1800",
        headers=owner_hdrs,
    )
    assert prev_custom.status_code == 200
    assert prev_custom.json()["plan_id"] is None
    assert prev_custom.json()["plan_name"] == "Custom (2 mo)"
    assert prev_custom.json()["duration_days"] == 60
    assert prev_custom.json()["start_date"] == expected_start

    custom_start = today.isoformat()
    custom_end = (today + timedelta(days=44)).isoformat()
    renew_custom = client.post(
        f"/api/members/{m1['id']}/renew",
        headers=owner_hdrs,
        json={
            "custom_months": 2,
            "custom_price": 1800,
            "start_date": custom_start,
            "end_date": custom_end,
            "amount_paid": 1800,
            "method": "UPI",
        },
    )
    assert renew_custom.status_code == 200
    cm = renew_custom.json()["current_membership"]
    assert cm["plan_name"] == "Custom (2 mo)"
    assert cm["start_date"] == custom_start
    assert cm["end_date"] == custom_end
    assert cm["duration_days"] == 45

