import datetime as dt
import hashlib
import hmac
import secrets

import pyotp
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.production.models import User, UserSession


HASH_ITERATIONS = 260_000
SESSION_HOURS = 12


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def hash_password(password: str, salt: str | None = None, iterations: int = HASH_ITERATIONS) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), iterations)
    return f"pbkdf2_sha256${iterations}${salt}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algorithm, iterations_raw, salt, expected = stored_hash.split("$", 3)
    except ValueError:
        return False
    if algorithm != "pbkdf2_sha256":
        return False
    candidate = hash_password(password, salt=salt, iterations=int(iterations_raw)).split("$", 3)[3]
    return hmac.compare_digest(candidate, expected)


def verify_totp(secret: str, code: str) -> bool:
    return pyotp.TOTP(secret).verify(code, valid_window=1)


def create_user_session(session: Session, user: User) -> tuple[str, str, UserSession]:
    raw_token = secrets.token_urlsafe(32)
    csrf_token = secrets.token_urlsafe(32)
    auth_session = UserSession(
        user_id=user.id,
        token_hash=_sha256(raw_token),
        csrf_token_hash=_sha256(csrf_token),
        expires_at=dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=SESSION_HOURS),
    )
    session.add(auth_session)
    session.flush()
    return raw_token, csrf_token, auth_session


def rotate_csrf(session: Session, auth_session: UserSession) -> str:
    csrf_token = secrets.token_urlsafe(32)
    auth_session.csrf_token_hash = _sha256(csrf_token)
    session.add(auth_session)
    return csrf_token


def load_session(session: Session, raw_token: str | None) -> UserSession | None:
    if not raw_token:
        return None
    token_hash = _sha256(raw_token)
    auth_session = session.scalar(select(UserSession).where(UserSession.token_hash == token_hash))
    if not auth_session:
        return None
    now = dt.datetime.now(dt.timezone.utc)
    expires_at = auth_session.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=dt.timezone.utc)
    if auth_session.revoked_at is not None or expires_at <= now:
        return None
    return auth_session


def csrf_matches(auth_session: UserSession, csrf_token: str | None) -> bool:
    if not csrf_token:
        return False
    return hmac.compare_digest(auth_session.csrf_token_hash, _sha256(csrf_token))

