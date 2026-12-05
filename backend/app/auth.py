"""Authentication, password hashing, JWT tokens, RBAC guards, and rate limiters."""

from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
import re
import threading
import time
from typing import Annotated

import bcrypt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_config
from app.database import get_db
from app.models import User

bearer_scheme = HTTPBearer(auto_error=False)

USERNAME_RE = re.compile(r"^[A-Za-z0-9_.]{4,30}$")


def validate_and_normalize_username(raw: str) -> str:
    """Validate 4-30 chars (letters/numbers/underscore/dot) and normalize to lowercase."""
    cleaned = (raw or "").strip()
    if not USERNAME_RE.match(cleaned):
        raise ValueError(
            "Username must be 4-30 characters using only letters, numbers, underscore (_), or dot (.)."
        )
    return cleaned.lower()


def validate_password_policy(
    new_password: str,
    username: str,
    current_password_hash: str | None = None,
) -> None:
    """Enforce password policy: min 8 chars, != username, and != current password."""
    if len(new_password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    if new_password.strip().lower() == username.strip().lower():
        raise ValueError("Password cannot be the same as your username.")
    if current_password_hash is not None and verify_password(new_password, current_password_hash):
        raise ValueError("New password must differ from your current password.")


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter."""

    def __init__(
        self,
        max_attempts: int = 5,
        window_seconds: int = 60,
        detail: str = "Too many login attempts. Please wait a minute and try again.",
    ) -> None:
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self.detail = detail
        self._attempts: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def ensure_allowed(self, key: str) -> None:
        """Raise 429 if the key is currently locked out without recording an attempt."""
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            dq = self._attempts[key]
            while dq and dq[0] < cutoff:
                dq.popleft()
            if len(dq) >= self.max_attempts:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=self.detail,
                )

    def record_failure(self, key: str) -> None:
        """Record a failed attempt (and raise 429 if limit just reached or exceeded)."""
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            dq = self._attempts[key]
            while dq and dq[0] < cutoff:
                dq.popleft()
            dq.append(now)

    def check_and_record(self, key: str) -> None:
        """Record an attempt and raise 429 if the window limit is exceeded."""
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            dq = self._attempts[key]
            while dq and dq[0] < cutoff:
                dq.popleft()
            if len(dq) >= self.max_attempts:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=self.detail,
                )
            dq.append(now)

    def reset_key(self, key: str) -> None:
        with self._lock:
            self._attempts.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._attempts.clear()


login_rate_limiter = SlidingWindowRateLimiter(
    max_attempts=5,
    window_seconds=60,
    detail="Too many login attempts. Please wait a minute and try again.",
)
password_confirm_limiter = SlidingWindowRateLimiter(
    max_attempts=5,
    window_seconds=900,
    detail="Too many wrong current password attempts. Account changes locked for 15 minutes.",
)


def hash_password(plain: str) -> str:
    """Hash a plaintext password using bcrypt."""
    return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, password_hash: str) -> bool:
    """Verify a plaintext password against a bcrypt hash."""
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def create_access_token(user: User) -> str:
    """Issue a signed HS256 JWT for the given user including token_version."""
    cfg = get_config()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.id),
        "username": user.username,
        "role": user.role,
        "tv": user.token_version,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=cfg.jwt_expire_hours)).timestamp()),
    }
    return jwt.encode(payload, cfg.jwt_secret, algorithm="HS256")


def get_current_user_allow_password_change(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: Annotated[Session, Depends(get_db)],
) -> User:
    """Authenticate Bearer JWT and verify token_version without blocking must_change_password."""
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    cfg = get_config()
    try:
        payload = jwt.decode(credentials.credentials, cfg.jwt_secret, algorithms=["HS256"])
        user_id = int(payload["sub"])
        token_version = int(payload.get("tv", -1))
    except (jwt.PyJWTError, KeyError, ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session token.",
        ) from exc

    user = db.scalar(select(User).where(User.id == user_id))
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is inactive or not found.",
        )
    if token_version != user.token_version:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session invalidated after password or account update. Please sign in again.",
        )
    return user


def get_current_user(
    user: Annotated[User, Depends(get_current_user_allow_password_change)],
) -> User:
    """Resolve authenticated user and enforce must_change_password before app actions."""
    if user.must_change_password:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "MUST_CHANGE_PASSWORD",
                "message": "You must change your temporary password before continuing.",
            },
        )
    return user


def require_owner(current_user: Annotated[User, Depends(get_current_user)]) -> User:
    """Enforce OWNER role on protected administrative endpoints."""
    if current_user.role != "OWNER":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Owner access required.",
        )
    return current_user


def get_client_ip(request: Request) -> str:
    """Extract client IP address respecting X-Forwarded-For when behind a proxy."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"
