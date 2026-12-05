"""Mocked tests for WhatsApp Cloud API channel, retries, webhooks, and link fallback."""

from datetime import date, timedelta
import hashlib
import hmac
import json
import logging

import httpx
import pytest
from sqlalchemy import select

from app.config import get_config
from app.models import Member, Membership, Plan, ReminderLog, Setting, User
from app.services.channels.base import MessageContext
from app.services.channels.cloud_api import (
    WhatsAppCloudApiChannel,
    build_template_parameters,
    build_template_payload,
)
from app.services.reminders import generate_daily_reminders
from tests.conftest import auth_headers


def _enable_whatsapp_env(monkeypatch: pytest.MonkeyPatch) -> str:
    secret = "test-meta-app-secret"
    monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN", "EAAG-SUPER-SECRET-TOKEN-12345")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "109876543210")
    monkeypatch.setenv("WHATSAPP_BUSINESS_ACCOUNT_ID", "998877665544")
    monkeypatch.setenv("WHATSAPP_VERIFY_TOKEN", "verify-me-token")
    monkeypatch.setenv("WHATSAPP_APP_SECRET", secret)
    get_config.cache_clear()
    return secret


def _sample_context() -> MessageContext:
    return MessageContext(
        gym_name="GlaDesk",
        member_name="Rahul Sharma",
        phone="+919876543210",
        plan_name="Quarterly",
        expiry_date_str="06 Dec 2026",
        days_left=2,
        amount_due=2700,
        template_text="",
        api_template_name="gymdesk_expiry_2d",
    )


def _sign_body(raw_body: bytes, secret: str) -> str:
    return "sha256=" + hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()


class TestTemplateParameterBuilder:
    def test_four_params_for_t_minus_5_and_2(self):
        ctx = _sample_context()
        params = build_template_parameters("T_MINUS_2", ctx)
        assert [p["text"] for p in params] == ["Rahul Sharma", "GlaDesk", "06 Dec 2026", "2"]

    def test_three_params_for_expiry_day_and_overdue(self):
        ctx = _sample_context()
        for rtype in ("EXPIRY_DAY", "OVERDUE_3"):
            params = build_template_parameters(rtype, ctx)
            assert [p["text"] for p in params] == ["Rahul Sharma", "GlaDesk", "06 Dec 2026"]

    def test_payload_strips_plus_from_recipient(self):
        payload = build_template_payload("T_MINUS_2", _sample_context(), "en")
        assert payload["messaging_product"] == "whatsapp"
        assert payload["to"] == "919876543210"
        assert payload["type"] == "template"
        assert payload["template"]["name"] == "gymdesk_expiry_2d"
        assert payload["template"]["language"]["code"] == "en"


