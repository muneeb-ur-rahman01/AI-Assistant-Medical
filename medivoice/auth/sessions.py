"""Login sessions: opaque random tokens, hashed at rest, with absolute and idle expiry, plus login throttling."""
from __future__ import annotations

import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import timedelta

from sqlalchemy.orm import Session

from ..crypto import sha256
from ..models import AuthSession, User, as_utc, utcnow

ABSOLUTE_TTL = timedelta(hours=12)
IDLE_TTL = timedelta(minutes=60)
TOUCH_INTERVAL = timedelta(seconds=60)
MAX_FAILED_LOGINS = 5
LOCKOUT = timedelta(minutes=15)


def create(db: Session, user: User) -> tuple[str, AuthSession]:
    token = secrets.token_urlsafe(32)
    row = AuthSession(user_id=user.id, token_hash=sha256(token), csrf_token=secrets.token_urlsafe(24),
                      expires_at=utcnow() + ABSOLUTE_TTL)
    db.add(row)
    return token, row


def resolve(db: Session, token: str) -> AuthSession | None:
    row = db.query(AuthSession).filter_by(token_hash=sha256(token)).one_or_none()
    if row is None or row.revoked_at is not None:
        return None
    now = utcnow()
    if as_utc(row.expires_at) <= now or as_utc(row.last_seen_at) + IDLE_TTL <= now:
        return None
    if now - as_utc(row.last_seen_at) > TOUCH_INTERVAL:
        row.last_seen_at = now
        db.commit()
    return row


def revoke(db: Session, row: AuthSession) -> None:
    row.revoked_at = utcnow()


def revoke_all(db: Session, user_id: str, except_id: str | None = None) -> int:
    rows = db.query(AuthSession).filter(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None)).all()
    n = 0
    for r in rows:
        if r.id != except_id:
            r.revoked_at = utcnow()
            n += 1
    return n


def is_locked(user: User) -> bool:
    return user.locked_until is not None and as_utc(user.locked_until) > utcnow()


def register_failure(user: User) -> None:
    user.failed_logins = (user.failed_logins or 0) + 1
    if user.failed_logins >= MAX_FAILED_LOGINS:
        user.locked_until = utcnow() + LOCKOUT
        user.failed_logins = 0


class IpThrottle:
    """In-process sliding-window limit on login attempts per client address. Use a shared store
    (Redis) or the reverse proxy for multi-instance deployments."""

    def __init__(self, limit: int = 30, window_s: int = 300):
        self.limit, self.window = limit, window_s
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] > self.window:
                q.popleft()
            if len(q) >= self.limit:
                return False
            q.append(now)
            return True

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


login_throttle = IpThrottle()
