"""
Router API hồ sơ sở thích (Task A4/A5 - Trụ cột 3).

- `GET  /api/profile/{user_id}`              : đọc hồ sơ (dùng cache trong bộ nhớ).
- `POST /api/profile/{user_id}/refresh`      : tính lại hồ sơ ngay.
- `GET  /api/profile/session/{session_key}`  : hồ sơ của khách chưa đăng nhập.

`POST /api/feedback` tự gọi làm mới hồ sơ sau khi ghi tương tác, nên lần gọi
`GET /api/profile/{user_id}` tiếp theo đã thấy thay đổi (A5).
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, status

from backend.schemas.profile import ProfileResponse
from ml.profile import get_profile, refresh_profile

router = APIRouter(prefix="/api/profile", tags=["Pillar 3 - User Profile"])


@router.get("/session/{session_key}", response_model=ProfileResponse)
def get_session_profile(
    session_key: str,
    top_movies_limit: int = Query(default=10, ge=1, le=50),
    include_vector: bool = Query(default=False, description="Trả kèm vector TF-IDF đầy đủ."),
    refresh: bool = Query(default=False, description="Bỏ qua cache, tính lại từ đầu."),
) -> ProfileResponse:
    """Hồ sơ sở thích của một phiên khách (gom tương tác theo `session_key`)."""
    profile = get_profile(
        session_key=session_key,
        top_movies_limit=top_movies_limit,
        force_refresh=refresh,
    )
    return ProfileResponse(**profile.to_dict(include_vector=include_vector))


@router.get("/{user_id}", response_model=ProfileResponse)
def get_user_profile(
    user_id: int,
    top_movies_limit: int = Query(default=10, ge=1, le=50),
    include_vector: bool = Query(default=False, description="Trả kèm vector TF-IDF đầy đủ (20.000 số)."),
    refresh: bool = Query(default=False, description="Bỏ qua cache, tính lại từ đầu."),
) -> ProfileResponse:
    """
    Hồ sơ sở thích hiện tại của người dùng: thể loại ưa thích, phim ảnh hưởng
    mạnh nhất, tập phim cần loại trừ, vector nội dung.

    Người dùng mới chưa có tương tác: `has_profile=false`, các danh sách rỗng.
    """
    profile = get_profile(
        user_id=user_id,
        top_movies_limit=top_movies_limit,
        force_refresh=refresh,
    )
    return ProfileResponse(**profile.to_dict(include_vector=include_vector))


@router.post("/{user_id}/refresh", response_model=ProfileResponse)
def refresh_user_profile(
    user_id: int,
    top_movies_limit: int = Query(default=10, ge=1, le=50),
) -> ProfileResponse:
    """Tính lại hồ sơ ngay lập tức (dùng khi cần đồng bộ thủ công hoặc sau sự kiện lớn)."""
    if user_id <= 0:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="user_id phải > 0.")
    profile = refresh_profile(user_id=user_id, top_movies_limit=top_movies_limit)
    return ProfileResponse(**profile.to_dict())
