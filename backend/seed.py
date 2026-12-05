"""Idempotent database seed script for GlaDesk with 40 realistic demo members."""

from datetime import date, datetime, timedelta, timezone
import bcrypt

from sqlalchemy import select

from app.database import SessionLocal
from app.models import (
    DEFAULT_API_TEMPLATE_NAMES,
    DEFAULT_WHATSAPP_TEMPLATES,
    AuditLog,
    Member,
    Membership,
    Payment,
    Plan,
    ReminderLog,
    Setting,
    User,
)
from app.services.membership import normalize_indian_phone, today_ist


def hash_password(plain: str) -> str:
    """Hash a plaintext password using bcrypt."""
    return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


DEMO_MEMBERS: list[tuple[str, str, int, str, int, str, bool, bool, str | None]] = [
    # (full_name, raw_phone, user_code, plan_name, end_offset_days, pay_method, opt_in, archived, status_override)
    ("Rahul Sharma", "9876543210", 101, "Quarterly", 2, "UPI", True, False, None),
    ("Priya Verma", "9123456789", 102, "Monthly", 1, "CASH", True, False, None),
    ("Amit Kumar", "9811122334", 103, "Half-Yearly", -3, "UPI", True, False, None),
    ("Vikram Nair", "9820045123", 104, "Annual", 4, "CARD", True, False, None),
    ("Rohit Singh", "9876500112", 105, "Quarterly", -2, "UPI", True, False, None),
    ("Rohini Das", "9910088776", 106, "Annual", 51, "UPI", True, False, None),
    ("Karan Malhotra", "9818011223", 107, "Quarterly", 65, "UPI", True, False, None),
    ("Neha Kapoor", "9899033445", 108, "Monthly", 0, "CASH", True, False, None),
    ("Arjun Deshmukh", "9765432109", 109, "Monthly", 5, "UPI", True, False, None),
    ("Sneha Iyer", "9845012345", 110, "Quarterly", 5, "UPI", True, False, None),
    ("Manish Tiwari", "9930123456", 111, "Monthly", 2, "CASH", True, False, None),
    ("Pooja Joshi", "9822098765", 112, "Half-Yearly", 0, "UPI", True, False, None),
    ("Siddharth Rao", "9900112233", 113, "Monthly", -1, "CASH", True, False, None),
    ("Ananya Menon", "9840055667", 114, "Quarterly", -3, "UPI", True, False, None),
    ("Deepak Chawla", "9810223344", 115, "Monthly", -7, "CASH", True, False, None),
    ("Kavita Kulkarni", "9823011224", 116, "Annual", -12, "UPI", False, False, None),
    ("Ramesh Yadav", "9891122335", 117, "Monthly", 14, "CASH", True, False, "FROZEN"),
    ("Meera Krishnan", "9841066778", 118, "Half-Yearly", 80, "CARD", True, False, "FROZEN"),
    ("Varun Bansal", "9871144556", 119, "Quarterly", 22, "UPI", True, False, None),
    ("Divya Shetty", "9880077889", 120, "Monthly", 18, "UPI", True, False, None),
    ("Nikhil Saxena", "9811556677", 121, "Annual", 210, "UPI", True, False, None),
    ("Ritu Agarwal", "9829033446", 122, "Half-Yearly", 110, "CARD", True, False, None),
    ("Harsh Vardhan", "9958012340", 123, "Quarterly", 38, "CASH", True, False, None),
    ("Swati Mishra", "9711223344", 124, "Monthly", 9, "UPI", True, False, None),
    ("Gaurav Chatterjee", "9830099887", 125, "Annual", 300, "UPI", True, False, None),
    ("Shruti Hegde", "9845566770", 126, "Quarterly", 44, "CASH", True, False, None),
    ("Akash Pandey", "9911889900", 127, "Monthly", 3, "UPI", True, False, None),
    ("Tanvi Gokhale", "9821177665", 128, "Half-Yearly", 15, "UPI", False, False, None),
    ("Saurabh Jain", "9826044332", 129, "Quarterly", 72, "CASH", True, False, None),
    ("Aditi Sen", "9831155443", 130, "Monthly", 11, "UPI", True, False, None),
    ("Pranav Kulkarni", "9860022110", 131, "Annual", 160, "CARD", True, False, None),
    ("Nandini Bose", "9874011998", 132, "Quarterly", 29, "UPI", True, False, None),
    ("Kunal Bedi", "9814088552", 133, "Monthly", -5, "CASH", True, False, None),
    ("Ishita Roy", "9836077441", 134, "Half-Yearly", 95, "UPI", True, False, None),
    ("Vivek Dubey", "9926033118", 135, "Monthly", 7, "CASH", True, False, None),
    ("Simran Kaur", "9815099227", 136, "Quarterly", 54, "UPI", True, False, None),
    ("Rajesh Pillai", "9847011883", 137, "Annual", 245, "CARD", True, False, None),
    ("Payal Chauhan", "9897044662", 138, "Monthly", 1, "UPI", False, False, None),
    ("Tarun Bhardwaj", "9810998811", 139, "Quarterly", -18, "CASH", True, True, None),
    ("Mona Ghosh", "9830112299", 140, "Monthly", 20, "UPI", True, False, None),
]


