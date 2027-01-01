"""
Hồ sơ sở thích tức thời của người dùng (Task A4 + A5 - Trụ cột 3).

Phụ trách: Thành viên A.

A4 - `build_profile(user_id)`:
    Gom lịch sử tương tác (bảng `interactions` của A2 + điểm sao nền T1/T2 khi
    bật cho đánh giá offline), lọc nhiễu, nhân suy giảm theo thời gian
    (`half_life_days = 30`), rồi dựng:
    - `preference_vector`: vector TF-IDF sở thích (dùng thẳng với `content_score`)
    - `genre_affinities` : điểm ưa thích từng thể loại
    - `top_influential_movies`: phim ảnh hưởng mạnh nhất (dùng cho trang Hồ sơ B9/A9)
    - `excluded_movie_ids`: phim cần loại trừ khỏi gợi ý

A5 - cập nhật tức thời:
    Sau mỗi tương tác mới, chỉ cần gọi `refresh_profile(user_id)`.
    Không huấn luyện lại SVD / LightGBM; chỉ tính lại hồ sơ của đúng người đó.

Ví dụ:
    from ml.profile import build_profile, get_profile, refresh_profile

    profile = build_profile(1)
    profile.has_profile, profile.genre_affinities[:3]

    # Sau khi ghi một tương tác mới:
    refresh_profile(1)
    get_profile(1).excluded_movie_ids   # đã có phim vừa bấm "không quan tâm"

Thang điểm:
- Mọi trọng số là trọng số hiệu dụng = `signal_weight` x `0.5 ** (số_ngày / 30)`.
- `preference_vector` đã chuẩn hoá L2 (dài 1.0), trả `None` khi chưa có tín hiệu dương.
- `genre_affinities` là tổng trọng số hiệu dụng theo thể loại, sắp giảm dần.
"""

from __future__ import annotations

import math
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Mapping, Sequence

import numpy as np

from ml.config import DATA_DIR
from ml.signals import classify_signal, drop_superseded, load_signal_weights, time_decay_factor

# Điểm nền cho đánh giá offline chỉ dùng T1/T2; file gộp chứa cả tập test cuối.
BASE_RATING_PATHS = (
    DATA_DIR / "ratings_T1.parquet",
    DATA_DIR / "ratings_T2.parquet",
)

# Thời gian cache hồ sơ trong bộ nhớ (giây). Tương tác mới luôn gọi refresh ngay,
# nên TTL chỉ là lưới an toàn khi có tương tác ghi từ tiến trình khác.
DEFAULT_CACHE_TTL_SECONDS = 300.0

_GENRE_LIMIT = 20  # số thể loại tối đa trả về


# ---------------------------------------------------------------------------
# Cấu trúc đầu ra
# ---------------------------------------------------------------------------
@dataclass
class UserProfile:
    """Hồ sơ sở thích của một người dùng (hoặc một phiên khách)."""

    user_id: int | None
    session_key: str | None
    has_profile: bool
    interaction_count: int
    preference_vector: np.ndarray | None
    genre_affinities: list[dict[str, Any]]
    top_influential_movies: list[dict[str, Any]]
    excluded_movie_ids: list[int]
    updated_at: datetime
    as_of: datetime
    noise_count: int = 0
    base_decay_anchor: datetime | None = None
    source_counts: dict[str, int] = field(default_factory=dict)

    @property
    def actor_key(self) -> tuple[str, Any]:
        """Khoá định danh dùng cho cache: người dùng đăng nhập hoặc phiên khách."""
        if self.user_id is not None:
            return ("user", int(self.user_id))
        return ("session", str(self.session_key))

    def to_dict(self, *, include_vector: bool = False) -> dict[str, Any]:
        """
        Chuyển sang dict để trả JSON.

        `include_vector=False` (mặc định) bỏ vector 20.000 chiều cho nhẹ payload;
        vẫn kèm `preference_vector_size` và `preference_vector_norm` để kiểm tra.
        """
        vector = self.preference_vector
        payload: dict[str, Any] = {
            "user_id": self.user_id,
            "session_key": self.session_key,
            "has_profile": self.has_profile,
            "interaction_count": self.interaction_count,
            "noise_count": self.noise_count,
            "source_counts": dict(self.source_counts),
            "base_decay_anchor": _iso(self.base_decay_anchor) if self.base_decay_anchor else None,
            "genre_affinities": list(self.genre_affinities),
            "top_influential_movies": list(self.top_influential_movies),
            "excluded_movie_ids": list(self.excluded_movie_ids),
            "preference_vector_size": int(vector.shape[0]) if vector is not None else 0,
            "preference_vector_norm": round(float(np.linalg.norm(vector)), 6) if vector is not None else 0.0,
            "as_of": _iso(self.as_of),
            "updated_at": _iso(self.updated_at),
        }
        if include_vector:
            payload["preference_vector"] = vector.astype(float).tolist() if vector is not None else None
        return payload


