"""Shared pytest fixtures for GlaDesk backend tests."""

from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.auth import hash_password, login_rate_limiter, password_confirm_limiter
from app.config import get_config
from app.database import Base, build_engine, get_db
from app.main import create_app
from app.models import DEFAULT_API_TEMPLATE_NAMES, DEFAULT_WHATSAPP_TEMPLATES, Plan, Setting, User


@pytest.fixture()
def test_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Create an isolated SQLite DB, backup dir, upload dir, and config per test."""
    db_file = tmp_path / "test_gymdesk.db"
    backup_dir = tmp_path / "backups"
    upload_dir = tmp_path / "uploads"

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file.as_posix()}")
    monkeypatch.setenv("JWT_SECRET", "test-secret-key-for-pytest-only-12345")
    monkeypatch.setenv("BACKUP_DIR", str(backup_dir))
    monkeypatch.setenv("UPLOAD_DIR", str(upload_dir))
    monkeypatch.setenv("ENABLE_SCHEDULER", "false")
    monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN", "")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "")
    monkeypatch.setenv("WHATSAPP_BUSINESS_ACCOUNT_ID", "")
    monkeypatch.setenv("WHATSAPP_VERIFY_TOKEN", "")
    monkeypatch.setenv("WHATSAPP_APP_SECRET", "")

    get_config.cache_clear()
    login_rate_limiter.clear()
    password_confirm_limiter.clear()

    engine = build_engine(f"sqlite:///{db_file.as_posix()}")
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
    )

    with TestingSessionLocal() as db:
        owner = User(
            name="Owner User",
            username="owner",
            password_hash=hash_password("owner123"),
            role="OWNER",
            is_active=True,
        )
        staff = User(
            name="Staff User",
            username="desk",
            password_hash=hash_password("staff123"),
            role="STAFF",
            is_active=True,
        )
        db.add_all([owner, staff])
        db.add_all(
            [
                Plan(name="Monthly", duration_days=30, price=1000, is_active=True),
                Plan(name="Quarterly", duration_days=90, price=2700, is_active=True),
                Plan(name="Half-Yearly", duration_days=180, price=5000, is_active=True),
                Plan(name="Annual", duration_days=365, price=9000, is_active=True),
            ]
        )
        db.add(
            Setting(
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
        )
        db.commit()

    yield TestingSessionLocal

    engine.dispose()
    get_config.cache_clear()


@pytest.fixture()
def db_session(test_env):
    """Provide a raw SQLAlchemy session bound to the isolated test DB."""
    with test_env() as db:
        yield db


@pytest.fixture()
def client(test_env):
    """Provide a FastAPI TestClient wired to the isolated test DB."""
    app = create_app()

    def _override_get_db():
        with test_env() as db:
            yield db

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as tc:
        yield tc


def auth_headers(client: TestClient, username: str, password: str) -> dict[str, str]:
    resp = client.post("/api/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
