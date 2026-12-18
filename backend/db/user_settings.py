"""
Cài đặt và lựa chọn của từng tài khoản web (nối giao diện B với xác thực của A).

Tách khỏi bảng `users` để CSDL đã tạo từ trước không cần migration: `create_all`
chỉ thêm bảng mới này. Nhờ bảng này, đăng nhập lại (kể cả trên máy khác) không phải
chọn phim khởi động nguội lần nữa.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, Integer
from sqlalchemy.orm import Mapped, Session, mapped_column

from backend.db.database import Base
from backend.db.models import JSONType, utc_now

MIN_ADULT_AGE = 18


class UserSettings(Base):
    """Một dòng cho mỗi tài khoản; `user_id` là khoá mềm sang `users.user_id`."""

    __tablename__ = "user_settings"

    user_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    birth_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Kế hoạch mục 7.2: chỉ thu thập hành vi khi người dùng đồng ý
    history_consent: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    onboarding_completed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Lựa chọn chủ động: ratings, implied_rating_ids, favorites, disliked_ids, preferred_genres
    library: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )


def get_settings(db: Session, user_id: int) -> UserSettings | None:
    return db.get(UserSettings, int(user_id))


def adult_allowed(db: Session, user_id: int) -> bool:
    """Luật cứng độ tuổi tính ở máy chủ; chưa khai năm sinh thì coi như chưa đủ tuổi."""
    row = get_settings(db, user_id)
    if row is None or row.birth_year is None:
        return False
    return utc_now().year - int(row.birth_year) >= MIN_ADULT_AGE


def history_allowed(db: Session, user_id: int) -> bool:
    """Chỉ chặn khi người dùng đã từ chối rõ ràng (tài khoản chưa có cài đặt vẫn ghi như cũ)."""
    row = get_settings(db, user_id)
    return True if row is None else bool(row.history_consent)