def _iso(value: datetime) -> str:
    """Định dạng thời gian UTC dạng `...Z`."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _as_utc(value: datetime | None) -> datetime:
    """Chuẩn hoá datetime về UTC (dữ liệu cũ có thể không có timezone)."""
    if value is None:
        return datetime.now(timezone.utc)
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


# ---------------------------------------------------------------------------
# Nguồn dữ liệu
# ---------------------------------------------------------------------------
_RATINGS_CACHE: tuple[tuple[float, ...], Any] | None = None
_MOVIE_META: dict[int, dict[str, Any]] | None = None


def _ratings_frame():
    """Đọc và ghép rating T1/T2 cho đánh giá offline; tuyệt đối không nạp T3."""
    global _RATINGS_CACHE
    if not all(path.exists() for path in BASE_RATING_PATHS):
        return None
    mtimes = tuple(path.stat().st_mtime for path in BASE_RATING_PATHS)
    if _RATINGS_CACHE is not None and _RATINGS_CACHE[0] == mtimes:
        return _RATINGS_CACHE[1]

    import pandas as pd

    frames = [
        pd.read_parquet(path, columns=["user_id", "movie_id", "rating", "timestamp"])
        for path in BASE_RATING_PATHS
    ]
    frame = pd.concat(frames, ignore_index=True)
    _RATINGS_CACHE = (mtimes, frame)
    return frame


def _parquet_meta() -> dict[int, dict[str, Any]]:
    """Bảng tra `movie_id -> {title, genres}` từ `ml/data/movies.parquet` (cache)."""
    global _MOVIE_META
    if _MOVIE_META is not None:
        return _MOVIE_META

    from ml.content import load_movies

    meta: dict[int, dict[str, Any]] = {}
    df = load_movies()
    for row in df[["movie_id", "title", "genres"]].itertuples(index=False):
        meta[int(row.movie_id)] = {
            "title": str(row.title or ""),
            "genres": [g for g in str(row.genres or "").split("|") if g],
        }
    _MOVIE_META = meta
    return meta


def _movie_meta(movie_ids: Iterable[int]) -> dict[int, dict[str, Any]]:
    """`movie_id -> {title, genres}`: ưu tiên bảng `movies` để thấy phim admin vừa thêm / sửa."""
    wanted = [int(m) for m in movie_ids]
    base = _parquet_meta()
    meta = {m: base[m] for m in wanted if m in base}
    try:
        from backend.services.catalog_service import get_movies

        meta.update({m["movie_id"]: m for m in get_movies(wanted)})
    except Exception:  # pragma: no cover - CSDL là tuỳ chọn
        pass
    return meta


def _db_rows(
    user_id: int | None,
    session_key: str | None,
    db_session: Any | None,
) -> list[dict[str, Any]]:
    """
    Đọc tương tác từ bảng `interactions` (A2).

    Nếu không truyền `db_session`, tự mở session. Lỗi kết nối CSDL không làm hỏng
    hồ sơ: khi đó chỉ dùng điểm sao nền.
    """
    try:
        if db_session is None:
            from backend.db.database import get_session_factory

            session = get_session_factory()()
        else:
            session = db_session
        try:
            if user_id is not None:
                from backend.db.events import load_signal_rows

                return load_signal_rows(session, int(user_id))
            return _load_session_rows(session, str(session_key))
        finally:
            if db_session is None:
                session.close()
    except Exception:  # pragma: no cover - CSDL là tuỳ chọn
        return []


def _load_session_rows(session: Any, session_key: str) -> list[dict[str, Any]]:
    """Tương tác của khách chưa đăng nhập, gom theo `session_key`."""
    from backend.db.models import Interaction

    rows = (
        session.query(Interaction)
        .filter(Interaction.session_key == session_key)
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


def _base_rows(user_id: int | None) -> list[dict[str, Any]]:
    """
    Điểm sao nền từ T1/T2, chỉ dùng khi bật rõ ràng cho đánh giá offline.
    Dùng `classify_signal("rating", ...)` để có cùng quy tắc trọng số như hệ thống.
    """
    if user_id is None:
        return []
    frame = _ratings_frame()
    if frame is None:
        return []

    mine = frame[frame["user_id"] == int(user_id)]
    rows: list[dict[str, Any]] = []
    for movie_id, rating, timestamp in zip(mine["movie_id"], mine["rating"], mine["timestamp"]):
        decision = classify_signal("rating", rating=float(rating))
        rows.append(
            {
                "movie_id": int(movie_id),
                "action": "rating",
                "signal_weight": decision.weight,
                "exclude_from_recommendation": decision.exclude_from_recommendation,
                "occurred_at": datetime.fromtimestamp(int(timestamp), tz=timezone.utc),
                "signal_type": decision.signal_type,
            }
        )
    return rows


# ---------------------------------------------------------------------------
# A4: dựng hồ sơ
# ---------------------------------------------------------------------------
def build_profile(
    user_id: int | None = None,
    *,
    session_key: str | None = None,
    as_of: datetime | None = None,
    top_movies_limit: int = 10,
    include_base_ratings: bool = True,
    db_session: Any | None = None,
    content_index: Any | None = None,
) -> UserProfile:
    """
    Dựng hồ sơ sở thích hiện tại của một người dùng.

    Tham số:
        user_id             : ID người dùng đã đăng nhập (hoặc `None` nếu dùng phiên khách).
        session_key         : mã phiên cho khách chưa đăng nhập.
        as_of               : mốc thời gian tham chiếu, mặc định là bây giờ (UTC).
                              Dùng cho các kịch bản theo thời gian ở A6/A7.
        top_movies_limit    : số phim ảnh hưởng mạnh nhất cần trả về.
        include_base_ratings: gộp điểm nền T1/T2 (dành cho kiểm thử/đánh giá offline).
        db_session          : session SQLAlchemy có sẵn (tuỳ chọn).
        content_index       : chỉ mục TF-IDF có sẵn (tuỳ chọn, mặc định tự nạp).

    Đây là builder cấp thấp giữ mặc định tương thích cho thí nghiệm offline;
    các hàm dùng cho web (`get_profile` / `refresh_profile`) tắt nguồn này mặc định.

    Trả về `UserProfile`. Người dùng mới chưa có tương tác:
    `has_profile=False`, `preference_vector=None`, danh sách rỗng — tầng trên
    tự dùng phim khởi động nguội hoặc gợi ý phổ biến.
    """
    if user_id is None and not (session_key or "").strip():
        raise ValueError("Cần `user_id` hoặc `session_key` để dựng hồ sơ.")

    now = _as_utc(as_of)
    cfg = load_signal_weights()
    half_life = float(cfg.get("half_life_days", 30))
    exclusion_hours = int(cfg.get("exclusion", {}).get("hours", 168))

    db_rows = _db_rows(user_id, session_key, db_session)
    base_rows = _base_rows(user_id) if include_base_ratings else []

    # --- Mốc suy giảm cho điểm sao nền ---
    # Dữ liệu MovieLens kết thúc năm 2018. Nếu suy giảm tới hôm nay, mọi trọng số
    # thành ~1e-25 và hồ sơ của người dùng cũ bị rỗng. Vì vậy dữ liệu nền được suy
    # giảm theo mốc "lần chấm điểm cuối của chính người dùng" (giữ đúng thứ tự gần/xa
    # trong lịch sử), còn tương tác mới trong bảng `interactions` vẫn suy giảm theo `as_of`.
    base_anchor = max((_as_utc(r.get("occurred_at")) for r in base_rows), default=now)

    # --- Gộp hai nguồn, bỏ nhiễu (trọng số 0.0) ---
    effective: dict[int, float] = {}
    last_seen: dict[int, datetime] = {}
    noise_count = 0
    excluded: set[int] = set()

    def accumulate(rows: Iterable[Mapping[str, Any]], decay_at: datetime) -> None:
        nonlocal noise_count
        for row in rows:
            movie_id = int(row["movie_id"])
            weight = float(row.get("signal_weight") or 0.0)
            occurred_at = _as_utc(row.get("occurred_at"))

            decayed = weight * time_decay_factor(occurred_at, now=decay_at, config=cfg)
            if abs(weight) < 1e-9:
                noise_count += 1  # watch_short / bấm nhầm: không kéo lệch hồ sơ
            else:
                effective[movie_id] = effective.get(movie_id, 0.0) + decayed
                last_seen[movie_id] = max(last_seen.get(movie_id, occurred_at), occurred_at)

            # Loại trừ: phim bị đánh dấu âm và còn trong hạn (mặc định 168 giờ)
            if row.get("exclude_from_recommendation"):
                if (now - occurred_at) <= timedelta(hours=exclusion_hours):
                    excluded.add(movie_id)

    accumulate(base_rows, base_anchor)
    accumulate(drop_superseded(db_rows), now)
    interaction_count = len(base_rows) + len(db_rows)

    # `load_exclusion_set` là nguồn chuẩn khi có CSDL; phần trên phủ thêm dữ liệu nền
    db_excluded = _db_exclusion_set(user_id, now, exclusion_hours, db_session)
    excluded |= db_excluded

    # --- Vector sở thích: chỉ dùng tín hiệu dương ---
    positive = [(mid, w) for mid, w in effective.items() if w > 0]
    index = content_index
    if positive:
        if index is None:
            from ml.content import get_index

            index = get_index()
        preference_vector = index.user_vector(positive)
    else:
        preference_vector = None

    # --- Thể loại ưa thích ---
    meta = _movie_meta(effective)
    genre_scores: dict[str, float] = {}
    for movie_id, weight in effective.items():
        for genre in meta.get(movie_id, {}).get("genres", []):
            genre_scores[genre] = genre_scores.get(genre, 0.0) + weight
    genre_affinities = [
        {"genre": genre, "score": round(score, 4)}
        for genre, score in sorted(genre_scores.items(), key=lambda kv: kv[1], reverse=True)
        if abs(score) > 1e-9
    ][:_GENRE_LIMIT]

    # --- Phim ảnh hưởng mạnh nhất ---
    ranked = sorted(effective.items(), key=lambda kv: abs(kv[1]), reverse=True)[: max(0, top_movies_limit)]
    top_movies = [
        {
            "movie_id": movie_id,
            "title": meta.get(movie_id, {}).get("title", ""),
            "weight": round(weight, 4),
            "direction": "positive" if weight > 0 else "negative",
            "last_interaction_at": _iso(last_seen[movie_id]) if movie_id in last_seen else None,
        }
        for movie_id, weight in ranked
    ]

    return UserProfile(
        user_id=int(user_id) if user_id is not None else None,
        session_key=session_key,
        has_profile=bool(positive),
        interaction_count=interaction_count,
        noise_count=noise_count,
        preference_vector=preference_vector,
        genre_affinities=genre_affinities,
        top_influential_movies=top_movies,
        excluded_movie_ids=sorted(excluded),
        source_counts={"base_ratings": len(base_rows), "db_interactions": len(db_rows)},
        base_decay_anchor=base_anchor if base_rows else None,
        as_of=now,
        updated_at=datetime.now(timezone.utc),
    )


def _db_exclusion_set(
    user_id: int | None,
    as_of: datetime,
    exclusion_hours: int,
    db_session: Any | None,
) -> set[int]:
    """Đọc tập loại trừ chuẩn từ `load_exclusion_set` (bỏ qua nếu không có CSDL)."""
    if user_id is None:
        return set()
    try:
        if db_session is None:
            from backend.db.database import get_session_factory
            from backend.db.events import load_exclusion_set

            session = get_session_factory()()
        else:
            from backend.db.events import load_exclusion_set

            session = db_session
        try:
            return load_exclusion_set(session, int(user_id), since=as_of - timedelta(hours=exclusion_hours))
        finally:
            if db_session is None:
                session.close()
    except Exception:  # pragma: no cover - CSDL là tuỳ chọn
        return set()


# ---------------------------------------------------------------------------
# A5: cache hồ sơ và làm mới tức thời
# ---------------------------------------------------------------------------
MAX_CACHE_SIZE = 500
_CACHE: OrderedDict[tuple[str, Any, int, bool, str | None], tuple[float, UserProfile]] = OrderedDict()
_CACHE_LOCK = threading.Lock()


def _actor_key(user_id: int | None, session_key: str | None) -> tuple[str, Any]:
    return ("user", int(user_id)) if user_id is not None else ("session", str(session_key))


def _cache_key(
    user_id: int | None,
    session_key: str | None,
    top_movies_limit: int,
    include_base_ratings: bool,
    as_of: datetime | None,
) -> tuple[str, Any, int, bool, str | None]:
    # as_of cũng làm thay đổi kết quả trong các replay offline.
    as_of_key = _as_utc(as_of).isoformat(timespec="microseconds") if as_of is not None else None
    return (
        *_actor_key(user_id, session_key),
        int(top_movies_limit),
        bool(include_base_ratings),
        as_of_key,
    )


def _purge_expired_locked(now: float | None = None) -> None:
    """Xoá mục quá TTL; chỉ gọi khi đang giữ `_CACHE_LOCK`."""
    current = time.monotonic() if now is None else now
    expired = [
        key for key, (created_at, _profile) in _CACHE.items()
        if current - created_at > DEFAULT_CACHE_TTL_SECONDS
    ]
    for key in expired:
        _CACHE.pop(key, None)


def _store_profile(
    key: tuple[str, Any, int, bool, str | None], profile: UserProfile
) -> None:
    now = time.monotonic()
    with _CACHE_LOCK:
        _purge_expired_locked(now)
        _CACHE[key] = (now, profile)
        _CACHE.move_to_end(key)
        while len(_CACHE) > MAX_CACHE_SIZE:
            _CACHE.popitem(last=False)


def refresh_profile(
    user_id: int | None = None,
    *,
    session_key: str | None = None,
    as_of: datetime | None = None,
    top_movies_limit: int = 10,
    include_base_ratings: bool = False,
    db_session: Any | None = None,
) -> UserProfile:
    """
    Tính lại và ghi đè hồ sơ của đúng một người dùng.

    Gọi hàm này ngay sau khi commit một tương tác mới (`POST /api/feedback`).
    Chỉ hồ sơ trong bộ nhớ thay đổi; mô hình SVD/LightGBM giữ nguyên phiên bản.
    """
    profile = build_profile(
        user_id,
        session_key=session_key,
        as_of=as_of,
        top_movies_limit=top_movies_limit,
        include_base_ratings=include_base_ratings,
        db_session=db_session,
    )
    key = _cache_key(user_id, session_key, top_movies_limit, include_base_ratings, as_of)
    actor = _actor_key(user_id, session_key)
    with _CACHE_LOCK:
        _purge_expired_locked()
        # Refresh thay thế mọi biến thể tham số đã cache cho cùng một actor.
        for old_key in [key for key in _CACHE if key[:2] == actor]:
            _CACHE.pop(old_key, None)
    _store_profile(key, profile)
    return profile


def get_profile(
    user_id: int | None = None,
    *,
    session_key: str | None = None,
    max_age_seconds: float = DEFAULT_CACHE_TTL_SECONDS,
    force_refresh: bool = False,
    as_of: datetime | None = None,
    top_movies_limit: int = 10,
    include_base_ratings: bool = False,
    db_session: Any | None = None,
) -> UserProfile:
    """
    Lấy hồ sơ trong cache; cache cũ hơn `max_age_seconds` thì tính lại.

    Truyền `force_refresh=True` để bỏ qua cache. Điểm MovieLens nền mặc định tắt;
    chỉ bật `include_base_ratings=True` trong kiểm thử/đánh giá offline.
    """
    key = _cache_key(user_id, session_key, top_movies_limit, include_base_ratings, as_of)
    if not force_refresh:
        with _CACHE_LOCK:
            _purge_expired_locked()
            cached = _CACHE.get(key)
            if cached is not None:
                _CACHE.move_to_end(key)
        if cached is not None:
            age = time.monotonic() - cached[0]
            if age <= max_age_seconds:
                return cached[1]

    return refresh_profile(
        user_id,
        session_key=session_key,
        as_of=as_of,
        top_movies_limit=top_movies_limit,
        include_base_ratings=include_base_ratings,
        db_session=db_session,
    )


def invalidate_profile(user_id: int | None = None, *, session_key: str | None = None) -> bool:
    """Xoá hồ sơ khỏi cache. Trả `True` nếu có bản trong cache."""
    actor = _actor_key(user_id, session_key)
    with _CACHE_LOCK:
        matching = [key for key in _CACHE if key[:2] == actor]
        for key in matching:
            _CACHE.pop(key, None)
        return bool(matching)


def cache_size() -> int:
    """Số hồ sơ đang giữ trong bộ nhớ (dùng cho kiểm thử / giám sát)."""
    with _CACHE_LOCK:
        _purge_expired_locked()
        return len(_CACHE)


def clear_cache() -> None:
    """Xoá toàn bộ cache hồ sơ (dùng trong kiểm thử)."""
    with _CACHE_LOCK:
        _CACHE.clear()


def merge_session_into_user(session_key: str, user_id: int) -> UserProfile:
    """
    Gộp hồ sơ của khách vào tài khoản khi họ đăng nhập / đăng ký.

    Tương tác cũ vẫn gắn `session_key` trong bảng `interactions`; nếu hệ thống
    muốn chúng thuộc về tài khoản, cần cập nhật cột đó ở tầng CSDL khi đăng nhập.
    Hàm này chỉ làm mới hồ sơ theo `user_id` và xoá hồ sơ phiên khỏi cache.
    """
    invalidate_profile(user_id=user_id)
    invalidate_profile(session_key=session_key)
    return refresh_profile(user_id=user_id)


def summary(profile: UserProfile) -> str:
    """Chuỗi mô tả ngắn để ghi log / kiểm tra nhanh."""
    top = ", ".join(f"{g['genre']} {g['score']:+.2f}" for g in profile.genre_affinities[:3]) or "—"
    return (
        f"user={profile.user_id} session={profile.session_key} "
        f"has_profile={profile.has_profile} interactions={profile.interaction_count} "
        f"noise={profile.noise_count} excluded={len(profile.excluded_movie_ids)} "
        f"genres=[{top}]"
    )
