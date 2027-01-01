"""
Router API hồ sơ sở thích (Task A4/A5 - Trụ cột 3).

- `GET  /api/profile/{user_id}`              : đọc hồ sơ (dùng cache trong bộ nhớ).
- `POST /api/profile/{user_id}/refresh`      : tính lại hồ sơ ngay.
- `GET  /api/profile/session/{session_key}`  : hồ sơ của khách chưa đăng nhập.

`POST /api/feedback` tự gọi làm mới hồ sơ sau khi ghi tương tác, nên lần gọi
`GET /api/profile/{user_id}` tiếp theo đã thấy thay đổi (A5).
"""

from __future__ import annotations

import logging
from datetime import timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status

from backend.auth.dependencies import (
    enforce_vector_access,
    get_current_user_optional,
    resolve_actor,
)
from backend.db.models import User
from backend.schemas.profile import ProfileResponse
from ml.profile import get_profile, refresh_profile

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/profile", tags=["Pillar 3 - User Profile"])
# Alias A9: đường dẫn gốc `/me/profile` (không nằm dưới `/api/profile/{user_id}`)
me_router = APIRouter(tags=["Pillar 3 - User Profile (A9)"])


def _recent_interactions(user_id: int | None, session_key: str | None, limit: int = 60) -> list[dict[str, Any]]:
    """Đọc các tương tác gần đây của người dùng/phiên; lỗi DB chỉ ghi log."""
    try:
        from backend.db.database import get_session_factory
        from backend.db.models import Interaction

        session = get_session_factory()()
        try:
            query = session.query(Interaction)
            if user_id is not None:
                query = query.filter(Interaction.user_id == int(user_id))
            else:
                query = query.filter(Interaction.session_key == str(session_key))
            rows = query.order_by(Interaction.occurred_at.desc()).limit(limit).all()
        finally:
            session.close()
    except Exception:  # noqa: BLE001
        logger.exception("Không đọc được tương tác gần đây cho user_id=%s session_key=%s", user_id, session_key)
        return []

    from backend.services.catalog_service import get_movies

    titles = {m["movie_id"]: m["title"] for m in get_movies(row.movie_id for row in rows)}
    items: list[dict[str, Any]] = []
    for row in rows:
        context = row.context or {}
        occurred = row.occurred_at
        if occurred is not None:
            if occurred.tzinfo is None:
                occurred = occurred.replace(tzinfo=timezone.utc)
            occurred = occurred.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
        items.append(
            {
                "interaction_id": int(row.id),
                "movie_id": int(row.movie_id),
                "title": titles.get(int(row.movie_id), ""),
                "action": row.action,
                "context": {k: context[k] for k in ("surface", "query", "feedback") if k in context},
                "result": row.result,
                "rating": row.rating,
                "signal_type": row.signal_type,
                "signal_weight": row.signal_weight,
                "exclude_from_recommendation": bool(row.exclude_from_recommendation),
                "occurred_at": occurred,
            }
        )
    return items


@me_router.get("/me/profile", response_model=ProfileResponse)
def get_my_profile(
    user_id: int | None = Query(default=None, ge=1, description="ID người dùng (chỉ admin được xem hộ)."),
    session_key: str | None = Query(default=None, max_length=64, description="Mã phiên khách."),
    top_movies_limit: int = Query(default=5, ge=1, le=50),
    include_vector: bool = Query(default=False, description="Chỉ admin được bật."),
    refresh: bool = Query(default=False, description="Bỏ qua cache, tính lại từ đầu."),
    current_user: User | None = Depends(get_current_user_optional),
) -> ProfileResponse:
    """
    Alias A9 cho UI Hồ sơ sở thích (`/me/profile`).

    - Đã đăng nhập: lấy hồ sơ của chính mình (admin được xem hộ qua `user_id`).
    - Khách: bắt buộc `session_key`; truyền `user_id` bị chặn 403.
    """
    cleaned_session = (session_key or "").strip()
    if current_user is None and user_id is None and not cleaned_session:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cần truyền `user_id` hoặc `session_key` để lấy hồ sơ sở thích.",
        )
    eff_user_id, eff_session_key = resolve_actor(current_user, user_id, cleaned_session)
    enforce_vector_access(current_user, include_vector)
    if current_user is not None:
        eff_session_key = None
    profile = get_profile(
        user_id=eff_user_id,
        session_key=eff_session_key,
        top_movies_limit=top_movies_limit,
        include_base_ratings=False,
        force_refresh=refresh,
    )
    data = profile.to_dict(include_vector=include_vector)
    data["recent_interactions"] = _recent_interactions(eff_user_id, eff_session_key)
    return ProfileResponse(**data)


@router.get("/session/{session_key}", response_model=ProfileResponse)
def get_session_profile(
    session_key: str,
    top_movies_limit: int = Query(default=10, ge=1, le=50),
    include_vector: bool = Query(default=False, description="Chỉ admin được bật."),
    refresh: bool = Query(default=False, description="Bỏ qua cache, tính lại từ đầu."),
    current_user: User | None = Depends(get_current_user_optional),
) -> ProfileResponse:
    """Hồ sơ sở thích của một phiên khách (đã đăng nhập thì dùng hồ sơ tài khoản)."""
    enforce_vector_access(current_user, include_vector)
    cleaned_session = (session_key or "").strip()
    profile = get_profile(
        user_id=int(current_user.user_id) if current_user is not None else None,
        session_key=None if current_user is not None else cleaned_session,
        top_movies_limit=top_movies_limit,
        force_refresh=refresh,
    )
    return ProfileResponse(**profile.to_dict(include_vector=include_vector))


@router.get("/{user_id}", response_model=ProfileResponse)
def get_user_profile(
    user_id: int,
    top_movies_limit: int = Query(default=10, ge=1, le=50),
    include_vector: bool = Query(default=False, description="Chỉ admin được bật."),
    refresh: bool = Query(default=False, description="Bỏ qua cache, tính lại từ đầu."),
    current_user: User | None = Depends(get_current_user_optional),
) -> ProfileResponse:
    """
    Hồ sơ sở thích hiện tại của người dùng: thể loại ưa thích, phim ảnh hưởng
    mạnh nhất, tập phim cần loại trừ, vector nội dung.

    Khách không được đọc `user_id` tuỳ ý; đã đăng nhập chỉ đọc được của mình
    (admin được đọc hộ). Người dùng mới: `has_profile=false`, danh sách rỗng.
    """
    eff_user_id, _ = resolve_actor(current_user, user_id, None)
    enforce_vector_access(current_user, include_vector)
    profile = get_profile(
        user_id=eff_user_id,
        top_movies_limit=top_movies_limit,
        include_base_ratings=False,
        force_refresh=refresh,
    )
    return ProfileResponse(**profile.to_dict(include_vector=include_vector))


@router.post("/{user_id}/refresh", response_model=ProfileResponse)
def refresh_user_profile(
    user_id: int,
    top_movies_limit: int = Query(default=10, ge=1, le=50),
    current_user: User | None = Depends(get_current_user_optional),
) -> ProfileResponse:
    """Tính lại hồ sơ ngay lập tức (chỉ của chính mình; admin được làm hộ)."""
    if user_id <= 0:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="user_id phải > 0.")
    eff_user_id, _ = resolve_actor(current_user, user_id, None)
    if eff_user_id is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cần đăng nhập.")
    profile = refresh_profile(user_id=eff_user_id, top_movies_limit=top_movies_limit)
    return ProfileResponse(**profile.to_dict())
