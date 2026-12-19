import uuid
from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, EmailStr, Field, StringConstraints

from app.core.india import STATES, gstin_problem, normalise_gstin

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Password = Annotated[str, StringConstraints(min_length=8, max_length=128)]


def _state(code: str) -> str:
    if code not in STATES:
        raise ValueError("Unknown state code")
    return code


StateCode = Annotated[str, AfterValidator(_state)]


def _gstin(value: str | None) -> str | None:
    value = normalise_gstin(value)
    if value is not None and (problem := gstin_problem(value)):
        raise ValueError(problem)
    return value


Gstin = Annotated[str | None, BeforeValidator(_gstin)]


class SignupIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    shop_name: Name
    state_code: StateCode
    gstin: Gstin = None
    full_name: Name
    email: EmailStr
    password: Password


class LoginIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Plain string: login only looks the address up, so don't reject e.g. reserved test domains.
    email: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=254)]
    password: Annotated[str, StringConstraints(min_length=1, max_length=128)]


class ShopUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name | None = None
    legal_name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = None
    gstin: Gstin = None
    state_code: StateCode | None = None
    address: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None
    phone: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[0-9+\- ]{6,20}$")] | None = None


class ShopOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    legal_name: str | None
    gstin: str | None
    state_code: str
    state_name: str = ""
    address: str | None
    phone: str | None


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    full_name: str
    role: str
    totp_enabled: bool = False
    email_verified_at: datetime | None = None


class MeOut(BaseModel):
    user: UserOut
    shop: ShopOut


class TwoStepOut(BaseModel):
    """Login answer when the password was right and the authenticator code is still needed."""

    two_step_required: bool = True


class CodeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # A 6-digit authenticator code or a backup code like "k7mq-2xpa".
    code: Annotated[str, StringConstraints(strip_whitespace=True, min_length=6, max_length=20)]


class EmailIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=254)]


class TokenIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: Annotated[str, StringConstraints(min_length=10, max_length=2000)]


class ResetIn(TokenIn):
    password: Password


class TwoStepSetupOut(BaseModel):
    secret: str  # for typing into the app by hand when the QR code can't be scanned
    otpauth_url: str
    qr_svg: str  # data: URI of the QR code


class BackupCodesOut(BaseModel):
    backup_codes: list[str]


class StateOut(BaseModel):
    code: str
    name: str


class Message(BaseModel):
    detail: str = Field(examples=["ok"])
