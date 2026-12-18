"""
Đổ toàn bộ phim từ `ml/data/movies.parquet` vào bảng `movies` (Task A8 - Trụ cột 3).

Cách chạy từ thư mục gốc dự án:
    .venv/Scripts/python.exe -m backend.db.seed_movies

Đặc điểm:
- Chạy lại nhiều lần vẫn an toàn: bỏ qua các `movie_id` đã có trong bảng.
- Chỉ ghi bảng `movies`; KHÔNG sửa `models/tfidf.pkl` và KHÔNG huấn luyện lại
  SVD/LightGBM (chỉ mục TF-IDF đã dựng sẵn từ đúng 9.734 phim này).
- Giá trị thiếu (NaN/NA của pandas) được đổi thành NULL.
"""

from __future__ import annotations

import math
import sys

import pandas as pd
from sqlalchemy import func, insert, select

from backend.db.database import get_engine, get_session_factory
from backend.db.models import Movie, utc_now

PARQUET_PATH = "ml/data/movies.parquet"

# Thứ tự cột khi ghi vào bảng movies (khớp cột trong movies.parquet)
COLUMNS: list[str] = [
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


def _clean(value: object) -> object:
    """Đổi NaN/NA của pandas thành None; giữ nguyên kiểu Python cơ bản."""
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


def _row_to_dict(series: pd.Series) -> dict[str, object]:
    row = {col: _clean(series[col]) for col in COLUMNS}
    # Hai cột NOT NULL: thiếu thì dùng giá trị mặc định
    if row["title"] is None:
        row["title"] = f"Phim #{row['movie_id']}"
    row["adult"] = bool(row["adult"]) if row["adult"] is not None else False
    row["tmdb_matched"] = bool(row["tmdb_matched"]) if row["tmdb_matched"] is not None else False
    return row


def seed_movies(parquet_path: str = PARQUET_PATH) -> dict[str, int]:
    """Đổ phim còn thiếu vào bảng `movies`; trả về số liệu để báo cáo."""
    df = pd.read_parquet(parquet_path)
    missing_cols = [c for c in COLUMNS if c not in df.columns]
    if missing_cols:
        raise RuntimeError(f"File parquet thiếu cột: {missing_cols}")

    df = df.drop_duplicates(subset=["movie_id"])
    source_count = len(df)

    session_factory = get_session_factory()
    with session_factory() as session:
        existing_ids = set(session.scalars(select(Movie.movie_id)).all())
        now = utc_now()
        rows: list[dict[str, object]] = []
        for _, series in df.iterrows():
            movie_id = int(series["movie_id"])
            if movie_id in existing_ids:
                continue
            row = _row_to_dict(series)
            row["movie_id"] = movie_id
            row["created_at"] = now
            row["updated_at"] = now
            rows.append(row)

        if rows:
            session.execute(insert(Movie), rows)
        session.commit()

    # Đếm lại cho chắc sau commit
    with get_engine().connect() as conn:
        total = conn.execute(select(func.count()).select_from(Movie)).scalar_one()

    return {
        "source": source_count,
        "inserted": len(rows),
        "skipped": source_count - len(rows),
        "total": int(total or 0),
    }


def main() -> int:
    result = seed_movies()
    print(
        f"movies.parquet: {result['source']} phim | "
        f"chèn mới: {result['inserted']} | bỏ qua (đã có): {result['skipped']} | "
        f"tổng trong bảng movies: {result['total']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
