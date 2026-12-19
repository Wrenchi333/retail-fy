from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Request, Response, status
from sqlalchemy import select

from app.api.deps import CurrentCtx, DbSession, OwnerCtx, get_ctx
from app.config import get_settings
from app.core.dates import today_ist
from app.core.india import STATES
from app.core.rate_limit import RateLimiter
from app.core.security import (
    DUMMY_HASH,
    clear_session_cookie,
    create_token,
    hash_password,
    set_session_cookie,
    verify_password,
)
from app.models import Shop, User
from app.schemas.auth import LoginIn, MeOut, Message, ShopOut, ShopUpdate, SignupIn, StateOut, UserOut
from app.seed.demo import DEMO_EMAIL, refresh_demo

router = APIRouter(prefix="/api", tags=["auth"])

# No limits are keyed on the caller's IP: every request reaches the API through the web proxy (one shared IP),
# and X-Forwarded-For can be faked by anyone calling the API directly. So:
# - login lockout is per email: 10 failed attempts per 15 minutes (slow argon2 hashing throttles the rest);
login_limiter = RateLimiter(limit=10, window_seconds=15 * 60)
# - sign-ups have one overall cap for the whole server, which no header can get around.
SIGNUP_KEY = "all"
signup_limiter = RateLimiter(limit=100, window_seconds=60 * 60)


def _me(user: User, shop: Shop) -> MeOut:
    shop_out = ShopOut.model_validate(shop)
    shop_out.state_name = STATES.get(shop.state_code, "")
    return MeOut(user=UserOut.model_validate(user), shop=shop_out)


def _sign_in(response: Response, user: User) -> None:
    set_session_cookie(response, create_token(user.id, user.shop_id, user.token_version))


@router.post("/auth/signup", response_model=MeOut, status_code=status.HTTP_201_CREATED)
def signup(body: SignupIn, response: Response, db: DbSession) -> MeOut:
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
    _sign_in(response, user)
    return _me(user, shop)


@router.post("/auth/login", response_model=MeOut)
def login(body: LoginIn, response: Response, db: DbSession) -> MeOut:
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

    user.last_login_at = datetime.now(UTC)
    db.commit()
    _sign_in(response, user)
    return _me(user, user.shop)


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
