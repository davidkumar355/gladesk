"""WhatsApp wa.me click-to-send link channel."""

from urllib.parse import quote

from app.services.channels.base import MessageContext, SendResult


def render_template_text(template_text: str, context: MessageContext) -> str:
    """Interpolate link-mode placeholders into a WhatsApp message."""
    replacements = {
        "{name}": context.member_name,
        "{expiry_date}": context.expiry_date_str,
        "{gym_name}": context.gym_name,
        "{plan}": context.plan_name,
        "{amount}": f"₹{context.amount_due:,}",
        "{days_left}": str(max(0, context.days_left)),
    }
    rendered = template_text
    for key, val in replacements.items():
        rendered = rendered.replace(key, val)
    return rendered


def build_wa_me_url(phone_e164: str, message_text: str) -> str:
    """Build a https://wa.me/91XXXXXXXXXX?text=... URL from an E.164 phone number."""
    digits = phone_e164.lstrip("+")
    return f"https://wa.me/{digits}?text={quote(message_text, safe='')}"


class WhatsAppLinkChannel:
    """Generates click-to-send wa.me URLs; staff click marks SENT."""

    def send(self, member, reminder, context: MessageContext) -> SendResult:
        message_text = render_template_text(context.template_text, context)
        wa_url = build_wa_me_url(member.phone, message_text)
        return SendResult(
            success=True,
            status="PENDING",
            wa_url=wa_url,
            message_text=message_text,
            attempts=0,
        )
