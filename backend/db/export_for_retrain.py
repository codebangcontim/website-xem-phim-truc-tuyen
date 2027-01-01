"""Đồng bộ dữ liệu từ CSDL PostgreSQL/SQLite sang dạng dùng cho retrain.

Cung cấp:
- `export_movies_to_parquet(session, output_path)`: xuất bảng `movies` đúng 20 cột
  và kiểu dữ liệu như `ml/data/movies.parquet`, ghi nguyên tử qua file `.tmp`.
- `export_interactions_to_ratings_df(session)`: lấy tương tác của người dùng đã
  đăng nhập, bỏ nhiễu `watch_short` / trọng số 0, quy đổi về 4 cột
  `userId, movieId, rating, timestamp` (thang 0.5–5.0).

Không ghi vào CSDL. Chỉ đọc dữ liệu và ghi ra đường dẫn do nơi gọi chỉ định.
"""

from __future__ import annotations

import math
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

# Thứ tự 20 cột chuẩn của ml/data/movies.parquet
MOVIE_EXPORT_COLUMNS: list[str] = [
    "movie_id",
    "title",
    "genres",
    "tmdb_id",
    "keywords",
    "overview",
    "director",
    "cast",
    "runtime",
    "adult",
    "imdb_id",
    "year",
    "tmdb_genres",
    "genres_all",
    "tags_text",
    "popularity",
    "vote_average",
    "vote_count",
    "poster_path",
    "tmdb_matched",
]

# Kiểu dữ liệu đích khớp 100% với file movies.parquet hiện tại
MOVIE_EXPORT_DTYPES: dict[str, Any] = {
    "movie_id": "int64",
    "title": "str",
    "genres": "str",
    "tmdb_id": "int64",
    "keywords": "str",
    "overview": "str",
    "director": "str",
    "cast": "str",
    "runtime": "float64",
    "adult": "bool",
    "imdb_id": "Int64",
    "year": "Int16",
    "tmdb_genres": "str",
    "genres_all": "str",
    "tags_text": "str",
    "popularity": "float64",
    "vote_average": "float64",
    "vote_count": "Int32",
    "poster_path": "str",
    "tmdb_matched": "bool",
}

RATINGS_COLUMNS: list[str] = ["userId", "movieId", "rating", "timestamp"]

# Quy đổi hành vi ngầm sang thang điểm 0.5–5.0 khi không có rating thật.
ACTION_RATING_MAP: dict[str, float] = {
    "like": 4.5,
    "favorite": 4.5,
    "love": 4.5,
    "complete": 4.0,
    "watch_complete": 4.0,
    "completed": 4.0,
    "add_to_list": 3.5,
    "watchlist_add": 3.5,
    "watchlist": 3.5,
    "bookmark": 3.5,
    "watch": 3.5,
    "play": 3.0,
    "detail_view": 3.0,
    "click": 2.5,
    "skip": 2.0,
    "not_interested": 1.0,
    "dislike": 1.0,
}


def _clean_missing(value: Any) -> Any:
    """Đổi NaN/NaT/numpy scalar sang giá trị Python an toàn cho ghi DB/parquet."""
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if hasattr(value, "item"):
        return value.item()
    return value


def _movie_records_from_db(session: Session) -> list[dict[str, Any]]:
    """Đọc toàn bộ bảng `movies` thành list dict chỉ gồm 20 cột xuất chuẩn."""
    from backend.db.models import Movie

    rows = session.scalars(select(Movie)).all()
    records: list[dict[str, Any]] = []
    for row in rows:
        record: dict[str, Any] = {}
        for col in MOVIE_EXPORT_COLUMNS:
            record[col] = _clean_missing(getattr(row, col, None))
        # Các cột bắt buộc trong schema đích
        if record["movie_id"] is None:
            continue
        record["movie_id"] = int(record["movie_id"])
        record["title"] = "" if record["title"] is None else str(record["title"])
        record["tmdb_id"] = 0 if record["tmdb_id"] is None else int(record["tmdb_id"])
        record["adult"] = bool(record["adult"]) if record["adult"] is not None else False
        record["tmdb_matched"] = (
            bool(record["tmdb_matched"]) if record["tmdb_matched"] is not None else False
        )
        records.append(record)
    return records


