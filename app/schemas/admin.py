import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.models.enums import UserRole


class AdminUserOut(BaseModel):
    id: uuid.UUID
    email: EmailStr
    full_name: str
    country_code: str | None
    locale: str
    role: UserRole
    is_active: bool
    created_at: datetime
    daily_quiz_limit: int | None

    model_config = ConfigDict(from_attributes=True)


class UpdateUserQuizLimitsIn(BaseModel):
    """The field is optional: omit it entirely to leave the limit untouched,
    or send it explicitly as `null` to clear a per-user override back to the
    global default (settings.default_daily_quiz_limit). Whether it was
    actually sent is read via `model_fields_set` in the service, not by
    checking for None, since None is itself a meaningful value here
    (explicit-clear)."""

    daily_quiz_limit: int | None = Field(default=None, ge=0)


class AdminUserListOut(BaseModel):
    items: list[AdminUserOut]
    total: int
    limit: int
    offset: int


class UpdateUserRoleRequest(BaseModel):
    role: UserRole


class UpdateUserStatusRequest(BaseModel):
    is_active: bool


class SystemHealthOut(BaseModel):
    database: bool
    redis: bool
    ai_provider: str
    quiz_generation_provider: str
