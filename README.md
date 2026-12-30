# GlaDesk — Gym Membership, Expiry & WhatsApp Reminder Manager

GlaDesk is a mobile-first web application designed for a single Indian gym's reception desk to replace a paper membership diary. It tracks members, memberships, INR (`₹`) payments, IST (`Asia/Kolkata`) expiry statuses, and daily WhatsApp expiry reminders in both **Link Mode** (`wa.me` click-to-send, zero cost) and **WhatsApp Cloud API Mode** (direct Meta Graph API integration).

> **Scope Note:** Fingerprint door-machine integration, device IDs, device queues, and door export scripts are intentionally out of scope.

---

## Tech Stack

- **Backend:** Python 3.11+ (verified on 3.13.5), FastAPI, SQLAlchemy 2.x, Alembic, APScheduler, httpx, bcrypt, PyJWT
- **Database:** SQLite (default, WAL mode) — configurable via `DATABASE_URL` to PostgreSQL without code changes
- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS (zero UI component library, mobile-first 390px + desktop responsive)

---

## Quick Start (Local Development)

### 1. Environment Configuration
Copy `.env.example` to `.env` inside `gymdesk/` and set a strong `JWT_SECRET`:
```powershell
copy .env.example .env
```

### 2. Backend Setup
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe seed.py
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```

Seeded demo accounts (both have `must_change_password = true`, so you will be prompted to set a new password on first login):
- **Owner (full access):** username `owner` / password `owner123`
- **Staff (reception desk):** username `desk` / password `staff123`

`seed.py` populates 4 plans (`Monthly`, `Quarterly`, `Half-Yearly`, `Annual`) and **40 realistic demo members** across Active, Expiring Soon, Expired, Frozen, Opted-out, and Archived states.

### 3. Frontend Setup
```powershell
cd frontend
npm.cmd install
npm.cmd run dev
```
Open `http://localhost:5173` (Vite proxies `/api`, `/webhooks`, and `/uploads` to `http://127.0.0.1:8000`).

---

## Architecture & Implementation Notes

Where decisions were left open in the specification, the simplest reliable option was chosen:
- **Authentication:** HS256 Bearer JWT (`PyJWT`) with `bcrypt` password hashing and an in-memory sliding-window rate limiter on `POST /api/auth/login` (5 attempts/minute per IP+username).
- **Member User ID (`#user_code`) & Custom Plan:** Preserved from the reception UI prototypes (`#186` searchable member code on `members` and `Monthly` / `Quarterly` / `Custom` pills on the New Member form) while keeping door-machine integrations strictly excluded.
- **Timezone & Formatting:** All timestamps are stored in UTC; all business-date comparisons (`ACTIVE`, `EXPIRING_SOON`, `EXPIRED`, daily reminders, daily/monthly collections) run in `Asia/Kolkata` (IST) and display as `DD MMM YYYY` and INR `₹`.
- **Backups & Photos:** Nightly SQLite hot snapshots run via `sqlite3.Connection.backup()` at `02:00 IST` into `BACKUP_DIR` with 14-day retention (plus an Owner **Download Backup** button). Member photos are stored locally under `UPLOAD_DIR/photos/`.

---

## Meta WhatsApp Templates (Copy-Paste Reference)

When using **API Mode**, reminders are business-initiated and **must** use pre-approved Utility templates in Meta's WhatsApp Manager (Category: `UTILITY`, Language: `en`). Meta does not allow templates to start or end with a variable, and requires sample values for review.

| Reminder Type | Default Template Name | Exact Template Body | Sample Values |
| :--- | :--- | :--- | :--- |
| `T_MINUS_5` | `gymdesk_expiry_5d` | `Hi {{1}}, your {{2}} membership expires on {{3}}, which is {{4}} days from now. Please renew to keep your access uninterrupted.` | `{{1}}`: `Rahul Sharma`<br>`{{2}}`: `GlaDesk`<br>`{{3}}`: `09 Dec 2026`<br>`{{4}}`: `5` |
| `T_MINUS_2` | `gymdesk_expiry_2d` | `Hi {{1}}, a reminder from {{2}}: your membership expires on {{3}}, in {{4}} days. Please renew at the front desk or by UPI.` | `{{1}}`: `Priya Verma`<br>`{{2}}`: `GlaDesk`<br>`{{3}}`: `06 Dec 2026`<br>`{{4}}`: `2` |
| `EXPIRY_DAY` | `gymdesk_expiry_today` | `Hi {{1}}, your {{2}} membership expires today, {{3}}. Please renew today to avoid any interruption.` | `{{1}}`: `Neha Kapoor`<br>`{{2}}`: `GlaDesk`<br>`{{3}}`: `04 Dec 2026` |
| `OVERDUE_3` | `gymdesk_overdue` | `Hi {{1}}, your {{2}} membership expired on {{3}}. Please renew whenever you are ready.` | `{{1}}`: `Amit Kumar`<br>`{{2}}`: `GlaDesk`<br>`{{3}}`: `01 Dec 2026` |

