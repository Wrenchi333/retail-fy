import uuid
from datetime import UTC, datetime

import segno

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response, status
from sqlalchemy import select

from app.core import totp
from app.core.mail import send_mail

from app.api.deps import CurrentCtx, DbSession, OwnerCtx, get_ctx
from app.config import get_settings
from app.core.dates import today_ist
from app.core.india import STATES
from app.core.rate_limit import RateLimiter
from app.core.security import (
    DUMMY_HASH,
    PENDING_MINUTES,
    clear_session_cookie,
    create_purpose_token,
    create_token,
    decode_purpose_token,
    password_fingerprint,
    hash_password,
    set_session_cookie,
    verify_password,
)
from app.models import Shop, User
from app.schemas.auth import (
    BackupCodesOut,
    CodeIn,
    EmailIn,
    LoginIn,
    MeOut,
    Message,
    ShopOut,
    ResetIn,
    ShopUpdate,
    SignupIn,
    StateOut,
    TwoStepOut,
    TokenIn,
    TwoStepSetupOut,
    UserOut,
)
from app.seed.demo import DEMO_EMAIL, refresh_demo

router = APIRouter(prefix="/api", tags=["auth"])

# No limits are keyed on the caller's IP: every request reaches the API through the web proxy (one shared IP),
# and X-Forwarded-For can be faked by anyone calling the API directly. So:
# - login lockout is per email: 10 failed attempts per 15 minutes (slow argon2 hashing throttles the rest);
login_limiter = RateLimiter(limit=10, window_seconds=15 * 60)
# - sign-ups have one overall cap for the whole server, which no header can get around.
SIGNUP_KEY = "all"
signup_limiter = RateLimiter(limit=100, window_seconds=60 * 60)
# - emails: 3 an hour per address or account, and 200 an hour in all (free email plans allow ~300 a day).
mail_limiter = RateLimiter(limit=3, window_seconds=60 * 60)
mail_total_limiter = RateLimiter(limit=200, window_seconds=60 * 60)
VERIFY_MINUTES = 24 * 60
RESET_MINUTES = 30


def _me(user: User, shop: Shop) -> MeOut:
    shop_out = ShopOut.model_validate(shop)
    shop_out.state_name = STATES.get(shop.state_code, "")
    return MeOut(user=UserOut.model_validate(user), shop=shop_out)


def _sign_in(response: Response, user: User) -> None:
    set_session_cookie(response, create_token(user.id, user.shop_id, user.token_version))


def _pending_cookie() -> str:
    return get_settings().cookie_name + "_2step"


def _may_email(key: str) -> bool:
    if mail_limiter.is_limited(key) or mail_total_limiter.is_limited("all"):
        return False
    mail_limiter.hit(key)
    mail_total_limiter.hit("all")
    return True


def _email_verify_link(background: BackgroundTasks, user: User) -> None:
    token = create_purpose_token("verify", user.id, VERIFY_MINUTES, email=user.email)
    link = f"{get_settings().app_url}/verify-email?token={token}"
    body = (
        f"Hi {user.full_name},\n\nPlease confirm this is your email for Retail-FY by opening this link:\n{link}\n\n"
        "The link works for 24 hours. If you didn't create a Retail-FY account, you can ignore this email."
    )
    background.add_task(send_mail, user.email, "Confirm your email for Retail-FY", body)


def _use_code(user: User, code: str) -> bool:
    """Accept an authenticator code (each only once) or a backup code (which is then used up). Caller commits."""
    step = totp.matching_step(user.totp_secret or "", code, user.totp_last_step)
    if step is not None:
        user.totp_last_step = step
        return True
    hashed = totp.hash_backup_code(code)
    if hashed in user.backup_code_hashes:
        user.backup_code_hashes = [h for h in user.backup_code_hashes if h != hashed]
        return True
    return False


def _check_code(user: User, code: str) -> None:
    """_use_code with the same wrong-guess lockout as passwords: 10 wrong codes per 15 minutes per account."""
    key = f"code:{user.id}"
    if login_limiter.is_limited(key):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many wrong codes. Try again in 15 minutes.")
    if not _use_code(user, code):
        login_limiter.hit(key)
        raise HTTPException(422, "Wrong code")


@router.post("/auth/signup", response_model=MeOut, status_code=status.HTTP_201_CREATED)
def signup(body: SignupIn, response: Response, background: BackgroundTasks, db: DbSession) -> MeOut:
    if signup_limiter.is_limited(SIGNUP_KEY):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many new accounts right now. Please try again later.")
    signup_limiter.hit(SIGNUP_KEY)
    email = body.email.lower()
    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
    if body.gstin and body.gstin[:2] != body.state_code:
        raise HTTPException(422, "GSTIN state code does not match the selected state")

    shop = Shop(name=body.shop_name, state_code=body.state_code, gstin=body.gstin)
    user = User(
        shop=shop,
        email=email,
        password_hash=hash_password(body.password),
        full_name=body.full_name,
        role="owner",
        last_login_at=datetime.now(UTC),
    )
    db.add_all([shop, user])
    db.commit()
    if _may_email(f"user:{user.id}"):
        _email_verify_link(background, user)
    _sign_in(response, user)
    return _me(user, shop)