class TestCloudApiRetryAndIdempotency:
    def test_success_on_first_try_and_token_redacted_in_logs(self, monkeypatch, caplog):
        _enable_whatsapp_env(monkeypatch)
        caplog.set_level(logging.INFO)

        def handler(request: httpx.Request) -> httpx.Response:
            assert request.headers["Authorization"] == "Bearer EAAG-SUPER-SECRET-TOKEN-12345"
            return httpx.Response(200, json={"messages": [{"id": "wamid.HBgMOTE5ODc2NTQzMjEw"}]})

        transport = httpx.MockTransport(handler)
        channel = WhatsAppCloudApiChannel(
            cfg=get_config(),
            client_factory=lambda: httpx.Client(transport=transport),
            sleep_fn=lambda _: None,
        )
        reminder = ReminderLog(
            member_id=1,
            membership_id=1,
            reminder_type="T_MINUS_2",
            channel="WHATSAPP_API",
            status="PENDING",
            generated_on=date(2026, 12, 4),
        )
        res = channel.send(None, reminder, _sample_context())
        assert res.success is True
        assert res.status == "SENT"
        assert res.provider_message_id == "wamid.HBgMOTE5ODc2NTQzMjEw"
        assert res.attempts == 1
        assert "EAAG-SUPER-SECRET-TOKEN-12345" not in caplog.text

    def test_retries_twice_on_5xx_and_network_errors(self, monkeypatch):
        _enable_whatsapp_env(monkeypatch)
        calls = {"count": 0}

        def handler(_request: httpx.Request) -> httpx.Response:
            calls["count"] += 1
            if calls["count"] == 1:
                raise httpx.ConnectTimeout("timed out")
            if calls["count"] == 2:
                return httpx.Response(503, json={"error": {"code": 503, "message": "Service unavailable"}})
            return httpx.Response(200, json={"messages": [{"id": "wamid.retried-ok"}]})

        transport = httpx.MockTransport(handler)
        channel = WhatsAppCloudApiChannel(
            cfg=get_config(),
            client_factory=lambda: httpx.Client(transport=transport),
            sleep_fn=lambda _: None,
        )
        reminder = ReminderLog(
            member_id=1,
            membership_id=1,
            reminder_type="T_MINUS_2",
            channel="WHATSAPP_API",
            status="PENDING",
            generated_on=date(2026, 12, 4),
        )
        res = channel.send(None, reminder, _sample_context())
        assert calls["count"] == 3
        assert res.success is True
        assert res.attempts == 3
        assert res.provider_message_id == "wamid.retried-ok"

    def test_never_retries_on_4xx_billing_error(self, monkeypatch):
        _enable_whatsapp_env(monkeypatch)
        calls = {"count": 0}

        def handler(_request: httpx.Request) -> httpx.Response:
            calls["count"] += 1
            return httpx.Response(
                400,
                json={
                    "error": {
                        "code": 131042,
                        "message": "Business eligibility payment issue",
                        "error_data": {"details": "Insufficient funds"},
                    }
                },
            )

        transport = httpx.MockTransport(handler)
        channel = WhatsAppCloudApiChannel(
            cfg=get_config(),
            client_factory=lambda: httpx.Client(transport=transport),
            sleep_fn=lambda _: None,
        )
        reminder = ReminderLog(
            member_id=1,
            membership_id=1,
            reminder_type="T_MINUS_2",
            channel="WHATSAPP_API",
            status="PENDING",
            generated_on=date(2026, 12, 4),
        )
        res = channel.send(None, reminder, _sample_context())
        assert calls["count"] == 1
        assert res.success is False
        assert res.status == "FAILED"
        assert res.attempts == 1
        assert res.error_code == "131042"
        assert "Business eligibility payment issue" in (res.error_message or "")

    def test_idempotency_skips_when_provider_message_id_already_exists(self, monkeypatch):
        _enable_whatsapp_env(monkeypatch)
        calls = {"count": 0}

        def handler(_request: httpx.Request) -> httpx.Response:
            calls["count"] += 1
            return httpx.Response(200, json={})

        transport = httpx.MockTransport(handler)
        channel = WhatsAppCloudApiChannel(
            cfg=get_config(),
            client_factory=lambda: httpx.Client(transport=transport),
            sleep_fn=lambda _: None,
        )
        reminder = ReminderLog(
            id=99,
            member_id=1,
            membership_id=1,
            reminder_type="T_MINUS_2",
            channel="WHATSAPP_API",
            status="SENT",
            provider_message_id="wamid.already-sent",
            generated_on=date(2026, 12, 4),
        )
        res = channel.send(None, reminder, _sample_context())
        assert calls["count"] == 0
        assert res.success is True
        assert res.attempts == 0
        assert res.provider_message_id == "wamid.already-sent"


def test_daily_job_continues_when_one_api_send_fails(db_session, monkeypatch):
    _enable_whatsapp_env(monkeypatch)
    setting = db_session.get(Setting, 1)
    setting.messaging_channel = "api"
    plan = db_session.scalar(select(Plan).where(Plan.name == "Monthly"))
    owner = db_session.scalar(select(User).where(User.role == "OWNER"))
    today = date(2026, 12, 4)

    for idx, phone in enumerate(["+919800001001", "+919800001002"]):
        m = Member(
            full_name=f"API Member {idx}",
            phone=phone,
            joined_on=today - timedelta(days=27),
            whatsapp_opt_in=True,
        )
        db_session.add(m)
        db_session.flush()
        db_session.add(
            Membership(
                member_id=m.id,
                plan_id=plan.id,
                plan_name=plan.name,
                duration_days=30,
                start_date=today - timedelta(days=27),
                end_date=today + timedelta(days=2),
                amount_due=1000,
                created_by=owner.id,
                event_type="NEW_JOIN",
            )
        )
    db_session.commit()

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        if body["to"].endswith("1001"):
            return httpx.Response(400, json={"error": {"code": 131042, "message": "Payment issue"}})
        return httpx.Response(200, json={"messages": [{"id": "wamid.second-ok"}]})

    transport = httpx.MockTransport(handler)
    mock_channel = WhatsAppCloudApiChannel(
        cfg=get_config(),
        client_factory=lambda: httpx.Client(transport=transport),
        sleep_fn=lambda _: None,
    )
    summary = generate_daily_reminders(db_session, today=today, channel_override=mock_channel)
    assert summary["generated"] == 2
    assert summary["failed"] == 1
    assert summary["sent"] == 1


