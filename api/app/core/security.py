import hashlib
import uuid
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Response

from app.config import get_settings

_hasher = PasswordHasher()
ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


# Used to spend the same time on unknown emails as on wrong passwords.
DUMMY_HASH = _hasher.hash("not-a-real-password")


def create_token(user_id: uuid.UUID, shop_id: uuid.UUID, token_version: int) -> str:
    s = get_settings()
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "shop": str(shop_id),
        "ver": token_version,
        "iat": now,
        "exp": now + timedelta(minutes=s.jwt_expire_minutes),
    }
    return jwt.encode(payload, s.jwt_secret.get_secret_value(), algorithm=ALGORITHM)


def decode_token(token: str) -> dict | None:
    try:
        return jwt.decode(
            token,
            get_settings().jwt_secret.get_secret_value(),
            algorithms=[ALGORITHM],
            options={"require": ["sub", "shop", "exp"]},
        )
    except jwt.PyJWTError:
        return None


# Single-purpose tokens: "two-step" (the 5-minute "half signed in" cookie between password and authenticator code),
# "verify" (email check link) and "reset" (forgot-password link). None has a "shop" claim, so decode_token (and so
# every page of the app) refuses them, and each purpose refuses the others.
PENDING_MINUTES = 5


def create_purpose_token(purpose: str, user_id: uuid.UUID, minutes: int, **claims: object) -> str:
    exp = datetime.now(UTC) + timedelta(minutes=minutes)
    payload = {**claims, "sub": str(user_id), "purpose": purpose, "exp": exp}
    return jwt.encode(payload, get_settings().jwt_secret.get_secret_value(), algorithm=ALGORITHM)


def decode_purpose_token(token: str, purpose: str) -> dict | None:
    try:
        claims = jwt.decode(
            token,
            get_settings().jwt_secret.get_secret_value(),
            algorithms=[ALGORITHM],
            options={"require": ["sub", "purpose", "exp"]},
        )
        uuid.UUID(claims["sub"])
    except (jwt.PyJWTError, ValueError):
        return None
    return claims if claims["purpose"] == purpose else None


def password_fingerprint(password_hash: str) -> str:
    """Goes in reset links so a link stops working once the password changes. A hash of the hash: links are readable."""
    return hashlib.sha256(password_hash.encode()).hexdigest()[:16]


def set_session_cookie(response: Response, token: str) -> None:
    s = get_settings()
    response.set_cookie(
        s.cookie_name,
        token,
        max_age=s.jwt_expire_minutes * 60,
        httponly=True,
        secure=s.cookie_secure,
        samesite="lax",
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    s = get_settings()
    response.delete_cookie(s.cookie_name, path="/", httponly=True, secure=s.cookie_secure, samesite="lax")