@router.post("/auth/login", response_model=MeOut | TwoStepOut)
def login(body: LoginIn, response: Response, db: DbSession) -> MeOut | TwoStepOut:
    email = body.email.lower()
    # The demo's password is public, so a lockout would only let one visitor block the demo for everyone else.
    demo = email == DEMO_EMAIL
    if not demo and login_limiter.is_limited(email):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts. Try again in 15 minutes.")
    if demo and get_settings().environment == "prod":
        refresh_demo(db, today_ist())  # the live demo starts fresh each day; a laptop's demo is left alone

    user = db.scalar(select(User).where(User.email == email))
    ok = verify_password(user.password_hash if user else DUMMY_HASH, body.password)
    if not (user and ok and user.is_active):
        if not demo:
            login_limiter.hit(email)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong email or password")

    if user.totp_enabled:  # right password: now the code from the phone, within 5 minutes
        s = get_settings()
        response.set_cookie(
            _pending_cookie(),
            create_purpose_token("two-step", user.id, PENDING_MINUTES, ver=user.token_version),
            max_age=PENDING_MINUTES * 60,
            httponly=True,
            secure=s.cookie_secure,
            samesite="lax",
            path="/api/auth",
        )
        return TwoStepOut()

    user.last_login_at = datetime.now(UTC)
    db.commit()
    _sign_in(response, user)
    return _me(user, user.shop)


@router.post("/auth/login/code", response_model=MeOut)
def login_code(body: CodeIn, request: Request, response: Response, db: DbSession) -> MeOut:
    """Second step of signing in: the authenticator code (or a backup code) after the right password."""
    claims = decode_purpose_token(request.cookies.get(_pending_cookie(), ""), "two-step")
    expired = HTTPException(status.HTTP_401_UNAUTHORIZED, "This took too long. Please sign in again.")
    if not claims:
        raise expired
    # Locked so two requests with the same code can't both get in.
    user = db.scalar(select(User).where(User.id == uuid.UUID(claims["sub"])).with_for_update())
    if not (user and user.is_active and user.totp_enabled and user.token_version == claims.get("ver")):
        raise expired
    _check_code(user, body.code)
    user.last_login_at = datetime.now(UTC)
    db.commit()
    response.delete_cookie(_pending_cookie(), path="/api/auth")
    _sign_in(response, user)
    return _me(user, user.shop)


@router.post("/auth/email/resend", response_model=Message)
def resend_verify_email(background: BackgroundTasks, ctx: CurrentCtx) -> Message:
    if ctx.user.email_verified_at:
        raise HTTPException(status.HTTP_409_CONFLICT, "Your email is already confirmed")
    if not _may_email(f"user:{ctx.user.id}"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many emails. Try again in an hour.")
    _email_verify_link(background, ctx.user)
    return Message(detail=f"Sent a new link to {ctx.user.email}")


@router.post("/auth/email/verify", response_model=Message)
def verify_email(body: TokenIn, db: DbSession) -> Message:
    """The link from the welcome email. Works signed in or out (it may be opened on another device)."""
    claims = decode_purpose_token(body.token, "verify")
    user = db.get(User, uuid.UUID(claims["sub"])) if claims else None
    if not (user and user.email == claims.get("email")):
        raise HTTPException(400, "This link has expired or isn't valid. Sign in and ask for a new one.")
    if not user.email_verified_at:
        user.email_verified_at = datetime.now(UTC)
        db.commit()
    return Message(detail="Email confirmed")


@router.post("/auth/password/forgot", response_model=Message)
def forgot_password(body: EmailIn, background: BackgroundTasks, db: DbSession) -> Message:
    """Emails a reset link. Answers the same whether or not the account exists, so it can't be used to find accounts."""
    done = Message(detail="If there's an account with that email, we've sent it a link to set a new password.")
    email = body.email.lower()
    if email == DEMO_EMAIL or not _may_email(f"email:{email}"):
        return done
    user = db.scalar(select(User).where(User.email == email))
    if user and user.is_active:
        token = create_purpose_token("reset", user.id, RESET_MINUTES, pw=password_fingerprint(user.password_hash))
        link = f"{get_settings().app_url}/reset-password?token={token}"
        text = (
            f"Hi {user.full_name},\n\nTo set a new password for Retail-FY, open this link:\n{link}\n\n"
            "It works for 30 minutes and only once. If you didn't ask for this, ignore this email: "
            "your password stays the same."
        )
        background.add_task(send_mail, user.email, "Set a new Retail-FY password", text)
    return done


@router.post("/auth/password/reset", response_model=Message)
def reset_password(body: ResetIn, db: DbSession) -> Message:
    claims = decode_purpose_token(body.token, "reset")
    user = db.scalar(select(User).where(User.id == uuid.UUID(claims["sub"])).with_for_update()) if claims else None
    # The fingerprint changes with the password, so each link works once.
    if not (user and user.is_active and claims.get("pw") == password_fingerprint(user.password_hash)):
        raise HTTPException(400, "This link has expired or was already used. Ask for a new one.")
    user.password_hash = hash_password(body.password)
    user.token_version += 1  # signs out every device, in case someone else had the old password
    user.email_verified_at = user.email_verified_at or datetime.now(UTC)  # the link came to their inbox
    db.commit()
    login_limiter.reset(user.email)  # wrong tries before the reset no longer count
    return Message(detail="Password changed. Sign in with your new password.")


def _not_demo(ctx: CurrentCtx) -> None:
    if ctx.user.email == DEMO_EMAIL:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "The shared demo account can't use two-step login.")


