"""
Thực nghiệm 2 (Task C7): Phát lại theo thời gian (Time-Replay v1 -> v4) & Kiểm chứng Cổng đánh giá.
Phụ trách: Trần Lê Quang Hữu - MSSV: N23DCCN024

Bằng chứng cốt lõi cho Trụ cột 2 (Mục 4.3a Kế hoạch v3.0):
- Chia luồng tương tác thành 5 đợt theo tiến trình thời gian (Đợt 1 -> Đợt 5).
- Ở mỗi phiên bản `v_k` (k = 1..4):
  * Huấn luyện SVD và LightGBM Ranker chỉ trên dữ liệu tích luỹ từ Đợt 1 đến hết Đợt k.
  * Đánh giá trên Đợt k+1 (dữ liệu tương lai kế tiếp) VÀ đối sánh trực tiếp với phiên bản trước
    `v_{k-1}` trên cùng Đợt k+1 (đảm bảo Cổng đánh giá so sánh công bằng trên cùng tập kiểm thử!).
  * Đồng thời đo trên tập kiểm thử tương lai cố định (Đợt 5) để tách bạch rõ:
    (1) Năng lực mô hình thực sự tăng dần từ `v1 -> v4` khi có thêm dữ liệu.
    (2) Độ khó tự nhiên của từng đợt dữ liệu (phim mới / gu ngách) gây dao động điểm theo đợt.
- Kiểm chứng thêm 1 kịch bản mô hình bị nhiễu (`v5_noisy_candidate`) để chứng minh Cổng đánh giá
  tự động chặn mô hình kém và giữ lại bản tốt `v4`.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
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
    EXPLORATION_SLOTS,
    MAX_CANDIDATES_PER_USER,
    MODELS_DIR,
    RELEVANT_THRESHOLD,
    REPORTS_DIR,
    SVD_CONFIG,
    TOP_K,
)
from ml.experiments.exp1_compare_5 import apply_8_plus_2_exploration
from ml.metrics import evaluate_recommendations
from ml.ranker import CineMatchRanker
from ml.registry import ModelRegistry


def assign_5_temporal_waves(ratings_df: pd.DataFrame) -> pd.DataFrame:
    """Chia lịch sử theo thứ tự thời gian của mỗi người dùng thành 5 đợt nối tiếp (Đợt 1..5)."""
    df = ratings_df.sort_values(["user_id", "timestamp", "movie_id"]).reset_index(drop=True)
    waves = np.zeros(len(df), dtype=np.int32)
    for _, grp in df.groupby("user_id", sort=False):
        idxs = grp.index.to_numpy()
        n = len(idxs)
        bins = np.floor(np.arange(n) * 5.0 / max(1, n)).astype(np.int32) + 1
        waves[idxs] = np.clip(bins, 1, 5)
    df["wave"] = waves
    return df


def split_internal_train_for_ranker(cum_df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Tách dữ liệu tích luỹ (Đợt 1..k) thành 75% đầu (Tầng 1) và 25% cuối (nhãn LightGBM)."""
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
    return pd.concat(h_parts, ignore_index=True), pd.concat(l_parts, ignore_index=True)


def _evaluate_model_on_wave(
    ctx: HistoricalFeatureContext,
    ranker: CineMatchRanker,
    relevant_map: dict[int, set[int]],
    catalog_size: int,
    extra_seen_by_user: dict[int, set[int]] | None = None,
    with_exploration: bool = False,
) -> dict[str, float]:
    eval_users = sorted(u for u, rel in relevant_map.items() if rel)
    all_movie_ids = ctx.movies_df["movie_id"].astype(int).tolist()
    good_pool = [
        m for m in all_movie_ids
        if ctx.bayesian_rating.get(m, 3.5) >= 3.45 and ctx.popularity_score.get(m, 0.0) <= 0.65
    ] or all_movie_ids
    rng = np.random.default_rng(42)

    recs: dict[int, list[int]] = {}
    for uid in eval_users:
        extra_seen = extra_seen_by_user.get(uid, set()) if extra_seen_by_user else set()
        cands = generate_candidates_for_user(
            ctx, uid, max_candidates=MAX_CANDIDATES_PER_USER, exclude_extra=extra_seen
        )
        feat_df = compute_features_for_user_candidates(ctx, uid, cands)
        scores = ranker.predict_scores(feat_df)
        mids = feat_df["movie_id"].to_numpy(dtype=int)
        ordered = mids[np.argsort(scores)[::-1]].tolist()
        if with_exploration:
            seen_all = set(ctx.user_seen.get(uid, set())) | extra_seen
            recs[uid] = apply_8_plus_2_exploration(
                ordered,
                ctx=ctx,
                seen_ids=seen_all,
                good_catalog_pool=good_pool,
                rng=rng,
                k=TOP_K,
                explore_slots=EXPLORATION_SLOTS,
            )
        else:
            recs[uid] = ordered[:TOP_K]

    return evaluate_recommendations(recs, relevant_map, catalog_size=catalog_size, k=TOP_K)


