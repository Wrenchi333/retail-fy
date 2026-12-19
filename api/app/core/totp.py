"""Two-step login codes: time-based one-time passwords (RFC 6238), the 6-digit codes Google Authenticator shows.

Standard library only. A code is HMAC-SHA1(secret, number of 30-second steps since 1970), cut to 6 digits.
"""

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

STEP = 30
DIGITS = 6
BACKUP_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # no 0/o, 1/l/i, which people misread


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode()  # 160 bits, as RFC 4226 recommends


def code_at(secret: str, step: int) -> str:
    mac = hmac.new(base64.b32decode(secret), struct.pack(">Q", step), hashlib.sha1).digest()
    offset = mac[-1] & 0x0F
    number = int.from_bytes(mac[offset : offset + 4], "big") & 0x7FFFFFFF
    return str(number % 10**DIGITS).zfill(DIGITS)


def matching_step(secret: str, code: str, last_step: int | None, now: float | None = None) -> int | None:
    """The time step a code belongs to, allowing one step of clock drift either way; None if it doesn't match.

    Steps at or before ``last_step`` are refused, so a code that was already used can't be used again.
    """
    code = code.replace(" ", "")
    if len(code) != DIGITS or not code.isdigit():
        return None
    current = int((time.time() if now is None else now) // STEP)
    for step in (current - 1, current, current + 1):
        if (last_step is None or step > last_step) and hmac.compare_digest(code_at(secret, step), code):
            return step
    return None


def otpauth_url(secret: str, account: str, issuer: str = "Retail-FY") -> str:
    """What the QR code holds: authenticator apps read the secret, the app name and the account from it."""
    return f"otpauth://totp/{quote(issuer)}:{quote(account)}?secret={secret}&issuer={quote(issuer)}&digits={DIGITS}&period={STEP}"


def new_backup_codes(count: int = 8) -> list[str]:
    """One-use codes for a lost phone, like 'k7mq-2xpa' (8 characters, about 40 bits each)."""
    codes = ["".join(secrets.choice(BACKUP_ALPHABET) for _ in range(8)) for _ in range(count)]
    return [f"{c[:4]}-{c[4:]}" for c in codes]


def hash_backup_code(code: str) -> str:
    # SHA-256 is enough here: the codes are random (not chosen by people) and wrong guesses are rate-limited.
    return hashlib.sha256(code.strip().lower().replace("-", "").replace(" ", "").encode()).hexdigest()