@router.post("/auth/two-step/setup", response_model=TwoStepSetupOut)
def two_step_setup(ctx: CurrentCtx) -> TwoStepSetupOut:
    """Make a new secret for the authenticator app. Nothing changes at sign-in until /enable gets a right code."""
    _not_demo(ctx)
    if ctx.user.totp_enabled:
        raise HTTPException(status.HTTP_409_CONFLICT, "Two-step login is already on")
    ctx.user.totp_secret = totp.new_secret()
    ctx.db.commit()
    url = totp.otpauth_url(ctx.user.totp_secret, ctx.user.email)
    qr = segno.make(url, error="m").svg_data_uri(scale=5, border=2, light="white")  # white so it scans in dark mode
    return TwoStepSetupOut(secret=ctx.user.totp_secret, otpauth_url=url, qr_svg=qr)


@router.post("/auth/two-step/enable", response_model=BackupCodesOut)
def two_step_enable(body: CodeIn, response: Response, ctx: CurrentCtx) -> BackupCodesOut:
    _not_demo(ctx)
    user = ctx.user
    if user.totp_enabled:
        raise HTTPException(status.HTTP_409_CONFLICT, "Two-step login is already on")
    if not user.totp_secret:
        raise HTTPException(status.HTTP_409_CONFLICT, "Start the setup first")
    step = totp.matching_step(user.totp_secret, body.code, None)
    if step is None:
        raise HTTPException(422, "That code doesn't match. Check that your phone's time is set automatically, then try the new code.")
    codes = totp.new_backup_codes()
    user.totp_enabled, user.totp_last_step = True, step
    user.backup_code_hashes = [totp.hash_backup_code(c) for c in codes]
    user.token_version += 1  # signs out every other device, so a stolen session doesn't outlive turning this on
    ctx.db.commit()
    _sign_in(response, user)  # ...but keeps this one signed in
    return BackupCodesOut(backup_codes=codes)


@router.post("/auth/two-step/disable", response_model=Message)
def two_step_disable(body: CodeIn, ctx: CurrentCtx) -> Message:
    """Turning it off needs a code too, so someone using a signed-in device left open can't do it."""
    user = ctx.user
    if not user.totp_enabled:
        raise HTTPException(status.HTTP_409_CONFLICT, "Two-step login is already off")
    _check_code(user, body.code)
    user.totp_enabled, user.totp_secret, user.totp_last_step, user.backup_code_hashes = False, None, None, []
    ctx.db.commit()
    return Message(detail="Two-step login is off")


@router.post("/auth/logout", response_model=Message)
def logout(request: Request, response: Response, db: DbSession) -> Message:
    try:
        ctx = get_ctx(request, db)
    except HTTPException:
        pass  # already signed out or expired: just clear the cookie
    else:
        # Revokes this sign-in everywhere, so a copied cookie stops working too. Not for the shared demo account,
        # where it would sign out every other visitor.
        if ctx.user.email != DEMO_EMAIL:
            ctx.user.token_version += 1
        db.commit()
    clear_session_cookie(response)
    return Message(detail="Signed out")


@router.get("/auth/me", response_model=MeOut)
def me(ctx: CurrentCtx) -> MeOut:
    return _me(ctx.user, ctx.shop)


@router.patch("/shop", response_model=ShopOut)
def update_shop(body: ShopUpdate, ctx: OwnerCtx) -> ShopOut:
    changes = body.model_dump(exclude_unset=True)
    if "name" in changes and not changes["name"]:
        raise HTTPException(422, "Shop name cannot be empty")
    for field, value in changes.items():
        setattr(ctx.shop, field, value)
    if ctx.shop.gstin and ctx.shop.gstin[:2] != ctx.shop.state_code:
        raise HTTPException(422, "GSTIN state code does not match the shop's state")
    ctx.db.commit()
    return _me(ctx.user, ctx.shop).shop


@router.get("/meta/states", response_model=list[StateOut], tags=["meta"])
def states() -> list[StateOut]:
    return [StateOut(code=c, name=n) for c, n in sorted(STATES.items(), key=lambda kv: kv[1])]
