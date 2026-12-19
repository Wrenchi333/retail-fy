"""Two-step login codes against the RFC 6238 examples, plus clock drift, reuse and backup codes."""

import base64

from app.core.totp import code_at, hash_backup_code, matching_step, new_backup_codes, new_secret, otpauth_url

RFC_SECRET = base64.b32encode(b"12345678901234567890").decode()  # the RFC's SHA-1 test key


def test_rfc_6238_examples():
    # RFC 6238 appendix B gives 8 digits; authenticator apps show the last 6.
    for t, expected in [(59, "94287082"), (1111111109, "07081804"), (1234567890, "89005924"), (2000000000, "69279037")]:
        assert code_at(RFC_SECRET, t // 30) == expected[-6:]


def test_drift_and_reuse():
    now = 1_800_000_000.0
    step = int(now // 30)
    assert matching_step(RFC_SECRET, code_at(RFC_SECRET, step), None, now) == step
    assert matching_step(RFC_SECRET, code_at(RFC_SECRET, step - 1), None, now) == step - 1  # phone a little slow
    assert matching_step(RFC_SECRET, code_at(RFC_SECRET, step - 2), None, now) is None  # too old
    assert matching_step(RFC_SECRET, code_at(RFC_SECRET, step), step, now) is None  # already used
    assert matching_step(RFC_SECRET, "12 34", None, now) is None and matching_step(RFC_SECRET, "abcdef", None, now) is None


def test_secret_url_and_backup_codes():
    secret = new_secret()
    assert len(base64.b32decode(secret)) == 20
    assert otpauth_url(secret, "a@b.in").startswith("otpauth://totp/Retail-FY:a%40b.in?secret=")
    codes = new_backup_codes()
    assert len(set(codes)) == 8 and all(len(c) == 9 and c[4] == "-" for c in codes)
    assert hash_backup_code(codes[0]) == hash_backup_code(" " + codes[0].upper().replace("-", "") + " ")
