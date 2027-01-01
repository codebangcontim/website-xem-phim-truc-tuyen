"""
Hàm ghi nhận sự kiện dùng chung cho `POST /events` và `POST /feedback` (Task A2).

Chuẩn bị sẵn cho 16-17/12: API chỉ cần gọi hai hàm dưới đây, toàn bộ quy tắc
lọc nhiễu / trọng số / tín hiệu âm do `ml.signals` đảm nhận.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Iterable, Mapping, Sequence

from sqlalchemy.orm import Session

from backend.db.models import Impression, Interaction, utc_now
from ml.signals import SignalDecision, classify_signal, load_signal_weights

# Nhãn kết quả mặc định suy ra từ loại tín hiệu khi API không gửi `result`
_RESULT_BY_SIGNAL = {
    "strong": "engaged",
    "weak": "explored",
    "neutral": "shown",
    "noise": "ignored_short_watch",
    "negative": "rejected",
}


def _normalize_items(items: Sequence[Mapping[str, Any] | int]) -> list[dict[str, Any]]:
    """
    Chuẩn hoá danh sách phim đã hiển thị, tự đánh số thứ tự `position` từ 1.
    Chấp nhận `[12, 45]` hoặc `[{"movie_id": 12, "score": 0.9}, ...]`.
    """
    normalized: list[dict[str, Any]] = []
    seen: set[int] = set()
    for pos, item in enumerate(items, start=1):
        if isinstance(item, Mapping):
            record = dict(item)
            movie_id = int(record["movie_id"])
        else:
            record = {"movie_id": int(item)}
            movie_id = int(item)
        if movie_id in seen:  # một phim chỉ xuất hiện một lần trong cùng lượt hiển thị
            continue
        seen.add(movie_id)
        record["movie_id"] = movie_id
        # API có thể gửi `position: null` -> coi như chưa đánh số và lấy thứ tự hiện tại
        if record.get("position") is None:
            record["position"] = pos
        normalized.append(record)
    return normalized


def record_impression(
    db: Session,
    *,
    items: Sequence[Mapping[str, Any] | int],
    user_id: int | None = None,
    session_key: str | None = None,
    request_id: str | None = None,
    surface: str = "home",
    context: Mapping[str, Any] | None = None,
    model_version: str | None = None,
    policy: str | None = None,
) -> Impression:
    """
    Lưu một lượt hiển thị. Trả về bản ghi `Impression` đã có `id`
    (dùng `id` này làm `impression_id` cho các tương tác sau đó).
    """
    clean_items = _normalize_items(items)
    impression = Impression(
        user_id=user_id,
        session_key=session_key,
        request_id=request_id,
        surface=surface,
        context=dict(context or {}),
        model_version=model_version,
        policy=policy,
        items=clean_items,
        item_count=len(clean_items),
    )
    db.add(impression)
    db.flush()  # lấy ngay khóa chính để trả về cho API
    return impression


def record_interaction(
    db: Session,
    *,
    movie_id: int,
    action: str,
    user_id: int | None = None,
    impression_id: int | None = None,
    session_key: str | None = None,
    watch_seconds: float | None = None,
    watch_ratio: float | None = None,
    rating: float | None = None,
    position: int | None = None,
    context: Mapping[str, Any] | None = None,
    occurred_at: datetime | None = None,
    result: str | None = None,
    decision: SignalDecision | None = None,
) -> Interaction:
    """
    Lưu một hành vi và trọng số tín hiệu của nó.

    `decision` có thể truyền sẵn nếu nơi gọi đã phân loại; nếu không hàm tự gọi
    `classify_signal(action, watch_seconds, rating)`.
    """
    cfg = load_signal_weights()
    decision = decision or classify_signal(action, watch_seconds=watch_seconds, rating=rating, config=cfg)

    interaction = Interaction(
        impression_id=impression_id,
        user_id=user_id,
        session_key=session_key,
        movie_id=int(movie_id),
        action=decision.action,
        result=result or _RESULT_BY_SIGNAL.get(decision.signal_type, "shown"),
        context=dict(context or {}),
        watch_seconds=watch_seconds,
        watch_ratio=watch_ratio,
        rating=rating,
        position=position,
        signal_type=decision.signal_type,
        signal_weight=decision.weight,
        exclude_from_recommendation=decision.exclude_from_recommendation,
        occurred_at=occurred_at or utc_now(),
    )
    db.add(interaction)
    db.flush()
    return interaction


def load_exclusion_set(
    db: Session,
    user_id: int,
    since: datetime,
) -> set[int]:
    """
    Tập `movie_id` cần loại trừ khi gợi ý (A4-A5 / `POST /recommend`):
    lấy các tương tác âm còn trong hạn loại trừ (`exclusion.hours`, mặc định 168 giờ).
    """
    rows = (
        db.query(Interaction.movie_id)
        .filter(
            Interaction.user_id == user_id,
            Interaction.exclude_from_recommendation.is_(True),
            Interaction.occurred_at >= since,
        )
        .distinct()
        .all()
    )
    return {int(r[0]) for r in rows}


def load_signal_rows(db: Session, user_id: int) -> list[dict[str, Any]]:
    """Đọc tương tác của một người dùng dưới dạng dict để dựng hồ sơ ở A4-A5."""
    rows: Iterable[Interaction] = (
        db.query(Interaction)
        .filter(Interaction.user_id == user_id)
        .order_by(Interaction.occurred_at.asc(), Interaction.id.asc())
        .all()
    )
    return [
        {
            "movie_id": r.movie_id,
            "action": r.action,
            "signal_weight": r.signal_weight,
            "exclude_from_recommendation": bool(r.exclude_from_recommendation),
            "occurred_at": r.occurred_at,
        }
        for r in rows
    ]
