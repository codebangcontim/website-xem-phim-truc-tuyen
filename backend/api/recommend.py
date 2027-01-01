"""
Router API Khuyến nghị phim cá nhân hoá `/api/recommend`.
Kết nối mô hình 2 tầng (SVD + LightGBM Ranker + SHAP) vào FastAPI.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.auth.dependencies import get_current_user_optional
from backend.db.database import get_db
from backend.db.models import User
from backend.db.user_settings import adult_allowed
from backend.schemas.recommendation import RecommendRequest, RecommendResponse
from backend.services.inference_service import inference_service
from backend.services.poster_service import resolve_posters_batch
from ml.profile import get_profile
from ml.signals import drop_superseded

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/recommend", tags=["Recommendation (AI Core)"])


def _db_rating_map(user_id: int | None, session_key: str | None) -> dict[int, float]:
    """Lấy điểm hiện tại của từng phim từ bảng `interactions` (A2).

    - Có `rating` thì dùng thẳng điểm sao mới nhất, hành vi khác không ghi đè.
    - Không có `rating`: tín hiệu mạnh -> 4.5, yếu -> 4.0, còn lại bỏ qua.
    - Ẩn phim / không thích: bỏ điểm đã suy ra từ các hành vi trước đó.
    """
    from backend.db.database import get_session_factory
    from backend.db.models import Interaction

    session = get_session_factory()()
    try:
        query = session.query(Interaction).order_by(Interaction.occurred_at.desc(), Interaction.id.desc())
        if user_id is not None:
            query = query.filter(Interaction.user_id == int(user_id))
        else:
            query = query.filter(Interaction.session_key == str(session_key))
        rows = query.limit(1000).all()[::-1]  # 1000 hành vi mới nhất, xếp cũ -> mới
    finally:
        session.close()

    ratings: dict[int, float] = {}
    starred: set[int] = set()
    for row in drop_superseded(rows):
        mid = int(row.movie_id)
        rating = getattr(row, "rating", None)
        if rating is not None:
            ratings[mid] = float(rating)
            starred.add(mid)
            continue
        if mid in starred:
            continue
        if row.exclude_from_recommendation:
            ratings.pop(mid, None)
            continue
        weight = float(getattr(row, "signal_weight", 0.0) or 0.0)
        if weight >= 1.0:
            ratings[mid] = 4.5
        elif weight >= 0.5:
            ratings[mid] = 4.0
    return ratings


def _enrich_with_profile(payload: RecommendRequest) -> None:
    """Gộp hồ sơ A4/A5 (loại trừ + điểm tương tác DB) vào payload trước khi suy luận.

    Mọi lỗi ở bước này chỉ ghi log, không làm hỏng `/api/recommend`.
    """
    if payload.user_id is None and not (payload.session_key or "").strip():
        return
    try:
        profile = get_profile(
            user_id=payload.user_id,
            session_key=payload.session_key if payload.user_id is None else None,
            top_movies_limit=10,
            include_base_ratings=False,
        )
        excluded = set(int(m) for m in payload.disliked_movie_ids)
        excluded.update(int(m) for m in profile.excluded_movie_ids)

        merged_ratings: dict[int, float] = dict(_db_rating_map(payload.user_id, payload.session_key))
        # Điểm do client gửi lên được ưu tiên hơn dữ liệu cũ trong DB.
        merged_ratings.update({int(k): float(v) for k, v in payload.user_ratings.items()})

        payload.disliked_movie_ids = sorted(excluded)
        payload.user_ratings = merged_ratings
    except Exception:  # noqa: BLE001 - hồ sơ là bước phụ
        logger.exception(
            "Không gộp được hồ sơ vào /api/recommend cho user_id=%s session_key=%s",
            payload.user_id,
            payload.session_key,
        )


@router.post("", response_model=RecommendResponse)
def get_personalized_recommendations(
    payload: RecommendRequest,
    current_user: User | None = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
) -> RecommendResponse:
    """
    Trả về Top-K phim cá nhân hoá kèm lý do giải thích từ LightGBM SHAP,
    nhãn khám phá (8+2), phiên bản mô hình đang chạy và thời gian suy luận (ms).
    """
    if current_user is not None:
        # Tài khoản web: danh tính và tuổi lấy từ token, không tin số client gửi lên.
        payload.user_id = int(current_user.user_id)
        payload.allow_adult = adult_allowed(db, payload.user_id)
        _enrich_with_profile(payload)
        # `user_id` của web và của MovieLens (1-610) là hai dãy số khác nhau. Bỏ đi trước khi
        # suy luận để tài khoản web số 5 không nhận đề xuất của người dùng MovieLens số 5.
        payload.user_id = None
    elif payload.user_id is None:
        _enrich_with_profile(payload)
    # Còn lại: có `user_id` nhưng không có token -> chỉ là người dùng MovieLens để thử mô hình,
    # không đọc dữ liệu tài khoản web nào.
    res = inference_service.recommend(payload)
    posters = resolve_posters_batch(
        [(item.movie_id, item.title) for item in res.items if not item.poster_url]
    )
    for item in res.items:
        url = posters.get(str(item.movie_id))
        if url:
            item.poster_url = url
    return res
