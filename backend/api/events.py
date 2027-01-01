"""
Router API thu thập phản hồi người dùng (Task A2 - Trụ cột 3, nối từ 16-17/12).

- `POST /api/events`   : ghi một lượt hiển thị danh sách phim vào bảng `impressions`.
- `POST /api/feedback` : ghi một hành vi vào bảng `interactions`, kèm `impression_id`
                        khi hành vi phát sinh từ một lượt hiển thị cụ thể.

Toàn bộ quy tắc lọc nhiễu (`watch_seconds < 10`), trọng số tín hiệu và cờ loại trừ
do `backend/db/events.py` + `ml/signals.py` xử lý, router chỉ lo phần HTTP.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.auth.dependencies import get_current_user_optional, resolve_actor
from backend.db.database import get_db
from backend.db.events import record_impression, record_interaction
from backend.db.models import Impression, User
from backend.db.user_settings import history_allowed
from backend.schemas.events import (
    FeedbackCreate,
    FeedbackCreatedResponse,
    ImpressionCreate,
    ImpressionCreatedResponse,
)

router = APIRouter(prefix="/api", tags=["Pillar 3 - Feedback Loop"])
logger = logging.getLogger(__name__)


def _utc(value: datetime) -> datetime:
    """Chuẩn hoá thời gian về UTC: PostgreSQL trả theo múi giờ của phiên (+07) nên cần đổi lại."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _commit_or_503(db: Session, what: str) -> None:
    """Ghi CSDL: lỗi kết nối / ràng buộc thì hoàn tác và trả lỗi 503 dễ đọc."""
    try:
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Không ghi được {what} vào CSDL: {exc.__class__.__name__}",
        ) from exc


def _refresh_profile(user_id: int | None, session_key: str | None) -> None:
    """
    A5: làm mới hồ sơ sở thích ngay sau khi ghi tương tác.

    Chỉ tính lại hồ sơ của đúng người dùng này; không huấn luyện lại mô hình.
    Lỗi ở bước này không được làm hỏng việc ghi sự kiện.
    """
    try:
        from ml.profile import refresh_profile

        if user_id is not None:
            refresh_profile(user_id=user_id, include_base_ratings=False)
        elif session_key:
            refresh_profile(session_key=session_key, include_base_ratings=False)
    except Exception:  # pragma: no cover - hồ sơ là bước phụ
        logger.exception(
            "Không thể làm mới hồ sơ cho user_id=%s session_key=%s",
            user_id,
            session_key,
        )


def _position_in_impression(impression: Impression, movie_id: int) -> int | None:
    """Tìm vị trí của phim trong danh sách đã hiển thị (dùng cho bias vị trí)."""
    for item in impression.items or []:
        if int(item.get("movie_id", -1)) == movie_id:
            return item.get("position")
    return None


def _require_history_consent(db: Session, user_id: int | None) -> None:
    """Chặn ở máy chủ khi tài khoản đã tắt lưu lịch sử (Kế hoạch mục 7.2)."""
    if user_id is not None and not history_allowed(db, user_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Người dùng đã tắt lưu lịch sử nên hành vi không được ghi.",
        )


@router.post("/events", response_model=ImpressionCreatedResponse, status_code=status.HTTP_201_CREATED)
def create_impression(
    payload: ImpressionCreate,
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
) -> ImpressionCreatedResponse:
    """
    Ghi danh sách phim vừa hiển thị cho người dùng.

    Đã đăng nhập: dùng `current_user.user_id` (không cho ghi hộ người khác).
    Khách: chỉ được dùng `session_key`.

    Trả về `impression_id`. Dùng ID này làm `impression_id` khi gửi `POST /api/feedback`,
    nhờ vậy biết được phim nào người dùng thấy nhưng bỏ qua.
    """
    eff_user_id, eff_session_key = resolve_actor(current_user, payload.user_id, payload.session_key)
    if eff_user_id is None and not eff_session_key:
        raise HTTPException(
            status_code=422,
            detail="Cần `user_id` hoặc `session_key` (hoặc gửi token đăng nhập).",
        )
    _require_history_consent(db, eff_user_id)
    impression = record_impression(
        db,
        user_id=eff_user_id,
        session_key=eff_session_key,
        request_id=payload.request_id,
        surface=payload.surface,
        context=payload.context,
        model_version=payload.model_version,
        policy=payload.policy,
        items=[item.model_dump() for item in payload.items],
    )
    _commit_or_503(db, "lượt hiển thị")
    return ImpressionCreatedResponse(
        impression_id=impression.id,
        item_count=impression.item_count,
        items=impression.items,
        model_version=impression.model_version,
        policy=impression.policy,
        created_at=_utc(impression.created_at),
    )