---

## Going Live with the WhatsApp Cloud API

> **Important Billing Notice:** Meta bills per delivered template message according to its current rate card for India (Utility vs. Marketing rates). Always review Meta's official pricing page before enabling API mode, as rates change periodically: https://developers.facebook.com/docs/whatsapp/pricing

Follow these steps to switch from free Link Mode (`wa.me`) to automated sending through Meta directly (no third-party BSP):

1. **Create a Meta Business account & complete business verification:** Go to [Meta Business Suite](https://business.facebook.com/) and verify your gym's business details.
2. **Create a Meta developer app & add WhatsApp:** In [Meta for Developers](https://developers.facebook.com/), create a Business-type app and add the **WhatsApp** product.
3. **Register a phone number for the API:** Add and verify your gym's sender phone number inside **WhatsApp → API Setup**.
   - **Important:** A number registered on the WhatsApp Cloud API is **dedicated to the API**—you generally cannot run the regular consumer WhatsApp or WhatsApp Business mobile app on the same number once migrated (unless enrolled in Meta's supported WhatsApp Business App Coexistence flow). Use a dedicated desk/SIM number or review Meta's current phone-number guidance before migrating your primary phone: https://developers.facebook.com/docs/whatsapp/cloud-api/phone-numbers
4. **Create a System User & generate a permanent access token:** In **Business Settings → System Users**, create an Admin system user, assign your Meta app and WhatsApp Business Account (WABA) with `whatsapp_business_messaging` and `whatsapp_business_management` permissions, and generate a **permanent** token (never use the temporary 24-hour test token in production).
5. **Add a payment method & fund billing:** In **Business Settings → Billing & Payments**, add a valid credit/debit card (international transactions enabled) to cover per-message template charges.
6. **Submit the four templates above and wait for approval:** In **WhatsApp Manager → Message Templates**, submit `gymdesk_expiry_5d`, `gymdesk_expiry_2d`, `gymdesk_expiry_today`, and `gymdesk_overdue` under the `UTILITY` category with the exact bodies and sample values listed above.
7. **Configure the webhook URL and verify token:** Deploy GlaDesk behind **public HTTPS**, then in **WhatsApp → Configuration**, set:
   - **Callback URL:** `https://<your-domain>/webhooks/whatsapp`
   - **Verify token:** the exact `WHATSAPP_VERIFY_TOKEN` from your `.env`
   - Subscribe to the **`messages`** webhook field so `SENT`, `DELIVERED`, `READ`, and `FAILED` statuses update automatically.
8. **Set environment variables, test, and switch channel:** Populate `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_BUSINESS_ACCOUNT_ID`, `WHATSAPP_VERIFY_TOKEN`, and `WHATSAPP_APP_SECRET` in `.env`, restart the backend, open **Settings → Test WhatsApp Cloud API Message** and click **Send test message**, then switch **Messaging Channel** from `Link Mode` to `Meta Cloud API` and save.

---

## Changing Your Username and Password

- Every signed-in user (**Owner** and **Staff**) can open **My Account** by clicking their `@username` pill in the top header.
- Changing either username or password requires confirming the **current password**.
- **Username rules:** 4–30 characters (`letters`, `numbers`, `_`, `.`), stored and matched case-insensitively.
- **Password rules:** Minimum 8 characters, cannot match your username, and must differ from your current password.
- Changing your password increments `token_version` on your user record—immediately invalidating all other active sessions/tokens while keeping your current session signed in with a fresh token.
- Five wrong current-password attempts lock account changes for **15 minutes**.
- **Owner Staff Management (Settings → Staff Accounts):** Owners can edit a staff member's name/username, activate or deactivate accounts (without deleting history; cannot deactivate yourself or the last active Owner), and issue a temporary password that forces a password change at next login (`must_change_password = true`).

---

## History and Who Processed Each Membership

- Every membership creation path (**Add Member**, **Renew**, and **Bulk Import**) records `created_by` (matching `payments.received_by`) and `event_type` (`NEW_JOIN` or `RENEWAL`).
- The **History** tab lists events newest-first with date/time (IST), member link, `NEW MEMBER` / `RENEWAL` / `VOIDED` / `Edited` badges, validity period, payment amount/method, and the processor's name (showing `(inactive)` if deactivated).
- **Visibility:** `OWNER` sees all events and staff filters; `STAFF` sees only events they processed (enforced in the API). Member Detail also shows that member's visible History events, and **Reports → By Staff** aggregates collections by staff for any chosen date range.

---

## Editing and Voiding Entries (Rules and Permissions)

- **Editing:** Click **Details → Edit Entry** on any History row to edit Plan, Start Date (End Date recomputes automatically as `start_date + duration - 1`; Owner can manually override), Amount Paid, Payment Method, Note, or (Owner-only) Processed By. A mandatory **Edit Reason** and a **Before / After confirmation** are required before saving.
- **Permissions:** `OWNER` can edit any non-voided, non-archived entry anytime; `STAFF` can edit only their own entries within **24 hours** of creation (and cannot reassign Processed By).
- **Safety & Side Effects:** Overlapping membership dates and invalid dependent shifts are rejected. Membership and linked payment updates execute in one atomic database transaction. Changing the current membership's end date marks stale `PENDING` reminders as `SKIPPED` (`"membership edited"`), preserves `SENT`/`DELIVERED` rows, and allows the daily job to generate new reminders for the updated end date. Every edit appends before/after JSON and the reason to the read-only **Edit Trail** (`audit_log`).
- **Voiding:** Entries are never hard-deleted. Owners can click **Void** (with a mandatory reason), which sets `is_voided = true` on both the membership and its payment, excludes them from Dashboard/Reports/status calculations, and keeps them visible in History with a `VOIDED` badge.

---

## Upgrading an Existing Database (Migration & Backfill)

> **WARNING — Back Up SQLite First:** Before running migrations on an existing deployment, make a hot backup or file copy of `gymdesk.db` (e.g., `copy gymdesk.db gymdesk.db.bak`).

Run Alembic from `gymdesk/backend`:
```powershell
.\.venv\Scripts\alembic.exe upgrade head
```
Migration `0002_account_and_history` adds the account security columns, membership `created_by`/`event_type`/`edited_*`/`is_voided` fields, `payments.is_voided`, and `reminders_log.target_end_date`, and safely backfills existing rows in place (`NEW_JOIN` for earliest membership per member, `RENEWAL` for later ones, `created_by` from linked payment or first `OWNER` with `note = "backfilled"`).

---

## Running Automated Tests

```powershell
# Backend unit, API, reminder, retry, and mocked Meta webhook tests
cd backend
.\.venv\Scripts\pytest.exe -v

# Frontend TypeScript check & production build
cd ..\frontend
npm.cmd run build
```

## Realtime RS9n Biometric Gate Integration

GlaDesk integrates with the **Realtime RS9n** over ADMS HTTP Push (`/iclock/cdata`, `/iclock/getrequest`, `/iclock/devicecmd`) via a plain-HTTP Nginx relay (since Render forces HTTPS/TLS and the RS9n only speaks plain HTTP `:80`).

1. **Back up your database**, then run migrations (`alembic upgrade head` applies `0005_biometric_rs9n`).
2. Set `BIOMETRIC_RELAY_SECRET` in Render's Environment Variables to a random secret string.
3. On a free-tier Static-IP VPS (AWS EC2 / Oracle Cloud), configure Nginx on port `80` to forward `/iclock/` over HTTPS to your Render app with `X-Relay-Secret` (an exact copy-paste snippet is generated inside **Settings → Realtime RS9n Biometric Device**).
4. On the RS9n (**Menu → Comm. → Cloud Server**), set Server IP to your VPS Static IP and Port to `80`.
5. Configure your RS9n Serial Number (`SN`), date format, grace-period blocking, and auto-sync options directly in **Settings → Realtime RS9n Biometric Device**.

