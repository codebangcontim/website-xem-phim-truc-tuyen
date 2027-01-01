"""
Helper đọc cấu hình và tính trọng số tín hiệu ngầm (Task A2 - Trụ cột 3).

Nhiệm vụ:
1. Đọc `ml/config/signal_weights.json` (có cache, có hàm nạp lại khi cần).
2. Phân loại một hành vi thành tín hiệu mạnh / yếu-nhiễu / âm và trả về trọng số.
3. Áp quy tắc lọc nhiễu bấm nhầm: `watch_seconds < short_watch_seconds` (10 giây)
   -> hành vi quy về `watch_short` với trọng số 0.0.
4. Áp quy tắc tín hiệu âm: `not_interested`, `dislike`, `rating <= 2.5`
   -> trọng số âm và đánh dấu `exclude_from_recommendation=True`.
5. Tính hệ số suy giảm theo thời gian với `half_life_days = 30`
   (dùng cho `ml/profile.py` ở A4-A5 khi dựng hồ sơ sở thích tức thời).

Ví dụ:
    from ml.signals import classify_signal, time_decay_factor, effective_weight
    quyet_dinh = classify_signal("watch", watch_seconds=5)      # -> weight 0.0, type "noise"
    quyet_dinh = classify_signal("not_interested")              # -> weight -1.5, exclude True
    quyet_dinh = classify_signal("rating", rating=2.0)          # -> weight -0.5, exclude True
    he_so = time_decay_factor(occurred_at)                      # 30 ngày trước -> 0.5
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

SIGNAL_WEIGHTS_PATH = Path(__file__).resolve().parent / "config" / "signal_weights.json"

# Hành vi mở xem: chịu quy tắc lọc nhiễu bấm nhầm nếu cấu hình `watch_like = true`
_CACHE: dict[str, Any] | None = None


@dataclass(frozen=True)
class SignalDecision:
    """Kết quả phân loại một hành vi."""

    action: str                          # Hành vi sau khi chuẩn hoá (có thể bị đổi thành watch_short)
    signal_type: str                     # strong | weak | noise | negative | neutral
    weight: float                        # Trọng số tín hiệu (chưa nhân suy giảm thời gian)
    exclude_from_recommendation: bool    # True -> đưa movie_id vào tập loại trừ
    reason: str                          # Giải thích ngắn để ghi log / kiểm tra

    @property
    def is_negative(self) -> bool:
        return self.signal_type == "negative" or self.weight < 0.0


def load_signal_weights(path: str | Path | None = None, reload: bool = False) -> dict[str, Any]:
    """Đọc cấu hình trọng số (cache trong bộ nhớ; `reload=True` để nạp lại file)."""
    global _CACHE
    if _CACHE is not None and not reload and path is None:
        return _CACHE

    config_path = Path(path) if path is not None else SIGNAL_WEIGHTS_PATH
    with config_path.open("r", encoding="utf-8") as f:
        config = json.load(f)

    if path is None:
        _CACHE = config
    return config


# ---------------------------------------------------------------------------
# Quy tắc 1: lọc nhiễu bấm nhầm
# ---------------------------------------------------------------------------
def is_short_watch(watch_seconds: float | None, config: Mapping[str, Any] | None = None) -> bool:
    """True nếu lượt xem ngắn hơn ngưỡng `short_watch_seconds` (mặc định 10 giây)."""
    cfg = config or load_signal_weights()
    threshold = float(cfg.get("short_watch_seconds", 10))
    return watch_seconds is not None and float(watch_seconds) < threshold


# ---------------------------------------------------------------------------
# Quy tắc 2: tín hiệu âm và loại trừ
# ---------------------------------------------------------------------------
def rating_to_weight(rating: float, config: Mapping[str, Any] | None = None) -> float:
    """
    Quy đổi điểm sao sang trọng số có dấu quanh mốc trung tính:
        weight = (rating - neutral_rating) / range      (mặc định 3.0 và 2.0)
    Ví dụ: 5.0 -> +1.0 | 3.0 -> 0.0 | 2.0 -> -0.5 | 0.5 -> -1.25
    """
    cfg = config or load_signal_weights()
    rating_cfg = cfg.get("rating", {})
    neutral = float(rating_cfg.get("neutral_rating", 3.0))
    span = float(rating_cfg.get("range", 2.0)) or 1.0
    return round((float(rating) - neutral) / span, 4)


def _classify_rating(rating: float, cfg: Mapping[str, Any]) -> SignalDecision:
    """Phân loại hành vi chấm điểm: <= 2.5 là âm + loại trừ, >= 4.0 là mạnh."""
    rating_cfg = cfg.get("rating", {})
    negative_threshold = float(rating_cfg.get("negative_threshold", 2.5))
    positive_threshold = float(rating_cfg.get("positive_threshold", 4.0))
    exclude_hours = int(cfg.get("exclusion", {}).get("hours", 168))
    weight = rating_to_weight(rating, cfg)

    if float(rating) <= negative_threshold:
        return SignalDecision(
            action="rating",
            signal_type="negative",
            weight=weight,
            exclude_from_recommendation=True,
            reason=f"rating {rating} <= {negative_threshold}: tín hiệu âm, loại trừ {exclude_hours} giờ",
        )
    if float(rating) >= positive_threshold:
        return SignalDecision(
            action="rating",
            signal_type="strong",
            weight=weight,
            exclude_from_recommendation=False,
            reason=f"rating {rating} >= {positive_threshold}: tín hiệu mạnh",
        )
    return SignalDecision(
        action="rating",
        signal_type="weak",
        weight=weight,
        exclude_from_recommendation=False,
        reason=f"rating {rating}: tín hiệu trung tính/yếu",
    )


# ---------------------------------------------------------------------------
# Hành vi bị thay thế bởi hành vi sau đó
# ---------------------------------------------------------------------------
def drop_superseded(rows: Sequence[Any]) -> list[Any]:
    """
    Bỏ những hành vi không còn đúng với lựa chọn hiện tại của người dùng. `rows` xếp cũ -> mới.

    - Chấm sao lại: chỉ giữ lần chấm mới nhất của mỗi phim.
    - Bỏ khỏi danh sách hoặc ẩn phim: lần "thêm vào danh sách" trước đó hết hiệu lực.
    - `remove_from_list` chỉ để huỷ lần thêm, không phải tín hiệu chê phim.
    """
    rated: set[int] = set()
    unlisted: set[int] = set()
    kept: list[Any] = []
    for row in reversed(rows):
        is_dict = isinstance(row, Mapping)
        movie_id = int(row["movie_id"] if is_dict else row.movie_id)
        action = row["action"] if is_dict else row.action
        if action == "rating":
            if movie_id in rated:
                continue
            rated.add(movie_id)
        elif action == "add_to_list" and movie_id in unlisted:
            continue
        elif action in ("remove_from_list", "not_interested"):
            unlisted.add(movie_id)
            if action == "remove_from_list":
                continue
        kept.append(row)
    kept.reverse()
    return kept


# ---------------------------------------------------------------------------
# Hàm phân loại trung tâm
# ---------------------------------------------------------------------------
def classify_signal(
    action: str,
    watch_seconds: float | None = None,
    rating: float | None = None,
    config: Mapping[str, Any] | None = None,
) -> SignalDecision:
    """
    Phân loại một hành vi và trả về trọng số tín hiệu.

    Thứ tự ưu tiên:
    1. Hành vi chấm điểm (`rating`) -> dùng ngưỡng 2.5 / 4.0.
    2. Hành vi mở xem có `watch_seconds < 10` -> `watch_short`, trọng số 0.0 (bấm nhầm).
    3. Hành vi khác -> lấy trọng số trong bảng `signals`.

    Tham số:
        action        : tên hành vi, ví dụ "click", "watch", "not_interested", "rating".
        watch_seconds : số giây đã xem (nếu có).
        rating        : điểm sao 0.5 - 5.0 (bắt buộc khi action = "rating").
        config        : cấu hình đã nạp sẵn (truyền vào để tránh đọc file lặp lại).
    """
    cfg = config or load_signal_weights()
    action_name = (action or "").strip().lower()

    # (1) Chấm điểm sao
    if action_name == "rating":
        if rating is None:
            raise ValueError("Hành vi 'rating' cần tham số rating (0.5 - 5.0).")
        return _classify_rating(float(rating), cfg)

    signals: Mapping[str, Mapping[str, Any]] = cfg.get("signals", {})
    rule = signals.get(action_name)

    if rule is None:
        default = cfg.get("default_signal", {"weight": 0.0, "type": "neutral", "exclude": False})
        return SignalDecision(
            action=action_name,
            signal_type=str(default.get("type", "neutral")),
            weight=float(default.get("weight", 0.0)),
            exclude_from_recommendation=bool(default.get("exclude", False)),
            reason=f"Hành vi '{action_name}' chưa khai báo -> dùng mặc định trung tính",
        )

    # (2) Lọc nhiễu bấm nhầm cho mọi hành vi mở xem
    if bool(rule.get("watch_like", False)) and is_short_watch(watch_seconds, cfg):
        noise_rule = signals.get("watch_short", {"weight": 0.0})
        threshold = float(cfg.get("short_watch_seconds", 10))
        return SignalDecision(
            action="watch_short",
            signal_type="noise",
            weight=float(noise_rule.get("weight", 0.0)),
            exclude_from_recommendation=False,
            reason=f"watch_seconds={watch_seconds} < {threshold}: bấm nhầm, trọng số 0.0",
        )

    # (3) Bảng trọng số thông thường
    return SignalDecision(
        action=action_name,
        signal_type=str(rule.get("type", "neutral")),
        weight=float(rule.get("weight", 0.0)),
        exclude_from_recommendation=bool(rule.get("exclude", False)),
        reason=str(rule.get("_doc", f"Tín hiệu '{action_name}'")),
    )


# ---------------------------------------------------------------------------
# Quy tắc 3: suy giảm theo thời gian (Time Decay)
# ---------------------------------------------------------------------------
def _as_utc(value: datetime) -> datetime:
    """Chuẩn hoá datetime về UTC (SQLite trả về datetime không có timezone)."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def time_decay_factor(
    occurred_at: datetime,
    now: datetime | None = None,
    config: Mapping[str, Any] | None = None,
) -> float:
    """
    Hệ số suy giảm = 0.5 ** (số_ngày / half_life_days).

    Ví dụ với half_life_days = 30: 0 ngày -> 1.0, 30 ngày -> 0.5, 60 ngày -> 0.25.
    Tương tác ở tương lai (lệch giờ máy chủ) được coi như 0 ngày.
    """
    cfg = config or load_signal_weights()
    half_life = float(cfg.get("half_life_days", 30)) or 30.0
    now_dt = _as_utc(now) if now is not None else datetime.now(timezone.utc)
    age_days = max(0.0, (now_dt - _as_utc(occurred_at)).total_seconds() / 86400.0)
    return float(0.5 ** (age_days / half_life))


