"""Direct Meta WhatsApp Business Cloud API channel implementation."""

import json
import logging
import time
from typing import Any, Callable

import httpx

from app.config import AppConfig, get_config
from app.services.channels.base import MessageContext, SendResult

logger = logging.getLogger(__name__)

_THREE_PARAM_TYPES = {"EXPIRY_DAY", "OVERDUE_3"}


def build_template_parameters(reminder_type: str, context: MessageContext) -> list[dict[str, str]]:
    """Build positional Meta template body parameters for the given reminder_type.

    gymdesk_expiry_5d / gymdesk_expiry_2d use 4 params:
      {{1}}=member name, {{2}}=gym name, {{3}}=expiry date, {{4}}=days left
    gymdesk_expiry_today / gymdesk_overdue use 3 params:
      {{1}}=member name, {{2}}=gym name, {{3}}=expiry date
    """
    params = [
        {"type": "text", "text": context.member_name},
        {"type": "text", "text": context.gym_name},
        {"type": "text", "text": context.expiry_date_str},
    ]
    if reminder_type not in _THREE_PARAM_TYPES:
        params.append({"type": "text", "text": str(max(0, context.days_left))})
    return params


def build_template_payload(reminder_type: str, context: MessageContext, lang_code: str) -> dict[str, Any]:
    """Build the Meta Graph API template message JSON payload."""
    to_digits = context.phone.lstrip("+")
    return {
        "messaging_product": "whatsapp",
        "to": to_digits,
        "type": "template",
        "template": {
            "name": context.api_template_name,
            "language": {"code": lang_code},
            "components": [
                {
                    "type": "body",
                    "parameters": build_template_parameters(reminder_type, context),
                }
            ],
        },
    }


def _redact_token(text: str, token: str) -> str:
    if not token:
        return text
    return text.replace(token, "***REDACTED***")


def _extract_meta_error(response: httpx.Response) -> tuple[str, str]:
    """Extract Meta Graph API error code and human-readable message."""
    try:
        body = response.json()
        err = body.get("error") or {}
        code = str(err.get("code") or response.status_code)
        msg = err.get("message") or response.text
        details = (err.get("error_data") or {}).get("details")
        if details:
            msg = f"{msg} ({details})"
        return code, str(msg)
    except Exception:
        return str(response.status_code), response.text[:500]


class WhatsAppCloudApiChannel:
    """Direct Meta WhatsApp Business Cloud API sender with retries, backoff, and idempotency."""

    def __init__(
        self,
        cfg: AppConfig | None = None,
        client_factory: Callable[[], httpx.Client] | None = None,
        sleep_fn: Callable[[float], None] | None = None,
    ) -> None:
        self.cfg = cfg or get_config()
        self._client_factory = client_factory
        self._sleep = sleep_fn or time.sleep

    def _make_client(self) -> httpx.Client:
        if self._client_factory is not None:
            return self._client_factory()
        return httpx.Client(timeout=10.0)

    def send(self, member, reminder, context: MessageContext) -> SendResult:
        """Send a template message via Meta Graph API.

        - Idempotent: returns early without HTTP call if provider_message_id is already present.
        - 10s timeout; up to 2 retries with backoff on network errors and 5xx.
        - Never retries on 4xx.
        - Redacts bearer token from all logs.
        """
        if reminder is not None and getattr(reminder, "provider_message_id", None):
            logger.info(
                "Skipping WhatsApp API send for reminder_id=%s (already has provider_message_id=%s)",
                getattr(reminder, "id", None),
                reminder.provider_message_id,
            )
            return SendResult(
                success=True,
                status=reminder.status or "SENT",
                provider_message_id=reminder.provider_message_id,
                attempts=0,
            )

        token = self.cfg.whatsapp_access_token.strip()
        phone_number_id = self.cfg.whatsapp_phone_number_id.strip()
        version = self.cfg.whatsapp_graph_version.strip() or "v21.0"
        lang = self.cfg.whatsapp_template_lang.strip() or "en"

        if not token or not phone_number_id:
            return SendResult(
                success=False,
                status="FAILED",
                error_code="MISSING_CONFIG",
                error_message="WhatsApp Cloud API credentials are not configured.",
                attempts=0,
            )

        reminder_type = getattr(reminder, "reminder_type", "T_MINUS_5") if reminder is not None else "T_MINUS_5"
        url = f"https://graph.facebook.com/{version}/{phone_number_id}/messages"
        payload = build_template_payload(reminder_type, context, lang)
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }
        redacted_headers = {"Authorization": "Bearer ***REDACTED***", "Content-Type": "application/json"}

        max_attempts = 3  # initial attempt + up to 2 retries
        attempts = 0
        last_code = "UNKNOWN"
        last_message = "Unknown error"

        with self._make_client() as client:
            for attempt_idx in range(max_attempts):
                attempts += 1
                try:
                    logger.info(
                        "Meta WhatsApp API request attempt=%d url=%s headers=%s payload=%s",
                        attempts,
                        url,
                        redacted_headers,
                        _redact_token(json.dumps(payload), token),
                    )
                    resp = client.post(url, headers=headers, json=payload, timeout=10.0)
                    logger.info(
                        "Meta WhatsApp API response attempt=%d status=%d body=%s",
                        attempts,
                        resp.status_code,
                        _redact_token(resp.text[:1000], token),
                    )

                    if 200 <= resp.status_code < 300:
                        data = resp.json()
                        messages = data.get("messages") or []
                        wamid = messages[0].get("id") if messages else None
                        return SendResult(
                            success=True,
                            status="SENT",
                            provider_message_id=wamid,
                            attempts=attempts,
                        )

                    last_code, last_message = _extract_meta_error(resp)

                    # Never retry on 4xx client/billing/eligibility errors
                    if 400 <= resp.status_code < 500:
                        return SendResult(
                            success=False,
                            status="FAILED",
                            error_code=last_code,
                            error_message=last_message,
                            attempts=attempts,
                        )

                    # 5xx server error: retry with backoff if attempts remain
                    if attempt_idx < max_attempts - 1:
                        self._sleep(0.5 * (2**attempt_idx))
                        continue

                except httpx.RequestError as exc:
                    last_code = "NETWORK_ERROR"
                    last_message = _redact_token(str(exc), token)
                    logger.warning(
                        "Meta WhatsApp API network error attempt=%d: %s",
                        attempts,
                        last_message,
                    )
                    if attempt_idx < max_attempts - 1:
                        self._sleep(0.5 * (2**attempt_idx))
                        continue

        return SendResult(
            success=False,
            status="FAILED",
            error_code=last_code,
            error_message=last_message,
            attempts=attempts,
        )