def test_webhook_verification_signature_monotonic_status_and_fallback_to_link(client, db_session, monkeypatch):
    secret = _enable_whatsapp_env(monkeypatch)
    owner_hdrs = auth_headers(client, "owner", "owner123")

    # Enabling API mode succeeds now that all WHATSAPP_* env vars are set
    patch_resp = client.patch(
        "/api/settings",
        headers=owner_hdrs,
        json={"messaging_channel": "api"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["messaging_channel"] == "api"

    # Webhook GET handshake
    bad_get = client.get(
        "/webhooks/whatsapp",
        params={"hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "12345"},
    )
    assert bad_get.status_code == 403

    ok_get = client.get(
        "/webhooks/whatsapp",
        params={"hub.mode": "subscribe", "hub.verify_token": "verify-me-token", "hub.challenge": "998877"},
    )
    assert ok_get.status_code == 200
    assert ok_get.text == "998877"

    # Create a member and two reminder rows (one SENT via API, one FAILED via API)
    plan = db_session.scalar(select(Plan).where(Plan.name == "Monthly"))
    owner = db_session.scalar(select(User).where(User.role == "OWNER"))
    today = date(2026, 12, 4)
    member = Member(
        full_name="Webhook Tester",
        phone="+919876598765",
        joined_on=today - timedelta(days=27),
        whatsapp_opt_in=True,
    )
    db_session.add(member)
    db_session.flush()
    mship = Membership(
        member_id=member.id,
        plan_id=plan.id,
        plan_name="Monthly",
        duration_days=30,
        start_date=today - timedelta(days=27),
        end_date=today + timedelta(days=2),
        amount_due=1000,
        created_by=owner.id,
        event_type="NEW_JOIN",
    )
    db_session.add(mship)
    db_session.flush()

    r_sent = ReminderLog(
        member_id=member.id,
        membership_id=mship.id,
        reminder_type="T_MINUS_2",
        target_end_date=mship.end_date,
        channel="WHATSAPP_API",
        status="SENT",
        provider_message_id="wamid.track-1",
        generated_on=today,
    )
    r_failed = ReminderLog(
        member_id=member.id,
        membership_id=mship.id,
        reminder_type="EXPIRY_DAY",
        target_end_date=mship.end_date,
        channel="WHATSAPP_API",
        status="FAILED",
        error_code="131042",
        error_message="Billing error",
        generated_on=today,
    )
    db_session.add_all([r_sent, r_failed])
    db_session.commit()
    r_sent_id = r_sent.id
    r_failed_id = r_failed.id

    def post_webhook(statuses: list[dict], sign_secret: str = secret):
        body = json.dumps(
            {"entry": [{"changes": [{"value": {"statuses": statuses}}]}]}
        ).encode("utf-8")
        return client.post(
            "/webhooks/whatsapp",
            content=body,
            headers={
                "Content-Type": "application/json",
                "X-Hub-Signature-256": _sign_body(body, sign_secret),
            },
        )

    # Bad signature rejected
    assert post_webhook([{"id": "wamid.track-1", "status": "delivered"}], sign_secret="wrong-secret").status_code == 403

    # SENT -> DELIVERED -> READ
    assert post_webhook([{"id": "wamid.track-1", "status": "delivered", "timestamp": "1764860000"}]).status_code == 200
    assert post_webhook([{"id": "wamid.track-1", "status": "read", "timestamp": "1764860100"}]).status_code == 200

    # Out-of-order downgrade READ -> DELIVERED or FAILED must be ignored
    assert post_webhook([{"id": "wamid.track-1", "status": "delivered", "timestamp": "1764859900"}]).status_code == 200
    assert post_webhook([{"id": "wamid.track-1", "status": "failed"}]).status_code == 200

    db_session.expire_all()
    tracked = db_session.get(ReminderLog, r_sent_id)
    assert tracked.status == "READ"
    assert tracked.delivered_at is not None

    # Settings shows last_webhook_at populated
    settings_out = client.get("/api/settings", headers=owner_hdrs).json()
    assert settings_out["last_webhook_at"] is not None

    # Fallback from failed API reminder to WHATSAPP_LINK
    fb_resp = client.post(f"/api/reminders/{r_failed_id}/fallback-link", headers=owner_hdrs)
    assert fb_resp.status_code == 200
    fb_data = fb_resp.json()
    assert fb_data["channel"] == "WHATSAPP_LINK"
    assert fb_data["status"] == "SENT"
    assert fb_data["wa_url"].startswith("https://wa.me/919876598765?text=")
