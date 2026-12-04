"""Messaging channel abstraction and shared types."""

from dataclasses import dataclass
from typing import Protocol


@dataclass(slots=True)
class MessageContext:
    """Rendered context passed to a MessageChannel implementation."""

    gym_name: str
    member_name: str
    phone: str
    plan_name: str
    expiry_date_str: str
    days_left: int
    amount_due: int
    template_text: str
    api_template_name: str


@dataclass(slots=True)
class SendResult:
    """Result returned by MessageChannel.send."""

    success: bool
    status: str  # PENDING | SENT | FAILED
    provider_message_id: str | None = None
    wa_url: str | None = None
    message_text: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    attempts: int = 0


class MessageChannel(Protocol):
    """Protocol implemented by every WhatsApp delivery channel."""

    def send(self, member, reminder, context: MessageContext) -> SendResult:
        """Send (or prepare to send) a reminder message for a member."""
        ...