def export_movies_to_parquet(session: Session, output_path: str | os.PathLike[str]) -> int:
    """Xuất bảng `movies` ra parquet đúng 20 cột, ghi nguyên tử qua `.tmp`.

    Trả về số phim đã xuất.
    """
    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    records = _movie_records_from_db(session)

    df = pd.DataFrame(records, columns=MOVIE_EXPORT_COLUMNS)
    for col, dtype in MOVIE_EXPORT_DTYPES.items():
        try:
            df[col] = df[col].astype(dtype)
        except (TypeError, ValueError):
            # Cột số nullable có giá trị thiếu: giữ kiểu nullable tương ứng nếu có
            fallback = {
                "tmdb_id": "Int64",
                "runtime": "float64",
                "popularity": "float64",
                "vote_average": "float64",
                "imdb_id": "Int64",
                "year": "Int16",
                "vote_count": "Int32",
            }.get(col)
            if fallback:
                df[col] = pd.to_numeric(df[col], errors="coerce").astype(fallback)
            else:
                df[col] = df[col].astype(dtype)

    tmp_path = out_path.with_name(out_path.name + ".tmp")
    try:
        df.to_parquet(tmp_path, index=False)
        os.replace(tmp_path, out_path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
    return int(len(df))


def _to_unix_seconds(value: Any) -> int:
    """Đổi datetime (timezone-aware hoặc naive) sang Unix giây int64."""
    if value is None:
        return 0
    if isinstance(value, datetime):
        dt = value
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp())
    try:
        ts = pd.Timestamp(value)
        if ts.tzinfo is None:
            ts = ts.tz_localize("UTC")
        return int(ts.timestamp())
    except Exception:  # noqa: BLE001 - dữ liệu thời gian lỗi -> 0
        return 0


def _clamp_rating(value: float) -> float:
    """Kẹp điểm về [0.5, 5.0] và làm tròn 0.1."""
    return round(min(5.0, max(0.5, float(value))), 1)


def _implicit_action_to_rating(action: str, signal_weight: float | None) -> float:
    """Quy đổi một hành vi ngầm sang thang điểm 0.5–5.0."""
    key = (action or "").strip().lower()
    if key in ACTION_RATING_MAP:
        return ACTION_RATING_MAP[key]
    weight = float(signal_weight or 0.0)
    # Trọng số tín hiệu hiện nằm trong [-5, 5]; quy về quanh mốc trung tính 3.0
    return _clamp_rating(3.0 + weight)


def export_interactions_to_ratings_df(session: Session) -> pd.DataFrame:
    """Xuất tương tác người dùng đã đăng nhập thành 4 cột chuẩn cho retrain.

    - Bỏ bản ghi khách (`user_id IS NULL`).
    - Bỏ nhiễu: hành động `watch_short` hoặc `signal_weight == 0.0`.
    - Bỏ hành vi đã bị thay thế (chấm sao lại, bỏ khỏi danh sách): `drop_superseded`.
    - Ưu tiên `rating` thật (0.5–5.0); nếu không có thì quy đổi theo hành động.
    - Trùng `(userId, movieId)`: giữ bản ghi có rating thật, nếu cùng loại thì
      giữ bản ghi mới nhất.
    """
    from backend.db.models import Interaction
    from ml.signals import drop_superseded

    rows = session.execute(
        select(
            Interaction.user_id,
            Interaction.movie_id,
            Interaction.action,
            Interaction.rating,
            Interaction.signal_weight,
            Interaction.occurred_at,
            Interaction.created_at,
        ).where(
            Interaction.user_id.is_not(None),
            Interaction.action != "watch_short",
        ).order_by(Interaction.occurred_at.asc(), Interaction.id.asc())
    ).all()

    by_user: dict[int, list[Any]] = {}
    for row in rows:
        by_user.setdefault(int(row.user_id), []).append(row)
    current_rows = [row for user_rows in by_user.values() for row in drop_superseded(user_rows)]

    records: list[dict[str, Any]] = []
    for row in current_rows:
        action = str(row.action or "").strip().lower()
        weight = float(row.signal_weight or 0.0)
        if action == "watch_short" or weight == 0.0:
            continue

        raw_rating = row.rating
        has_real_rating = (
            raw_rating is not None
            and not (isinstance(raw_rating, float) and math.isnan(float(raw_rating)))
            and 0.5 <= float(raw_rating) <= 5.0
        )
        if has_real_rating:
            rating = _clamp_rating(float(raw_rating))
        else:
            rating = _implicit_action_to_rating(action, weight)

        ts = _to_unix_seconds(row.occurred_at if row.occurred_at is not None else row.created_at)
        records.append(
            {
                "userId": int(row.user_id),
                "movieId": int(row.movie_id),
                "rating": float(rating),
                "timestamp": int(ts),
                "_priority": 1 if has_real_rating else 0,
            }
        )

    if not records:
        return pd.DataFrame(
            {
                "userId": pd.Series(dtype="int64"),
                "movieId": pd.Series(dtype="int64"),
                "rating": pd.Series(dtype="float64"),
                "timestamp": pd.Series(dtype="int64"),
            }
        )

    df = pd.DataFrame(records)
    # Ưu tiên rating thật, sau đó bản ghi mới nhất
    df = df.sort_values(
        ["userId", "movieId", "_priority", "timestamp"],
        ascending=[True, True, False, False],
        kind="mergesort",
    )
    df = df.drop_duplicates(subset=["userId", "movieId"], keep="first")
    df = df.sort_values(["timestamp", "userId", "movieId"], kind="mergesort").reset_index(drop=True)
    df["userId"] = df["userId"].astype("int64")
    df["movieId"] = df["movieId"].astype("int64")
    df["rating"] = df["rating"].astype("float64")
    df["timestamp"] = df["timestamp"].astype("int64")
    return df[RATINGS_COLUMNS]
