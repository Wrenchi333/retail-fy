from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Request, Response, status
from sqlalchemy import select

from app.api.deps import CurrentCtx, DbSession, OwnerCtx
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

router = APIRouter(prefix="/api", tags=["auth"])

# Lockout is per email: 10 failed logins per 15 minutes. The per-IP counter is only a loose flood guard,
# because many users can share one IP (a shop's Wi-Fi, or every request arriving via the web proxy).
login_limiter = RateLimiter(limit=10, window_seconds=15 * 60)
login_ip_limiter = RateLimiter(limit=200, window_seconds=15 * 60)
# New accounts per IP per hour.
signup_limiter = RateLimiter(limit=10, window_seconds=60 * 60)


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "-"


def _me(user: User, shop: Shop) -> MeOut:
    shop_out = ShopOut.model_validate(shop)
    shop_out.state_name = STATES.get(shop.state_code, "")
    return MeOut(user=UserOut.model_validate(user), shop=shop_out)


def _sign_in(response: Response, user: User) -> None:
    set_session_cookie(response, create_token(user.id, user.shop_id, user.token_version))


@router.post("/auth/signup", response_model=MeOut, status_code=status.HTTP_201_CREATED)
def signup(body: SignupIn, request: Request, response: Response, db: DbSession) -> MeOut:
    ip = client_ip(request)
    if signup_limiter.is_limited(ip):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many new accounts from this network. Try again later.")
    signup_limiter.hit(ip)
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
def login(body: LoginIn, request: Request, response: Response, db: DbSession) -> MeOut:
    email = body.email.lower()
    ip = client_ip(request)
    if login_limiter.is_limited(email) or login_ip_limiter.is_limited(ip):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts. Try again in 15 minutes.")

    user = db.scalar(select(User).where(User.email == email))
    ok = verify_password(user.password_hash if user else DUMMY_HASH, body.password)
    if not (user and ok and user.is_active):
        login_limiter.hit(email)
        login_ip_limiter.hit(ip)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong email or password")

    user.last_login_at = datetime.now(UTC)
    db.commit()
    _sign_in(response, user)
    return _me(user, user.shop)


@router.post("/auth/logout", response_model=Message)
def logout(response: Response) -> Message:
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
