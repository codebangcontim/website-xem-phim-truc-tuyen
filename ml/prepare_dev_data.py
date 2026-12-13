"""
Tiện ích tải dữ liệu MovieLens ml-latest-small và tạo tập chia T1 / T2 / T3 chuẩn.
Phụ trách: Trần Lê Quang Hữu - MSSV: N23DCCN024

Mục đích:
1. Giúp Thành viên C chủ động chạy thử toàn bộ pipeline (C2 -> C8) ngay từ ngày 14/12
   mà không phải chờ Thành viên A bàn giao dữ liệu vào tối 15/12.
2. Khi Thành viên A bàn giao `movies.parquet` (đã ghép thêm TMDB overview, runtime,
   keywords, director, cast, adult) và `ratings_T1/T2/T3.parquet`, các module của C
   tự động đọc trực tiếp file của A mà không cần sửa mã nguồn.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from ml.config import DATA_DIR, RAW_DATA_DIR, SPLIT_RATIOS

MOVIELENS_SMALL_URL = "https://files.grouplens.org/datasets/movielens/ml-latest-small.zip"


def ensure_movielens_raw(raw_dir: Path = RAW_DATA_DIR) -> Path:
    """Tải và giải nén `ml-latest-small.zip` nếu chưa có trên máy."""
    extracted_dir = raw_dir / "ml-latest-small"
    if (extracted_dir / "ratings.csv").exists() and (extracted_dir / "movies.csv").exists():
        return extracted_dir

    raw_dir.mkdir(parents=True, exist_ok=True)
    zip_path = raw_dir / "ml-latest-small.zip"
    if not zip_path.exists():
        print(f"[Data] Đang tải MovieLens ml-latest-small từ {MOVIELENS_SMALL_URL} ...")
        resp = requests.get(MOVIELENS_SMALL_URL, timeout=60)
        resp.raise_for_status()
        zip_path.write_bytes(resp.content)

    print(f"[Data] Đang giải nén vào {raw_dir} ...")
    with zipfile.ZipFile(zip_path, "r") as zf:
        zf.extractall(raw_dir)
    return extracted_dir


def split_per_user_temporal(
    ratings_df: pd.DataFrame,
    ratios: tuple[float, float, float] = SPLIT_RATIOS,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """
    Chia dữ liệu theo thời gian trên TỪNG NGƯỜI DÙNG (per-user temporal split):
    - Sắp xếp lịch sử của mỗi `user_id` tăng dần theo `timestamp`.
    - 60% đầu -> T1 (huấn luyện SVD & hồ sơ TF-IDF ban đầu)
    - 20% giữa -> T2 (gán nhãn huấn luyện LightGBM Ranker / Cây quyết định / SVM)
    - 20% cuối -> T3 (tập kiểm thử tương lai độc lập cho Bảng 5 phương pháp)

    Cách chia này chống rò rỉ dữ liệu tương lai của từng người dùng đồng thời giữ
    được lịch sử người dùng xuyên suốt 3 pha (tránh lỗi tập user T1, T2, T3 rời nhau).
    """
    r1, r2, _ = ratios
    df_sorted = ratings_df.sort_values(["user_id", "timestamp", "movie_id"]).reset_index(drop=True)

    t1_parts, t2_parts, t3_parts = [], [], []
    for _, group in df_sorted.groupby("user_id", sort=False):
        n = len(group)
        if n < 5:
            t1_parts.append(group)
            continue
        i1 = max(1, int(round(n * r1)))
        i2 = max(i1 + 1, int(round(n * (r1 + r2))))
        i2 = min(i2, n - 1)
        t1_parts.append(group.iloc[:i1])
        t2_parts.append(group.iloc[i1:i2])
        t3_parts.append(group.iloc[i2:])

    t1 = pd.concat(t1_parts, ignore_index=True)
    t2 = pd.concat(t2_parts, ignore_index=True)
    t3 = pd.concat(t3_parts, ignore_index=True)
    return t1, t2, t3


def prepare_parquet_datasets(force: bool = False) -> dict[str, Path]:
    """
    Chuẩn hoá dữ liệu MovieLens sang các file `.parquet` đúng chuẩn giao tiếp A -> C:
    - `ml/data/movies.parquet`
    - `ml/data/ratings_clean.parquet`
    - `ml/data/ratings_T1.parquet`
    - `ml/data/ratings_T2.parquet`
    - `ml/data/ratings_T3.parquet`
    """
    paths = {
        "movies": DATA_DIR / "movies.parquet",
        "ratings_clean": DATA_DIR / "ratings_clean.parquet",
        "T1": DATA_DIR / "ratings_T1.parquet",
        "T2": DATA_DIR / "ratings_T2.parquet",
        "T3": DATA_DIR / "ratings_T3.parquet",
    }

    if not force and all(p.exists() for p in paths.values()):
        return paths

    ml_dir = ensure_movielens_raw()
    movies = pd.read_csv(ml_dir / "movies.csv")
    links = pd.read_csv(ml_dir / "links.csv")
    ratings = pd.read_csv(ml_dir / "ratings.csv")
    tags_path = ml_dir / "tags.csv"
    tags = pd.read_csv(tags_path) if tags_path.exists() else pd.DataFrame(columns=["movieId", "tag"])

    # Chuẩn hoá tên cột snake_case thống nhất giữa Backend (A) và ML (C)
    movies = movies.rename(columns={"movieId": "movie_id"})
    links = links.rename(columns={"movieId": "movie_id", "imdbId": "imdb_id", "tmdbId": "tmdb_id"})
    ratings = ratings.rename(columns={"userId": "user_id", "movieId": "movie_id"})

    # Chỉ giữ các phim có tmdb_id hợp lệ (đúng quy ước Mục 3.2 Kế hoạch v3.0)
    movies = movies.merge(links[["movie_id", "tmdb_id"]], on="movie_id", how="left")
    movies = movies.dropna(subset=["tmdb_id"]).copy()
    movies["tmdb_id"] = movies["tmdb_id"].astype(int)

    # Gom user tags của MovieLens làm cột `keywords` dự phòng khi chưa ghép TMDB API
    if not tags.empty:
        tags = tags.rename(columns={"movieId": "movie_id"})
        tags["tag"] = tags["tag"].fillna("").astype(str).str.lower().str.strip()
        agg_tags = (
            tags.groupby("movie_id")["tag"]
            .apply(lambda s: " ".join(dict.fromkeys(t for t in s if t)))
            .reset_index()
            .rename(columns={"tag": "keywords"})
        )
        movies = movies.merge(agg_tags, on="movie_id", how="left")
    else:
        movies["keywords"] = ""

    movies["keywords"] = movies["keywords"].fillna("")
    movies["genres"] = movies["genres"].fillna("").replace("(no genres listed)", "")
    if "overview" not in movies.columns:
        movies["overview"] = ""
    if "director" not in movies.columns:
        movies["director"] = ""
    if "cast" not in movies.columns:
        movies["cast"] = ""
    if "runtime" not in movies.columns:
        # Giá trị mặc định hợp lý khi chưa ghép TMDB API; khi A ghép TMDB xong cột này có số thật
        rng = np.random.default_rng(42)
        movies["runtime"] = rng.integers(85, 145, size=len(movies))
    if "adult" not in movies.columns:
        movies["adult"] = False

    valid_movie_ids = set(movies["movie_id"].tolist())
    ratings = ratings[ratings["movie_id"].isin(valid_movie_ids)].copy()
    ratings = ratings.drop_duplicates(subset=["user_id", "movie_id"], keep="last")
    ratings["user_id"] = ratings["user_id"].astype(int)
    ratings["movie_id"] = ratings["movie_id"].astype(int)
    ratings["rating"] = ratings["rating"].astype(float)
    ratings["timestamp"] = ratings["timestamp"].astype(int)

    t1, t2, t3 = split_per_user_temporal(ratings)

    movies.to_parquet(paths["movies"], index=False)
    ratings.to_parquet(paths["ratings_clean"], index=False)
    t1.to_parquet(paths["T1"], index=False)
    t2.to_parquet(paths["T2"], index=False)
    t3.to_parquet(paths["T3"], index=False)

    print(
        f"[Data] Hoàn tất chuẩn bị dữ liệu: {len(movies)} phim (có TMDB ID), "
        f"{ratings['user_id'].nunique()} users, {len(ratings)} ratings "
        f"(T1={len(t1)}, T2={len(t2)}, T3={len(t3)})."
    )
    return paths


if __name__ == "__main__":
    prepare_parquet_datasets(force=True)