def seed_database() -> None:
    """Populate initial users, plans, settings, and 40 realistic demo members."""
    db = SessionLocal()
    try:
        today = today_ist()
        now_utc = datetime.now(timezone.utc)

        # 1. Users
        owner = db.scalar(select(User).where(User.username == "owner"))
        if owner is None:
            owner = User(
                name="Rajiv Kapoor (Owner)",
                username="owner",
                password_hash=hash_password("owner123"),
                role="OWNER",
                is_active=True,
                token_version=0,
                must_change_password=True,
            )
            db.add(owner)

        staff = db.scalar(select(User).where(User.username == "desk"))
        if staff is None:
            staff = User(
                name="Partner 2 (Desk)",
                username="desk",
                password_hash=hash_password("staff123"),
                role="OWNER",
                is_active=True,
                token_version=0,
                must_change_password=True,
            )
            db.add(staff)
        db.flush()

        # 2. Plans
        plan_defs = [
            ("Monthly", 30, 1000),
            ("Quarterly", 90, 2700),
            ("Half-Yearly", 180, 5000),
            ("Annual", 365, 9000),
        ]
        plans_by_name: dict[str, Plan] = {}
        for name, duration_days, price in plan_defs:
            plan = db.scalar(select(Plan).where(Plan.name == name))
            if plan is None:
                plan = Plan(name=name, duration_days=duration_days, price=price, is_active=True)
                db.add(plan)
                db.flush()
            plans_by_name[name] = plan

        # 3. Settings (single row)
        setting = db.get(Setting, 1)
        if setting is None:
            setting = Setting(
                id=1,
                gym_name="GlaDesk",
                gym_phone="+919876543210",
                grace_period_days=0,
                reminder_days_before="5,2",
                renewal_mode="EXTEND_FROM_EXPIRY",
                messaging_channel="link",
                whatsapp_templates=dict(DEFAULT_WHATSAPP_TEMPLATES),
                api_template_names=dict(DEFAULT_API_TEMPLATE_NAMES),
            )
            db.add(setting)
            db.flush()

        # 4. Members (40 across all statuses)
        if db.scalar(select(Member.id).limit(1)) is None:
            for idx, (
                full_name,
                raw_phone,
                user_code,
                plan_name,
                end_offset_days,
                pay_method,
                opt_in,
                archived,
                status_override,
            ) in enumerate(DEMO_MEMBERS):
                phone = normalize_indian_phone(raw_phone)
                plan = plans_by_name[plan_name]
                end_date = today + timedelta(days=end_offset_days)
                start_date = end_date - timedelta(days=plan.duration_days - 1)
                joined_on = min(start_date, today - timedelta(days=30 + idx * 3))

                member = Member(
                    user_code=user_code,
                    full_name=full_name,
                    phone=phone,
                    joined_on=joined_on,
                    notes="Morning batch" if idx % 3 == 0 else ("Evening batch" if idx % 3 == 1 else ""),
                    whatsapp_opt_in=opt_in,
                    whatsapp_opt_in_at=now_utc if opt_in else None,
                    is_archived=archived,
                )
                db.add(member)
                db.flush()

                handler_user_id = owner.id if idx % 2 == 0 else staff.id
                membership = Membership(
                    member_id=member.id,
                    plan_id=plan.id,
                    plan_name=plan.name,
                    duration_days=plan.duration_days,
                    start_date=start_date,
                    end_date=end_date,
                    amount_due=plan.price,
                    status_override=status_override,
                    created_by=handler_user_id,
                    event_type="NEW_JOIN",
                )
                db.add(membership)
                db.flush()

                # Spread payment dates between today and recent weeks for realistic dashboard/reports
                if idx in (0, 6, 18, 20):
                    paid_on_dt = now_utc - timedelta(hours=idx % 5)
                else:
                    paid_on_dt = datetime.combine(
                        min(start_date, today), datetime.min.time(), tzinfo=timezone.utc
                    ) + timedelta(hours=4)

                payment = Payment(
                    member_id=member.id,
                    membership_id=membership.id,
                    amount_paid=plan.price,
                    method=pay_method,
                    paid_on=paid_on_dt,
                    received_by=handler_user_id,
                    note="Seeded payment",
                )
                db.add(payment)

                # Add sample reminder logs for a few members so Reminders screen looks real on first boot
                if end_offset_days == 2 and idx == 0:
                    db.add(
                        ReminderLog(
                            member_id=member.id,
                            membership_id=membership.id,
                            reminder_type="T_MINUS_2",
                            target_end_date=end_date,
                            channel="WHATSAPP_LINK",
                            status="PENDING",
                            generated_on=today,
                        )
                    )
                elif end_offset_days == 0 and idx == 7:
                    db.add(
                        ReminderLog(
                            member_id=member.id,
                            membership_id=membership.id,
                            reminder_type="EXPIRY_DAY",
                            target_end_date=end_date,
                            channel="WHATSAPP_LINK",
                            status="SENT",
                            generated_on=today,
                            sent_at=now_utc - timedelta(hours=1),
                            sent_by=staff.id,
                        )
                    )
                elif end_offset_days == -3 and idx == 2:
                    db.add(
                        ReminderLog(
                            member_id=member.id,
                            membership_id=membership.id,
                            reminder_type="OVERDUE_3",
                            target_end_date=end_date,
                            channel="WHATSAPP_LINK",
                            status="PENDING",
                            generated_on=today,
                        )
                    )

            db.add(
                AuditLog(
                    user_id=owner.id,
                    action="SEED_DATABASE",
                    entity="system",
                    entity_id=None,
                    details={"members_seeded": len(DEMO_MEMBERS)},
                )
            )

        db.commit()
        print(f"Seed complete: 4 plans, 2 users, {len(DEMO_MEMBERS)} members.")
    finally:
        db.close()


if __name__ == "__main__":
    seed_database()
