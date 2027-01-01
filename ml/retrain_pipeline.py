"""Pipeline huấn luyện lại mô hình từ dữ liệu DB đã đồng bộ.

Khác với `ml/experiments/exp2_time_replay.py` (bài thí nghiệm cố định, ghi đè v1..v4):
- Đọc `movies.parquet`, `ratings_T1.parquet`, `ratings_T2.parquet` và gộp thêm
  tương tác mới đã chuẩn hoá từ CSDL.
- Giữ nguyên `ratings_T3.parquet` làm tập kiểm thử độc lập.
- Sinh phiên bản mới nối tiếp (`v5`, `v6`, ...), bỏ qua `v5_noisy_candidate`,
  không ghi đè bản cũ.
- Dùng `ModelRegistry.register_version()` để chạy Smoke Test, xét cổng đánh giá
  và append vào `metadata.json` / `retrain_history.json`.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ml.build_ranking_data import (
    HistoricalFeatureContext,
    build_feature_context,
    build_ranking_training_dataframe,
    compute_features_for_user_candidates,
    generate_candidates_for_user,
)
from ml.collab import SVDRecommender
from ml.config import (
    DATA_DIR,
    MAX_CANDIDATES_PER_USER,
    MODELS_DIR,
    RELEVANT_THRESHOLD,
    SVD_CONFIG,
    TOP_K,
)
from ml.metrics import evaluate_recommendations
from ml.ranker import CineMatchRanker
from ml.registry import ModelRegistry

DEFAULT_MIN_INTERACTIONS = 20
DEFAULT_MIN_UNIQUE_USERS = 3

_VERSION_DIR_RE = re.compile(r"^v(\d+)$")


def next_version_name(models_dir: str | Path) -> str:
    """Tìm tên phiên bản kế tiếp (v5, v6, ...), bỏ qua bản có hậu tố thí nghiệm."""
    models_path = Path(models_dir)
    manifest_path = models_path / "metadata.json"
    highest = 0

    if models_path.exists():
        for child in models_path.iterdir():
            if child.is_dir():
                match = _VERSION_DIR_RE.match(child.name)
                if match:
                    highest = max(highest, int(match.group(1)))

    if manifest_path.exists():
        try:
            import json

            with open(manifest_path, "r", encoding="utf-8") as f:
                manifest = json.load(f)
            for name in (manifest.get("versions") or {}).keys():
                match = _VERSION_DIR_RE.match(str(name))
                if match:
                    highest = max(highest, int(match.group(1)))
        except Exception:  # noqa: BLE001 - manifest lỗi vẫn dựa vào thư mục
            pass

    candidate = f"v{highest + 1}"
    while (models_path / candidate).exists():
        highest += 1
        candidate = f"v{highest + 1}"
    return candidate


def _normalize_ratings_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Chấp nhận cả tên cột camelCase và snake_case, trả về 4 cột chuẩn nội bộ."""
    out = df.copy()
    rename_map = {"userId": "user_id", "movieId": "movie_id"}
    out = out.rename(columns={k: v for k, v in rename_map.items() if k in out.columns})
    if "user_id" not in out.columns and "userId" in df.columns:
        out["user_id"] = df["userId"]
    required = ["user_id", "movie_id", "rating", "timestamp"]
    missing = [c for c in required if c not in out.columns]
    if missing:
        raise ValueError(f"Thiếu cột dữ liệu tương tác: {missing}")
    out = out[required].copy()
    out["user_id"] = pd.to_numeric(out["user_id"], errors="coerce")
    out["movie_id"] = pd.to_numeric(out["movie_id"], errors="coerce")
    out["rating"] = pd.to_numeric(out["rating"], errors="coerce")
    out["timestamp"] = pd.to_numeric(out["timestamp"], errors="coerce")
    out = out.dropna(subset=["user_id", "movie_id", "rating", "timestamp"])
    out = out[
        (out["rating"] >= 0.5)
        & (out["rating"] <= 5.0)
        & (out["timestamp"] > 0)
        & (out["user_id"] >= 0)
    ].copy()
    out["user_id"] = out["user_id"].astype("int64")
    out["movie_id"] = out["movie_id"].astype("int64")
    out["rating"] = out["rating"].astype("float64")
    out["timestamp"] = out["timestamp"].astype("int64")
    return out


