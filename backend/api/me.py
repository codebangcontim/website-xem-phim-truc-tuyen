"""
API tài khoản của chính người đang đăng nhập (bắt buộc JWT).

- `GET    /api/me/settings` : năm sinh, đồng ý lưu lịch sử, đã chọn phim ban đầu chưa, lựa chọn phim.
- `PUT    /api/me/settings` : cập nhật một phần (trường không gửi thì giữ nguyên).
- `DELETE /api/me/history`  : xoá toàn bộ lịch sử và lựa chọn phim (quyền riêng tư, mục 7.2).
"""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator
from fastapi import APIRouter, Depends
from sqlalchemy import delete
from sqlalchemy.orm import Session

from backend.auth.dependencies import get_current_user
from backend.db.database import get_db
from backend.db.models import Impression, Interaction, User, utc_now
from backend.db.user_settings import UserSettings, get_settings

router = APIRouter(prefix="/api/me", tags=["Tài khoản của tôi"])

MAX_ITEMS = 5000


class Library(BaseModel):
    """Những gì người dùng chủ động chọn; vẫn lưu kể cả khi không đồng ý lưu lịch sử."""

    ratings: dict[int, float] = Field(default_factory=dict, max_length=MAX_ITEMS)
    implied_rating_ids: list[int] = Field(default_factory=list, max_length=MAX_ITEMS)
    favorites: list[int] = Field(default_factory=list, max_length=MAX_ITEMS)
    disliked_ids: list[int] = Field(default_factory=list, max_length=MAX_ITEMS)
    preferred_genres: list[str] = Field(default_factory=list, max_length=30)

    @field_validator("ratings")
    @classmethod
    def _check_stars(cls, value: dict[int, float]) -> dict[int, float]:
        if any(not 0.5 <= r <= 5 for r in value.values()):
            raise ValueError("Điểm sao phải từ 0.5 đến 5.")
        return value


class SettingsUpdate(BaseModel):
    birth_year: int | None = Field(default=None, ge=1900, le=2100)
    history_consent: bool | None = None
    onboarding_completed: bool | None = None
    library: Library | None = None


class SettingsResponse(BaseModel):
    birth_year: int | None = None
    history_consent: bool = False
    onboarding_completed: bool = False
    library: Library = Field(default_factory=Library)


def _to_response(row: UserSettings | None) -> SettingsResponse:
    if row is None:
        return SettingsResponse()
    return SettingsResponse(
        birth_year=row.birth_year,
        history_consent=bool(row.history_consent),
        onboarding_completed=bool(row.onboarding_completed),
        library=Library(**(row.library or {})),
    )


@router.get("/settings", response_model=SettingsResponse)
def read_settings(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> SettingsResponse:
    return _to_response(get_settings(db, user.user_id))


@router.put("/settings", response_model=SettingsResponse)
def update_settings(
    payload: SettingsUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> SettingsResponse:
    row = get_settings(db, user.user_id)
    if row is None:
        row = UserSettings(user_id=int(user.user_id), library={})
        db.add(row)
    if payload.birth_year is not None:
        row.birth_year = payload.birth_year
    if payload.history_consent is not None:
        row.history_consent = payload.history_consent
    if payload.onboarding_completed is not None:
        row.onboarding_completed = payload.onboarding_completed
    if payload.library is not None:
        row.library = payload.library.model_dump(mode="json")
    row.updated_at = utc_now()
    db.commit()
    return _to_response(row)


@router.delete("/history", response_model=SettingsResponse)
def delete_history(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> SettingsResponse:
    uid = int(user.user_id)
    db.execute(delete(Interaction).where(Interaction.user_id == uid))
    db.execute(delete(Impression).where(Impression.user_id == uid))
    row = get_settings(db, uid)
    if row is not None:
        row.library = {}
    db.commit()

    from ml.profile import invalidate_profile

    invalidate_profile(user_id=uid)
    return _to_response(row)