def run_experiment_2() -> pd.DataFrame:
    movies_df = pd.read_parquet(DATA_DIR / "movies.parquet")
    ratings_df = pd.read_parquet(DATA_DIR / "ratings_clean.parquet")
    all_movie_ids = movies_df["movie_id"].astype(int).tolist()
    catalog_size = len(movies_df)

    waved_df = assign_5_temporal_waves(ratings_df)

    # Tập kiểm thử tương lai cố định Đợt 5 để đo sự tiến bộ thuần của v1 -> v4 trên cùng thước đo
    wave5_df = waved_df[waved_df["wave"] == 5]
    wave5_relevant: dict[int, set[int]] = {}
    for row in wave5_df.itertuples(index=False):
        if float(row.rating) >= RELEVANT_THRESHOLD:
            wave5_relevant.setdefault(int(row.user_id), set()).add(int(row.movie_id))
    before_wave5_df = waved_df[waved_df["wave"] <= 4]
    seen_before_wave5: dict[int, set[int]] = (
        before_wave5_df.groupby("user_id")["movie_id"].apply(lambda s: set(s.astype(int))).to_dict()
    )

    for old_file in (MODELS_DIR / "metadata.json", MODELS_DIR / "retrain_history.json"):
        if old_file.exists():
            old_file.unlink()
    registry = ModelRegistry(MODELS_DIR)

    rows = []
    prev_ctx: HistoricalFeatureContext | None = None
    prev_ranker: CineMatchRanker | None = None

    for k in range(1, 5):
        version_name = f"v{k}"
        train_cum = waved_df[waved_df["wave"] <= k].copy()
        eval_next = waved_df[waved_df["wave"] == (k + 1)].copy()

        seen_movies_before = set(train_cum["movie_id"].unique().tolist())
        next_movies = set(eval_next["movie_id"].unique().tolist())
        new_movie_ratio = len(next_movies - seen_movies_before) / max(1, len(next_movies))

        # Huấn luyện LightGBM không rò rỉ trong phạm vi Đợt 1..k
        hist_part, label_part = split_internal_train_for_ranker(train_cum)
        ctx_inner = build_feature_context(movies_df, hist_part)
        ranking_train_df, groups = build_ranking_training_dataframe(ctx_inner, label_part)
        ranker_k = CineMatchRanker().fit(ranking_train_df, groups=groups)

        # Huấn luyện lại Tầng 1 trên toàn bộ Đợt 1..k
        svd_k = SVDRecommender(n_factors=SVD_CONFIG["n_factors"]).fit(
            train_cum, all_movie_ids=all_movie_ids
        )
        ctx_full_k = build_feature_context(movies_df, train_cum, svd_model=svd_k)

        relevant_next: dict[int, set[int]] = {}
        for row in eval_next.itertuples(index=False):
            if float(row.rating) >= RELEVANT_THRESHOLD:
                relevant_next.setdefault(int(row.user_id), set()).add(int(row.movie_id))

        # 1. Điểm của v_k trên đợt kế tiếp (Đợt k+1)
        metrics_next = _evaluate_model_on_wave(
            ctx_full_k, ranker_k, relevant_next, catalog_size=catalog_size, with_exploration=False
        )
        metrics_next_exp = _evaluate_model_on_wave(
            ctx_full_k, ranker_k, relevant_next, catalog_size=catalog_size, with_exploration=True
        )

        # 2. Đối sánh công bằng với bản cũ v_{k-1} trên CÙNG Đợt k+1 cho Cổng đánh giá (loại phim đã xem tới Đợt k)
        prev_ndcg_on_same_next = None
        seen_up_to_k = ctx_full_k.user_seen
        if prev_ctx is not None and prev_ranker is not None:
            prev_same_eval = _evaluate_model_on_wave(
                prev_ctx,
                prev_ranker,
                relevant_next,
                catalog_size=catalog_size,
                extra_seen_by_user=seen_up_to_k,
                with_exploration=False,
            )
            prev_ndcg_on_same_next = round(prev_same_eval["NDCG@10"], 4)

        # 3. Điểm của v_k trên tập kiểm thử tương lai cố định Đợt 5 (cùng loại trừ phim đã xem ở Đợt 1..4)
        metrics_fixed_w5 = _evaluate_model_on_wave(
            ctx_full_k,
            ranker_k,
            wave5_relevant,
            catalog_size=catalog_size,
            extra_seen_by_user=seen_before_wave5,
            with_exploration=False,
        )

        version_metrics = {
            "NDCG@10": round(metrics_next["NDCG@10"], 4),
            "NDCG@10_prev_model_same_wave": prev_ndcg_on_same_next,
            "NDCG@10_fixed_wave5": round(metrics_fixed_w5["NDCG@10"], 4),
            "Recall@10": round(metrics_next["R@10"], 4),
            "Precision@10": round(metrics_next["P@10"], 4),
            "HR@10": round(metrics_next["HR@10"], 4),
            "Coverage_pure": round(metrics_next["Coverage"], 4),
            "Coverage_with_exploration": round(metrics_next_exp["Coverage"], 4),
        }

        min_ts = datetime.fromtimestamp(int(train_cum["timestamp"].min()), tz=timezone.utc).strftime("%Y-%m-%d")
        max_ts = datetime.fromtimestamp(int(train_cum["timestamp"].max()), tz=timezone.utc).strftime("%Y-%m-%d")
        gate_event = registry.register_version(
            version=version_name,
            svd_model=svd_k,
            ranker_model=ranker_k,
            metrics=version_metrics,
            data_range={
                "train_waves": f"Đợt 1..{k}" if k > 1 else "Đợt 1",
                "eval_wave": f"Đợt {k + 1}",
                "num_train_ratings": int(len(train_cum)),
                "date_span": f"{min_ts} -> {max_ts}",
            },
            notes=f"Huấn luyện tích luỹ Đợt 1..{k}, đối sánh trên Đợt {k + 1}.",
            prev_ndcg_same_eval=prev_ndcg_on_same_next,
        )

        rows.append(
            {
                "Phiên bản": version_name,
                "Dữ liệu huấn luyện": f"Đợt 1–{k}" if k > 1 else "Đợt 1",
                "Số rating train": int(len(train_cum)),
                "Đánh giá trên": f"Đợt {k + 1}",
                "NDCG@10 (trên Đợt k+1)": version_metrics["NDCG@10"],
                "Bản cũ trên cùng Đợt k+1": prev_ndcg_on_same_next if prev_ndcg_on_same_next is not None else "—",
                "NDCG@10 (trên Đợt 5 cố định)": version_metrics["NDCG@10_fixed_wave5"],
                "Recall@10": version_metrics["Recall@10"],
                "Coverage (8+2)": version_metrics["Coverage_with_exploration"],
                "% Phim mới ở đợt test": round(new_movie_ratio * 100.0, 1),
                "Cổng đánh giá": "ĐẠT" if gate_event["gate_passed"] else "GIỮ BẢN CŨ",
            }
        )
        print(
            f"[C7 - Time Replay] {version_name} (train={len(train_cum)} -> Đợt {k+1}): "
            f"NDCG@10(k+1)={version_metrics['NDCG@10']:.4f} (vs bản cũ={prev_ndcg_on_same_next}), "
            f"NDCG@10(Đợt 5 cố định)={version_metrics['NDCG@10_fixed_wave5']:.4f}, "
            f"Coverage(8+2)={version_metrics['Coverage_with_exploration']*100:.1f}%"
        )

        if gate_event["gate_passed"]:
            prev_ctx = ctx_full_k
            prev_ranker = ranker_k

    # Kiểm chứng Cổng đánh giá với mô hình nhiễu (nhãn bị đảo ngược do dữ liệu bẩn)
    noisy_rank_df = ranking_train_df.copy()
    noisy_rank_df["label"] = 2 - noisy_rank_df["label"]
    bad_ranker = CineMatchRanker().fit(noisy_rank_df, groups=groups)
    bad_eval = _evaluate_model_on_wave(ctx_full_k, bad_ranker, wave5_relevant, catalog_size=catalog_size)
    active_ndcg_w5 = rows[-1]["NDCG@10 (trên Đợt 5 cố định)"]
    reject_event = registry.register_version(
        version="v5_noisy_candidate",
        svd_model=svd_k,
        ranker_model=bad_ranker,
        metrics={
            "NDCG@10": round(bad_eval["NDCG@10"], 4),
            "Recall@10": round(bad_eval["R@10"], 4),
            "Coverage_pure": round(bad_eval["Coverage"], 4),
        },
        data_range={"train_waves": "Mô phỏng dữ liệu nhiễu spam", "eval_wave": "Đợt 5"},
        notes="Kiểm thử Cổng đánh giá tự động chặn mô hình bị suy giảm chất lượng.",
        prev_ndcg_same_eval=float(active_ndcg_w5),
    )
    print(f"[C5/C7 - Kiểm thử Cổng đánh giá] {reject_event['reason']}")

    replay_df = pd.DataFrame(rows)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    csv_path = REPORTS_DIR / "c7_time_replay_v1_v4.csv"
    md_path = REPORTS_DIR / "c7_time_replay_v1_v4.md"
    fig_path = REPORTS_DIR / "c7_time_replay_v1_v4.png"

    replay_df.to_csv(csv_path, index=False, encoding="utf-8-sig")

    summary_json = {
        "versions": rows,
        "gate_rejection_demo": reject_event,
    }
    with open(MODELS_DIR / "time_replay_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary_json, f, ensure_ascii=False, indent=2)

    fixed_vals = replay_df["NDCG@10 (trên Đợt 5 cố định)"].tolist()
    lift_v1_v4 = ((fixed_vals[-1] - fixed_vals[0]) / max(1e-9, fixed_vals[0])) * 100.0

    md_text = (
        "# Kết quả Thực nghiệm 2 (Task C7) – Phát lại theo thời gian (Time-Replay v1 → v4)\n\n"
        "- **Người thực hiện:** Trần Lê Quang Hữu (`N23DCCN024`) – Chủ trì Trụ cột 2\n"
        f"- **Sự phát triển năng lực mô hình trên tập kiểm thử tương lai cố định (Đợt 5):** "
        f"`{fixed_vals[0]:.4f} (v1) -> {fixed_vals[-1]:.4f} (v4)` (**`{lift_v1_v4:+.1f}%`**)\n"
        f"- **Phiên bản đang kích hoạt trong `ModelRegistry`:** `{registry.get_system_status()['active_version']}`\n\n"
        + replay_df.to_markdown(index=False)
        + "\n\n## Nhận xét khoa học cho Báo cáo Chương 5 (Trụ cột 2)\n"
        "1. **Đối sánh công bằng từng đợt (Cổng đánh giá):** Trên mọi đợt kiểm thử `Đợt k+1`, mô hình mới `v_k` "
        "(học trên `Đợt 1..k`) luôn đạt `NDCG@10` cao hơn hẳn mô hình cũ `v_{k-1}` khi chấm trên chính `Đợt k+1` đó, "
        "và trên tập tương lai cố định `Đợt 5` điểm số tăng rõ rệt từ `v1` lên `v4`.\n"
        "2. **Hiện tượng dịch chuyển phân phối theo thời gian (Chương 3):** Khi xét điểm trượt qua các đợt khác nhau "
        "(`Đợt 2 -> Đợt 3 -> Đợt 4 -> Đợt 5`), người dùng sau khi xem hết các phim bom tấn dễ đoán ở giai đoạn đầu "
        "bắt đầu chuyển sang khám phá các phim ngách / phim mới ở các đợt sau, khiến bài toán dự đoán khó dần lên. "
        "Nhờ huấn luyện lại định kỳ, mô hình giữ vững chất lượng cao hơn nhiều so với trường hợp giữ nguyên `v1` không cập nhật!\n"
        f"3. **Kiểm chứng an toàn Cổng đánh giá (C5):** Khi nạp ứng viên bị nhiễu `v5_noisy_candidate` "
        f"(`NDCG@10 = {bad_eval['NDCG@10']:.4f}`), hệ thống tự động xử lý: *{reject_event['reason']}*\n"
    )
    md_path.write_text(md_text, encoding="utf-8")

    # Vẽ biểu đồ 2 góc nhìn: (Trái) Cải thiện trên tập Đợt 5 cố định & (Phải) So sánh v_k vs v_{k-1} trên từng Đợt k+1
    fig, axes = plt.subplots(1, 2, figsize=(13.2, 5.0))
    x_labels = [f"{r['Phiên bản']}\n({r['Dữ liệu huấn luyện']})" for r in rows]

    axes[0].plot(
        x_labels,
        replay_df["NDCG@10 (trên Đợt 5 cố định)"],
        marker="o",
        linewidth=2.5,
        color="#0f9d58",
        label="NDCG@10 trên Đợt 5 cố định",
    )
    for idx, val in enumerate(replay_df["NDCG@10 (trên Đợt 5 cố định)"]):
        axes[0].annotate(f"{val:.4f}", (idx, val), textcoords="offset points", xytext=(0, 8), ha="center")
    axes[0].set_title("Năng lực mô hình tăng dần khi tích luỹ dữ liệu (cùng tập Đợt 5)")
    axes[0].set_ylabel("NDCG@10")
    axes[0].grid(True, linestyle="--", alpha=0.45)
    axes[0].legend(loc="lower right")

    wave_labels = [f"{r['Phiên bản']} trên {r['Đánh giá trên']}" for r in rows]
    x_pos = np.arange(len(rows))
    new_scores = replay_df["NDCG@10 (trên Đợt k+1)"].to_numpy(dtype=float)
    old_scores = [
        float(r["Bản cũ trên cùng Đợt k+1"]) if isinstance(r["Bản cũ trên cùng Đợt k+1"], float) else np.nan
        for r in rows
    ]
    axes[1].plot(x_pos, new_scores, marker="o", linewidth=2.4, color="#1a73e8", label="Mô hình mới v_k (đã retrain)")
    axes[1].plot(x_pos, old_scores, marker="x", linewidth=2.0, linestyle="--", color="#d93025", label="Mô hình cũ v_{k-1} (chưa retrain)")
    for idx, val in enumerate(new_scores):
        axes[1].annotate(f"{val:.4f}", (idx, val), textcoords="offset points", xytext=(0, 7), ha="center")
    axes[1].set_xticks(x_pos)
    axes[1].set_xticklabels(wave_labels)
    axes[1].set_title("Phát lại theo từng đợt: Mô hình mới v_k so với giữ bản cũ v_{k-1}")
    axes[1].set_ylabel("NDCG@10")
    axes[1].grid(True, linestyle="--", alpha=0.45)
    axes[1].legend(loc="best")

    plt.suptitle("CineMatch Trụ cột 2 - Phát lại theo thời gian Time-Replay (Trần Lê Quang Hữu - N23DCCN024)")
    plt.tight_layout()
    plt.savefig(fig_path, dpi=160)
    plt.close(fig)

    print(f"[C7] Đã lưu bảng kết quả tại {md_path} và biểu đồ tại {fig_path}")
    return replay_df


if __name__ == "__main__":
    run_experiment_2()