# Mã tài khoản web (1, 2, 3...) trùng số với người dùng MovieLens (1-610). Cộng thêm khoảng này
# khi huấn luyện để hai người khác nhau không bị gộp làm một.
WEB_USER_ID_OFFSET = 1_000_000


def _normalize_new_interactions(interactions_df: pd.DataFrame) -> pd.DataFrame:
    """Chuẩn hoá DataFrame tương tác DB về 4 cột nội bộ."""
    if interactions_df is None or len(interactions_df) == 0:
        return pd.DataFrame(
            {
                "user_id": pd.Series(dtype="int64"),
                "movie_id": pd.Series(dtype="int64"),
                "rating": pd.Series(dtype="float64"),
                "timestamp": pd.Series(dtype="int64"),
            }
        )
    df = interactions_df.copy()
    if "userId" in df.columns or "movieId" in df.columns:
        df = df.rename(columns={"userId": "user_id", "movieId": "movie_id"})
    if "occurred_at" in df.columns and "timestamp" not in df.columns:
        ts = pd.to_datetime(df["occurred_at"], errors="coerce", utc=True)
        df["timestamp"] = (ts.astype("int64") // 10**9).fillna(0).astype("int64")
    normalized = _normalize_ratings_columns(
        df[[c for c in ("user_id", "movie_id", "rating", "timestamp") if c in df.columns]]
    )
    if normalized.empty:
        return normalized
    return normalized.drop_duplicates(subset=["user_id", "movie_id"], keep="last")


def _split_internal_train_for_ranker(cum_df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Tách dữ liệu tích luỹ thành 75% đầu (Tầng 1) và 25% cuối (nhãn LightGBM)."""
    df = cum_df.sort_values(["user_id", "timestamp", "movie_id"]).reset_index(drop=True)
    h_parts, l_parts = [], []
    for _, grp in df.groupby("user_id", sort=False):
        n = len(grp)
        if n < 4:
            h_parts.append(grp)
            continue
        cut = min(max(1, int(round(n * 0.75))), n - 1)
        h_parts.append(grp.iloc[:cut])
        l_parts.append(grp.iloc[cut:])
    if not h_parts:
        return df.iloc[0:0].copy(), df.copy()
    return (
        pd.concat(h_parts, ignore_index=True),
        pd.concat(l_parts, ignore_index=True) if l_parts else df.iloc[0:0].copy(),
    )


def _evaluate_on_t3(
    ctx: HistoricalFeatureContext,
    ranker: CineMatchRanker,
    relevant_map: dict[int, set[int]],
    catalog_size: int,
) -> dict[str, float]:
    """Đánh giá một ranker trên tập kiểm thử T3 cố định."""
    eval_users = sorted(u for u, rel in relevant_map.items() if rel)
    recs: dict[int, list[int]] = {}
    for uid in eval_users:
        cands = generate_candidates_for_user(
            ctx, uid, max_candidates=MAX_CANDIDATES_PER_USER
        )
        if not cands:
            recs[uid] = []
            continue
        feat_df = compute_features_for_user_candidates(ctx, uid, cands)
        if feat_df.empty:
            recs[uid] = []
            continue
        scores = ranker.predict_scores(feat_df)
        mids = feat_df["movie_id"].to_numpy(dtype=int)
        order = np.argsort(scores)[::-1][:TOP_K]
        recs[uid] = mids[order].tolist()
    return evaluate_recommendations(recs, relevant_map, catalog_size=catalog_size, k=TOP_K)


def run_retrain_pipeline(
    interactions_df: pd.DataFrame | None = None,
    *,
    data_dir: str | Path = DATA_DIR,
    models_dir: str | Path = MODELS_DIR,
    min_interactions: int = DEFAULT_MIN_INTERACTIONS,
    min_unique_users: int = DEFAULT_MIN_UNIQUE_USERS,
) -> dict[str, Any]:
    """Chạy retrain thật trên dữ liệu đã đồng bộ, trả về sự kiện của bản mới.

    Tham số:
    - `interactions_df`: tương tác mới 4 cột `userId/movieId/rating/timestamp`
      (hoặc snake_case). Nếu None, tự đọc từ CSDL hiện hành.
    - `data_dir`, `models_dir`: cho phép truyền thư mục tạm khi kiểm thử.
    """
    data_path = Path(data_dir)
    models_path = Path(models_dir)

    movies_df = pd.read_parquet(data_path / "movies.parquet")
    t1_df = _normalize_ratings_columns(pd.read_parquet(data_path / "ratings_T1.parquet"))
    t2_df = _normalize_ratings_columns(pd.read_parquet(data_path / "ratings_T2.parquet"))
    # Chỉ đọc T3 để đánh giá; tuyệt đối không ghi ra file này.
    t3_df = _normalize_ratings_columns(pd.read_parquet(data_path / "ratings_T3.parquet"))

    if interactions_df is None:
        from backend.db.database import get_session_factory
        from backend.db.export_for_retrain import export_interactions_to_ratings_df

        session = get_session_factory()()
        try:
            interactions_df = export_interactions_to_ratings_df(session)
        finally:
            session.close()

    new_df = _normalize_new_interactions(interactions_df)
    new_df["user_id"] += WEB_USER_ID_OFFSET
    valid_movie_ids = set(movies_df["movie_id"].astype(int).tolist())
    new_df = new_df[new_df["movie_id"].isin(valid_movie_ids)].copy()

    new_interactions_count = int(len(new_df))
    new_unique_users_count = int(new_df["user_id"].nunique()) if not new_df.empty else 0
    if new_interactions_count < int(min_interactions):
        raise ValueError(
            f"Không đủ tương tác hợp lệ để retrain: {new_interactions_count}/{int(min_interactions)}."
        )
    if new_unique_users_count < int(min_unique_users):
        raise ValueError(
            f"Không đủ người dùng mới để retrain: {new_unique_users_count}/{int(min_unique_users)}."
        )

    base_df = pd.concat([t1_df, t2_df], ignore_index=True)
    # Gộp tương tác DB vào cuối; trùng cặp user/phim thì bản mới (DB) thay bản cũ
    train_df = pd.concat([base_df, new_df], ignore_index=True)
    train_df = train_df.drop_duplicates(subset=["user_id", "movie_id"], keep="last")
    train_df = train_df.sort_values(["user_id", "timestamp", "movie_id"]).reset_index(drop=True)

    all_movie_ids = movies_df["movie_id"].astype(int).tolist()
    catalog_size = len(movies_df)

    # 1. Huấn luyện LightGBM Ranker trên 75% đầu, 25% cuối làm nhãn
    hist_part, label_part = _split_internal_train_for_ranker(train_df)
    if label_part.empty:
        raise ValueError("Không đủ dữ liệu để tạo nhãn huấn luyện xếp hạng.")
    ctx_inner = build_feature_context(movies_df, hist_part)
    ranking_train_df, groups = build_ranking_training_dataframe(ctx_inner, label_part)
    candidate_ranker = CineMatchRanker().fit(ranking_train_df, groups=groups)

    # 2. Huấn luyện SVD trên toàn bộ dữ liệu huấn luyện
    candidate_svd = SVDRecommender(
        n_factors=SVD_CONFIG["n_factors"], random_state=SVD_CONFIG["random_state"]
    ).fit(train_df, all_movie_ids=all_movie_ids)
    ctx_candidate = build_feature_context(movies_df, train_df, svd_model=candidate_svd)

    # 3. Tập đáp án T3 và đánh giá ứng viên
    t3_relevant: dict[int, set[int]] = {}
    for row in t3_df.itertuples(index=False):
        if float(row.rating) >= RELEVANT_THRESHOLD:
            t3_relevant.setdefault(int(row.user_id), set()).add(int(row.movie_id))

    cand_metrics = _evaluate_on_t3(ctx_candidate, candidate_ranker, t3_relevant, catalog_size)

    # 4. Đánh giá phiên bản đang dùng trên CÙNG tập T3 và cùng lịch sử huấn luyện
    registry = ModelRegistry(models_path)
    status_before = registry.get_system_status()
    active_before = status_before.get("active_version")
    active_metrics_on_t3: dict[str, float] | None = None
    active_ndcg_same_eval: float | None = None
    if active_before:
        try:
            _, active_svd_model, active_ranker_model = registry.load_active_models()
            ctx_active = build_feature_context(movies_df, train_df, svd_model=active_svd_model)
            active_metrics_on_t3 = _evaluate_on_t3(
                ctx_active, active_ranker_model, t3_relevant, catalog_size
            )
            active_ndcg_same_eval = round(float(active_metrics_on_t3["NDCG@10"]), 4)
        except Exception:  # noqa: BLE001 - không có bản active hợp lệ thì bỏ qua đối sánh
            active_metrics_on_t3 = None
            active_ndcg_same_eval = None

    metrics: dict[str, Any] = {
        "NDCG@10": round(float(cand_metrics["NDCG@10"]), 4),
        "Precision@10": round(float(cand_metrics["P@10"]), 4),
        "Recall@10": round(float(cand_metrics["R@10"]), 4),
        "Hit Rate@10": round(float(cand_metrics["HR@10"]), 4),
        "HR@10": round(float(cand_metrics["HR@10"]), 4),
        "Coverage_pure": round(float(cand_metrics["Coverage"]), 4),
        "eval_set": "T3",
        "NDCG@10_active_on_T3": active_ndcg_same_eval,
    }

    min_ts = datetime.fromtimestamp(int(train_df["timestamp"].min()), tz=timezone.utc).strftime("%Y-%m-%d")
    max_ts = datetime.fromtimestamp(int(train_df["timestamp"].max()), tz=timezone.utc).strftime("%Y-%m-%d")
    data_range: dict[str, Any] = {
        "train_waves": "T1 + T2 + tương tác DB",
        "eval_wave": "T3 (tập kiểm thử cố định)",
        "num_train_ratings_before_new": int(len(base_df)),
        "num_train_ratings": int(len(train_df)),
        "date_span": f"{min_ts} -> {max_ts}",
        "new_interactions_count": new_interactions_count,
        "new_unique_users_count": new_unique_users_count,
        "min_interactions": int(min_interactions),
        "min_unique_users": int(min_unique_users),
    }

    new_version = next_version_name(models_path)
    event = registry.register_version(
        version=new_version,
        svd_model=candidate_svd,
        ranker_model=candidate_ranker,
        metrics=metrics,
        data_range=data_range,
        notes=(
            f"Retrain từ DB: thêm {new_interactions_count} tương tác của "
            f"{new_unique_users_count} người dùng; đánh giá trên T3 cố định."
        ),
        tolerance=0.0,
        prev_ndcg_same_eval=active_ndcg_same_eval,
    )

    # Trả về đúng sự kiện của candidate vừa tạo, kèm metrics đầy đủ
    result = dict(event)
    result["candidate_version"] = new_version
    result["metrics"] = metrics
    result["data_range"] = data_range
    result["new_interactions_count"] = new_interactions_count
    result["new_unique_users_count"] = new_unique_users_count
    result["active_metrics_on_T3"] = (
        {k: round(float(v), 4) for k, v in active_metrics_on_t3.items()} if active_metrics_on_t3 else None
    )
    return result


if __name__ == "__main__":  # pragma: no cover - chạy tay khi cần
    import json

    outcome = run_retrain_pipeline()
    print(json.dumps(outcome, ensure_ascii=False, indent=2))