def effective_weight(
    weight: float,
    occurred_at: datetime,
    now: datetime | None = None,
    config: Mapping[str, Any] | None = None,
) -> float:
    """Trọng số hiệu dụng = trọng số gốc x hệ số suy giảm theo thời gian."""
    return float(weight) * time_decay_factor(occurred_at, now=now, config=config)


def aggregate_movie_weights(
    interactions: Iterable[Mapping[str, Any]],
    now: datetime | None = None,
    config: Mapping[str, Any] | None = None,
) -> tuple[dict[int, float], set[int]]:
    """
    Tổng hợp tín hiệu theo phim để dựng hồ sơ sở thích (dùng ở A4-A5).

    Đầu vào: các bản ghi tương tác có khóa `movie_id`, `signal_weight`, `occurred_at`
             (và tùy chọn `exclude_from_recommendation`).
    Đầu ra : (bản đồ {movie_id: tổng trọng số đã suy giảm}, tập movie_id cần loại trừ).
    """
    cfg = config or load_signal_weights()
    weights: dict[int, float] = {}
    excluded: set[int] = set()

    for row in interactions:
        mid = int(row["movie_id"])
        occurred_at = row["occurred_at"]
        decayed = effective_weight(float(row.get("signal_weight", 0.0)), occurred_at, now=now, config=cfg)
        weights[mid] = weights.get(mid, 0.0) + decayed
        if bool(row.get("exclude_from_recommendation", False)):
            excluded.add(mid)

    return weights, excluded
