"""Unit tests for pure membership status, renewal date, and Indian phone logic."""

from datetime import date
import pytest

from app.services.membership import (
    RENEWAL_EXTEND,
    RENEWAL_RESTART,
    STATUS_ACTIVE,
    STATUS_EXPIRED,
    STATUS_EXPIRING_SOON,
    STATUS_FROZEN,
    compute_membership_status,
    compute_renewal_dates,
    format_ist_date,
    normalize_indian_phone,
)


class TestPhoneNormalization:
    def test_valid_formats_normalize_to_e164(self):
        assert normalize_indian_phone("9876543210") == "+919876543210"
        assert normalize_indian_phone("+91 98765 43210") == "+919876543210"
        assert normalize_indian_phone("098765-43210") == "+919876543210"
        assert normalize_indian_phone("919876543210") == "+919876543210"
        assert normalize_indian_phone("+91-6123456789") == "+916123456789"

    @pytest.mark.parametrize(
        "bad_phone",
        ["", "12345", "5123456789", "+14155552671", "98765abcde", "9876543210123"],
    )
    def test_invalid_numbers_raise(self, bad_phone: str):
        with pytest.raises(ValueError):
            normalize_indian_phone(bad_phone)


class TestStatusComputation:
    def test_active_when_more_than_window_away(self):
        today = date(2026, 12, 4)
        assert compute_membership_status(date(2026, 12, 10), None, today) == STATUS_ACTIVE

    def test_expiring_soon_within_5_days_inclusive(self):
        today = date(2026, 12, 4)
        assert compute_membership_status(date(2026, 12, 9), None, today) == STATUS_EXPIRING_SOON
        assert compute_membership_status(date(2026, 12, 4), None, today) == STATUS_EXPIRING_SOON

    def test_expired_past_end_date_and_grace_period(self):
        today = date(2026, 12, 4)
        assert compute_membership_status(date(2026, 12, 3), None, today, grace_period_days=0) == STATUS_EXPIRED
        # Grace period = 3 days: end_date Dec 1 -> Dec 1 + 3 = Dec 4 (still not past grace)
        assert compute_membership_status(date(2026, 12, 1), None, today, grace_period_days=3) == STATUS_EXPIRING_SOON
        # One day past grace (end_date Nov 30 + 3 = Dec 3 < Dec 4)
        assert compute_membership_status(date(2026, 11, 30), None, today, grace_period_days=3) == STATUS_EXPIRED

    def test_frozen_overrides_all_dates(self):
        today = date(2026, 12, 4)
        assert compute_membership_status(date(2026, 10, 1), STATUS_FROZEN, today) == STATUS_FROZEN
        assert compute_membership_status(date(2027, 5, 1), STATUS_FROZEN, today) == STATUS_FROZEN


class TestRenewalDateLogic:
    def test_early_renewal_extends_from_old_expiry_plus_one(self):
        # Active until Dec 10, renews early on Dec 4 for 30 days -> Dec 11 to Jan 9
        start, end = compute_renewal_dates(
            current_end_date=date(2026, 12, 10),
            payment_date=date(2026, 12, 4),
            duration_days=30,
            renewal_mode=RENEWAL_EXTEND,
        )
        assert start == date(2026, 12, 11)
        assert end == date(2027, 1, 9)

    def test_on_day_renewal_extends_from_expiry_plus_one(self):
        # Expires Dec 4, renews on Dec 4 for 30 days -> Dec 5 to Jan 3
        start, end = compute_renewal_dates(
            current_end_date=date(2026, 12, 4),
            payment_date=date(2026, 12, 4),
            duration_days=30,
            renewal_mode=RENEWAL_EXTEND,
        )
        assert start == date(2026, 12, 5)
        assert end == date(2027, 1, 3)

    def test_late_renewal_extends_from_expiry_by_default(self):
        # Expired Nov 28, renews on Dec 4 for 30 days -> extends continuously Nov 29 to Dec 28
        start, end = compute_renewal_dates(
            current_end_date=date(2026, 11, 28),
            payment_date=date(2026, 12, 4),
            duration_days=30,
            renewal_mode=RENEWAL_EXTEND,
        )
        assert start == date(2026, 11, 29)
        assert end == date(2026, 12, 28)

    def test_restart_mode_always_starts_on_payment_date(self):
        # Active until Dec 20, RESTART mode -> starts Dec 4
        start, end = compute_renewal_dates(
            current_end_date=date(2026, 12, 20),
            payment_date=date(2026, 12, 4),
            duration_days=90,
            renewal_mode=RENEWAL_RESTART,
        )
        assert start == date(2026, 12, 4)
        assert end == date(2027, 3, 3)

    def test_plan_change_at_renewal_uses_new_plan_duration(self):
        # Switching from Monthly (ended Dec 10) to Annual (365 days) early on Dec 4
        start, end = compute_renewal_dates(
            current_end_date=date(2026, 12, 10),
            payment_date=date(2026, 12, 4),
            duration_days=365,
            renewal_mode=RENEWAL_EXTEND,
        )
        assert start == date(2026, 12, 11)
        assert end == date(2027, 12, 10)

    def test_date_display_format(self):
        assert format_ist_date(date(2026, 12, 4)) == "04 Dec 2026"
