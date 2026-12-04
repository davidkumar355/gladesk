"""Pure membership, renewal date, IST date, and Indian phone normalization logic."""

from datetime import date, datetime, timedelta, timezone
import re
from typing import Final
from zoneinfo import ZoneInfo

IST: Final[ZoneInfo] = ZoneInfo("Asia/Kolkata")

STATUS_ACTIVE: Final[str] = "ACTIVE"
STATUS_EXPIRING_SOON: Final[str] = "EXPIRING_SOON"
STATUS_EXPIRED: Final[str] = "EXPIRED"
STATUS_FROZEN: Final[str] = "FROZEN"

RENEWAL_EXTEND: Final[str] = "EXTEND_FROM_EXPIRY"
RENEWAL_RESTART: Final[str] = "RESTART_FROM_PAYMENT_DATE"

_INDIAN_MOBILE_RE: Final[re.Pattern[str]] = re.compile(r"^[6-9]\d{9}$")


def today_ist() -> date:
    """Return the current calendar date in IST (Asia/Kolkata)."""
    return datetime.now(IST).date()


def to_ist_date(dt: datetime) -> date:
    """Convert a UTC (or naive-assumed-UTC) datetime to an IST calendar date."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(IST).date()


def format_ist_date(d: date) -> str:
    """Format a date as DD MMM YYYY (e.g. 04 Dec 2026)."""
    return d.strftime("%d %b %Y")


def normalize_indian_phone(raw: str) -> str:
    """Normalize an Indian mobile number into E.164 format (+91XXXXXXXXXX).

    Accepts 10-digit numbers, optional leading 0, 91, or +91, and spaces/dashes/parens.
    """
    if not raw or not raw.strip():
        raise ValueError("Phone number is required.")

    cleaned = re.sub(r"[\s\-().]", "", raw.strip())
    if cleaned.startswith("+"):
        digits = cleaned[1:]
        if not digits.isdigit():
            raise ValueError("Phone number contains invalid characters.")
        if digits.startswith("91") and len(digits) == 12:
            national = digits[2:]
        else:
            raise ValueError("Only Indian (+91) 10-digit mobile numbers are supported.")
    else:
        if not cleaned.isdigit():
            raise ValueError("Phone number contains invalid characters.")
        if len(cleaned) == 10:
            national = cleaned
        elif len(cleaned) == 11 and cleaned.startswith("0"):
            national = cleaned[1:]
        elif len(cleaned) == 12 and cleaned.startswith("91"):
            national = cleaned[2:]
        else:
            raise ValueError("Phone number must be a valid 10-digit Indian mobile number.")

    if not _INDIAN_MOBILE_RE.match(national):
        raise ValueError("Indian mobile numbers must be 10 digits starting with 6, 7, 8, or 9.")

    return f"+91{national}"


def parse_reminder_days(reminder_days_before: str) -> list[int]:
    """Parse comma-separated reminder lead days like '5,2' into unique sorted descending ints."""
    days: set[int] = set()
    for part in (reminder_days_before or "").split(","):
        token = part.strip()
        if not token:
            continue
        val = int(token)
        if val > 0:
            days.add(val)
    return sorted(days, reverse=True)


def get_reminder_window_days(reminder_days_before: str, default: int = 5) -> int:
    """Return the expiring-soon lookahead window from reminder_days_before."""
    days = parse_reminder_days(reminder_days_before)
    return max(days) if days else default


def compute_membership_status(
    end_date: date,
    status_override: str | None,
    today: date,
    grace_period_days: int = 0,
    reminder_window_days: int = 5,
) -> str:
    """Compute membership status dynamically from IST dates and overrides.

    Priority:
    1. FROZEN if status_override == 'FROZEN'
    2. EXPIRED if today > end_date + grace_period_days
    3. EXPIRING_SOON if end_date <= today + reminder_window_days (includes grace period)
    4. ACTIVE otherwise
    """
    if status_override == STATUS_FROZEN:
        return STATUS_FROZEN

    grace = max(0, grace_period_days)
    window = max(0, reminder_window_days)

    if today > end_date + timedelta(days=grace):
        return STATUS_EXPIRED

    if end_date <= today + timedelta(days=window):
        return STATUS_EXPIRING_SOON

    return STATUS_ACTIVE


def compute_renewal_dates(
    current_end_date: date | None,
    payment_date: date,
    duration_days: int,
    renewal_mode: str,
) -> tuple[date, date]:
    """Compute (start_date, end_date) for a membership creation or renewal.

    EXTEND_FROM_EXPIRY:
      - If renewing before or on expiry (payment_date <= current_end_date),
        start_date = current_end_date + 1 day so no paid days are lost.
      - If renewing after expiry (or no prior membership), start_date = payment_date.
    RESTART_FROM_PAYMENT_DATE:
      - Always start_date = payment_date.

    end_date = start_date + duration_days - 1 (inclusive calendar days).
    """
    if duration_days < 1:
        raise ValueError("duration_days must be at least 1.")

    if renewal_mode not in (RENEWAL_EXTEND, RENEWAL_RESTART):
        raise ValueError(f"Unsupported renewal_mode: {renewal_mode}")

    if (
        renewal_mode == RENEWAL_EXTEND
        and current_end_date is not None
        and payment_date <= current_end_date
    ):
        start_date = current_end_date + timedelta(days=1)
    else:
        start_date = payment_date

    end_date = start_date + timedelta(days=duration_days - 1)
    return start_date, end_date