@router.post("/feedback", response_model=FeedbackCreatedResponse, status_code=status.HTTP_201_CREATED)
def create_feedback(
    payload: FeedbackCreate,
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
) -> FeedbackCreatedResponse:
    """
    Ghi một hành vi của người dùng với một phim.

    Đã đăng nhập: dùng `current_user.user_id` (không cho ghi hộ người khác).
    Khách: chỉ được dùng `session_key`.

    Hệ thống tự phân loại tín hiệu và trả về trọng số đã lưu:
    - xem dưới 10 giây -> `watch_short`, trọng số 0.0 (bấm nhầm);
    - `not_interested`, `dislike`, `rating <= 2.5` -> trọng số âm và bật cờ loại trừ.
    """
    eff_user_id, eff_session_key = resolve_actor(current_user, payload.user_id, payload.session_key)
    impression = None
    if payload.impression_id is not None:
        impression = db.get(Impression, payload.impression_id)
        if impression is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Không tìm thấy lượt hiển thị impression_id={payload.impression_id}.",
            )
        if impression.user_id is not None:
            is_admin = current_user is not None and str(current_user.role) == "admin"
            if not is_admin and (eff_user_id is None or int(eff_user_id) != int(impression.user_id)):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Không được thao tác trên lượt hiển thị của người dùng khác.",
                )

    if eff_user_id is None and not eff_session_key and impression is not None:
        if impression.user_id is not None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cần đăng nhập để dùng lượt hiển thị của tài khoản.",
            )
        eff_session_key = impression.session_key
    user_id = eff_user_id
    session_key = eff_session_key
    if user_id is None and not session_key:
        raise HTTPException(
            status_code=422,  # dữ liệu thiếu người dùng -> lỗi kiểm tra dữ liệu vào
            detail="Cần `user_id` hoặc `session_key` (hoặc gửi `impression_id` đã có người dùng).",
        )

    _require_history_consent(db, user_id)
    position = payload.position
    if position is None and impression is not None:
        position = _position_in_impression(impression, payload.movie_id)

    interaction = record_interaction(
        db,
        movie_id=payload.movie_id,
        action=payload.action,
        user_id=user_id,
        session_key=session_key,
        impression_id=payload.impression_id,
        watch_seconds=payload.watch_seconds,
        watch_ratio=payload.watch_ratio,
        rating=payload.rating,
        position=position,
        context=payload.context,
        occurred_at=payload.occurred_at,
        result=payload.result,
    )
    _commit_or_503(db, "tương tác")
    # A5: hồ sơ đổi ngay cho lần tải trang / gọi /recommend kế tiếp
    _refresh_profile(user_id, session_key)

    return FeedbackCreatedResponse(
        interaction_id=interaction.id,
        impression_id=interaction.impression_id,
        movie_id=interaction.movie_id,
        action=interaction.action,
        result=interaction.result,
        signal_type=interaction.signal_type,
        signal_weight=interaction.signal_weight,
        exclude_from_recommendation=bool(interaction.exclude_from_recommendation),
        occurred_at=_utc(interaction.occurred_at),
    )


@router.get("/events/{impression_id}", response_model=ImpressionCreatedResponse)
def get_impression(
    impression_id: int,
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
) -> ImpressionCreatedResponse:
    """Đọc lại một lượt hiển thị (chỉ chủ tài khoản hoặc admin nếu lượt đó gắn user_id)."""
    impression = db.get(Impression, impression_id)
    if impression is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Không tìm thấy lượt hiển thị impression_id={impression_id}.",
        )
    if impression.user_id is not None:
        is_admin = current_user is not None and str(current_user.role) == "admin"
        if not is_admin and (current_user is None or int(current_user.user_id) != int(impression.user_id)):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Không được xem lượt hiển thị của người dùng khác.",
            )
    return ImpressionCreatedResponse(
        impression_id=impression.id,
        item_count=impression.item_count,
        items=impression.items,
        model_version=impression.model_version,
        policy=impression.policy,
        created_at=_utc(impression.created_at),
    )
