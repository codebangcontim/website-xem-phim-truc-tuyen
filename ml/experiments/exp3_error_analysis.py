"""
Thực nghiệm 3 (Task C8): Phân bố lỗi theo nhóm phim / nhóm người dùng & Mức đóng góp đặc trưng.
Phụ trách: Trần Lê Quang Hữu - MSSV: N23DCCN024

Đáp ứng Mục 3.8 & 4.3b Kế hoạch v3.0:
1. Phân bố `NDCG@10` theo nhóm người dùng (ít / vừa / nhiều tương tác lịch sử).
2. Phân bố tỷ lệ bắt trúng (Recall@10) trên nhóm **Phim phổ biến (Head)** vs **Phim ít phổ biến (Long-tail)**
   và theo các **Thể loại phim** lớn.
3. Phân tích 2 loại lỗi đặc trưng Chương 3:
   - Lỗi loại I (Đề xuất sai gu / False Positive): phim trong Top 10 nhưng người dùng chấm thấp (`<= 2.5`).
   - Lỗi loại II (Bỏ sót phim hay / False Negative): phim người dùng chấm cao (`>= 4.0`) ở T3 nhưng nằm ngoài Top 10
     (tách rõ: bỏ sót ngay từ Tầng 1 sinh ứng viên hay bị rớt ở Tầng 2 xếp hạng).
4. Xuất biểu đồ **Feature Importance** của LightGBM Ranker để nối trực tiếp sang phần Giải thích đề xuất.

Đầu ra:
- `ml/reports/c8_error_analysis.md`
- `ml/reports/c8_error_and_feature_importance.png`
"""

from __future__ import annotations

import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from ml.build_ranking_data import (
    build_feature_context,
    compute_features_for_user_candidates,
    generate_candidates_for_user,
)
from ml.config import (
    DATA_DIR,
    DISLIKE_THRESHOLD,
    MAX_CANDIDATES_PER_USER,
    MODELS_DIR,
    RELEVANT_THRESHOLD,
    REPORTS_DIR,
    TOP_K,
)
from ml.metrics import ndcg_at_k
from ml.ranker import CineMatchRanker


def run_experiment_3() -> dict[str, pd.DataFrame]:
    movies_df = pd.read_parquet(DATA_DIR / "movies.parquet")
    t1_df = pd.read_parquet(DATA_DIR / "ratings_T1.parquet")
    t2_df = pd.read_parquet(DATA_DIR / "ratings_T2.parquet")
    t3_df = pd.read_parquet(DATA_DIR / "ratings_T3.parquet")

    t12_df = pd.concat([t1_df, t2_df], ignore_index=True)
    ctx = build_feature_context(movies_df, t12_df)
    ranker = CineMatchRanker.load(MODELS_DIR / "ranker_v1.txt")

    # Phân nhóm phim Head (Top 20% lượt đánh giá nhiều nhất) vs Long-tail (80% còn lại)
    item_counts = t12_df.groupby("movie_id")["rating"].count()
    head_cutoff = float(item_counts.quantile(0.80)) if not item_counts.empty else 20.0
    head_movies = set(item_counts[item_counts >= head_cutoff].index.astype(int).tolist())

    # Lập chỉ mục đánh giá ở T3
    t3_by_user: dict[int, dict[int, float]] = {}
    for row in t3_df.itertuples(index=False):
        t3_by_user.setdefault(int(row.user_id), {})[int(row.movie_id)] = float(row.rating)

    user_rows = []
    genre_hits: dict[str, int] = {}
    genre_totals: dict[str, int] = {}
    head_hits, head_total = 0, 0
    tail_hits, tail_total = 0, 0

    total_top10_slots = 0
    low_rated_in_top10 = 0
    total_liked_t3 = 0
    liked_missed_tier1 = 0
    liked_missed_tier2 = 0
    liked_hit_top10 = 0

    for uid, t3_map in sorted(t3_by_user.items()):
        rel_set = {m for m, r in t3_map.items() if r >= RELEVANT_THRESHOLD}
        dislike_set = {m for m, r in t3_map.items() if r <= DISLIKE_THRESHOLD}
        if not rel_set:
            continue

        hist_len = len(ctx.user_seen.get(uid, set()))
        cands = generate_candidates_for_user(ctx, uid, max_candidates=MAX_CANDIDATES_PER_USER)
        cand_set = set(cands)
        feat_df = compute_features_for_user_candidates(ctx, uid, cands)
        scores = ranker.predict_scores(feat_df)
        mids = feat_df["movie_id"].to_numpy(dtype=int)
        top10 = mids[np.argsort(scores)[::-1][:TOP_K]].tolist()
        top10_set = set(top10)

        u_ndcg = ndcg_at_k(top10, rel_set, k=TOP_K)
        if hist_len <= 20:
            activity_bucket = "1. Ít dữ liệu (<= 20 phim)"
        elif hist_len <= 60:
            activity_bucket = "2. Trung bình (21-60 phim)"
        else:
            activity_bucket = "3. Nhiều dữ liệu (> 60 phim)"

        user_rows.append({"user_id": uid, "hist_len": hist_len, "bucket": activity_bucket, "NDCG@10": u_ndcg})

        # Đếm loại lỗi False Positive & False Negative
        total_top10_slots += len(top10)
        low_rated_in_top10 += len(top10_set & dislike_set)

        for liked_m in rel_set:
            total_liked_t3 += 1
            is_hit = liked_m in top10_set
            if is_hit:
                liked_hit_top10 += 1
            elif liked_m not in cand_set:
                liked_missed_tier1 += 1
            else:
                liked_missed_tier2 += 1

            if liked_m in head_movies:
                head_total += 1
                head_hits += int(is_hit)
            else:
                tail_total += 1
                tail_hits += int(is_hit)

            for g in ctx.movie_genres.get(liked_m, set()):
                genre_totals[g] = genre_totals.get(g, 0) + 1
                genre_hits[g] = genre_hits.get(g, 0) + int(is_hit)

    user_err_df = pd.DataFrame(user_rows)
    by_user_bucket = (
        user_err_df.groupby("bucket")
        .agg(So_nguoi_dung=("user_id", "count"), NDCG_at_10=("NDCG@10", "mean"))
        .reset_index()
    )
    by_user_bucket["NDCG_at_10"] = by_user_bucket["NDCG_at_10"].round(4)

    by_popularity = pd.DataFrame(
        [
            {
                "Nhóm phim": f"Phim phổ biến - Head (Top 20%, >= {int(head_cutoff)} lượt chấm)",
                "Số lượt thích ở T3": head_total,
                "Số lượt bắt trúng Top 10": head_hits,
                "Tỷ lệ bắt trúng (Recall)": round(head_hits / max(1, head_total), 4),
            },
            {
                "Nhóm phim": "Phim đuôi dài - Long-tail (80% kho phim ít lượt chấm)",
                "Số lượt thích ở T3": tail_total,
                "Số lượt bắt trúng Top 10": tail_hits,
                "Tỷ lệ bắt trúng (Recall)": round(tail_hits / max(1, tail_total), 4),
            },
        ]
    )

    genre_rows = []
    for g, tot in sorted(genre_totals.items(), key=lambda kv: kv[1], reverse=True)[:10]:
        hits = genre_hits.get(g, 0)
        genre_rows.append(
            {
                "Thể loại": g,
                "Số lượt thích ở T3": tot,
                "Trúng trong Top 10": hits,
                "Recall@10 theo thể loại": round(hits / max(1, tot), 4),
            }
        )
    by_genre_df = pd.DataFrame(genre_rows)

    error_types_df = pd.DataFrame(
        [
            {
                "Loại kết quả / lỗi": "Đề xuất trúng phim người dùng chấm cao (>= 4.0)",
                "Số lượng": liked_hit_top10,
                "Tỷ lệ": f"{liked_hit_top10 / max(1, total_liked_t3) * 100:.2f}% (trên tổng phim thích ở T3)",
            },
            {
                "Loại kết quả / lỗi": "Bỏ sót ở Tầng 1 (chưa lọt vào 100 ứng viên TF-IDF U SVD)",
                "Số lượng": liked_missed_tier1,
                "Tỷ lệ": f"{liked_missed_tier1 / max(1, total_liked_t3) * 100:.2f}% (trên tổng phim thích ở T3)",
            },
            {
                "Loại kết quả / lỗi": "Bỏ sót ở Tầng 2 (có trong 100 ứng viên nhưng ngoài Top 10 Ranker)",
                "Số lượng": liked_missed_tier2,
                "Tỷ lệ": f"{liked_missed_tier2 / max(1, total_liked_t3) * 100:.2f}% (trên tổng phim thích ở T3)",
            },
            {
                "Loại kết quả / lỗi": "Đề xuất nhầm phim bị người dùng chấm thấp (<= 2.5)",
                "Số lượng": low_rated_in_top10,
                "Tỷ lệ": f"{low_rated_in_top10 / max(1, total_top10_slots) * 100:.2f}% (trên tổng vị trí Top 10 đã hiển thị)",
            },
        ]
    )

    feat_imp = ranker.feature_importances()
    feat_imp_df = (
        pd.DataFrame([{"Đặc trưng": k, "Tỷ trọng Gain (%)": round(v * 100.0, 2)} for k, v in feat_imp.items()])
        .sort_values("Tỷ trọng Gain (%)", ascending=False)
        .reset_index(drop=True)
    )

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    md_path = REPORTS_DIR / "c8_error_analysis.md"
    fig_path = REPORTS_DIR / "c8_error_and_feature_importance.png"

    md_text = (
        "# Báo cáo Thực nghiệm 3 (Task C8) – Phân bố lỗi & Mức độ quan trọng đặc trưng\n\n"
        "- **Người thực hiện:** Trần Lê Quang Hữu (`N23DCCN024`) – Chủ trì Trụ cột 2\n\n"
        "## 1. Phân bố NDCG@10 theo mức độ dày lịch sử người dùng\n\n"
        + by_user_bucket.to_markdown(index=False)
        + "\n\n## 2. Phân bố khả năng phát hiện trên Phim phổ biến (Head) vs Phim đuôi dài (Long-tail)\n\n"
        + by_popularity.to_markdown(index=False)
        + "\n\n## 3. Phân bố theo 10 thể loại phổ biến nhất\n\n"
        + by_genre_df.to_markdown(index=False)
        + "\n\n## 4. Phân tích chi tiết các loại lỗi (Chương 3)\n\n"
        + error_types_df.to_markdown(index=False)
        + "\n\n## 5. Mức độ quan trọng của 8 đặc trưng trong LightGBM Ranker (Feature Importance)\n\n"
        + feat_imp_df.to_markdown(index=False)
        + "\n"
    )
    md_path.write_text(md_text, encoding="utf-8")

    # Xuất JSON phân bố lỗi C8 phục vụ system_report.json & Trang Hệ thống (Task C9)
    error_json = {
        "head_rating_cutoff": int(head_cutoff),
        "total_eval_users": int(len(user_err_df)),
        "total_liked_t3": int(total_liked_t3),
        "false_positive_count": int(low_rated_in_top10),
        "false_positive_rate_pct": round(low_rated_in_top10 / max(1, total_top10_slots) * 100.0, 2),
        "by_user_activity": [
            {
                "bucket": str(r["bucket"]),
                "num_users": int(r["So_nguoi_dung"]),
                "ndcg_at_10": float(r["NDCG_at_10"]),
            }
            for _, r in by_user_bucket.iterrows()
        ],
        "by_popularity": [
            {
                "group": str(r["Nhóm phim"]),
                "short_label": "Phim phổ biến (Head)" if i == 0 else "Phim đuôi dài (Long-tail)",
                "liked_count": int(r["Số lượt thích ở T3"]),
                "hit_count": int(r["Số lượt bắt trúng Top 10"]),
                "recall_at_10": float(r["Tỷ lệ bắt trúng (Recall)"]),
            }
            for i, (_, r) in enumerate(by_popularity.iterrows())
        ],
        "by_genre": [
            {
                "genre": str(r["Thể loại"]),
                "liked_count": int(r["Số lượt thích ở T3"]),
                "hit_count": int(r["Trúng trong Top 10"]),
                "recall_at_10": float(r["Recall@10 theo thể loại"]),
                "recall_pct": round(float(r["Recall@10 theo thể loại"]) * 100.0, 2),
            }
            for _, r in by_genre_df.iterrows()
        ],
        "error_types": [
            {
                "category": str(r["Loại kết quả / lỗi"]),
                "count": int(r["Số lượng"]),
                "rate_text": str(r["Tỷ lệ"]),
            }
            for _, r in error_types_df.iterrows()
        ],
        "feature_importance": [
            {
                "feature": str(r["Đặc trưng"]),
                "gain_pct": float(r["Tỷ trọng Gain (%)"]),
            }
            for _, r in feat_imp_df.iterrows()
        ],
    }
    with open(MODELS_DIR / "error_analysis_summary.json", "w", encoding="utf-8") as f:
        json.dump(error_json, f, ensure_ascii=False, indent=2)

    # Vẽ hình 2 panel: Phân bố NDCG theo nhóm người dùng & Feature Importance
    fig, axes = plt.subplots(1, 2, figsize=(13, 5.0))
    axes[0].bar(by_user_bucket["bucket"], by_user_bucket["NDCG_at_10"], color=["#7baaf7", "#4285f4", "#174ea6"])
    axes[0].set_title("Phân bố NDCG@10 theo mức độ tương tác người dùng")
    axes[0].set_ylabel("NDCG@10")
    axes[0].grid(axis="y", linestyle="--", alpha=0.4)
    for idx, val in enumerate(by_user_bucket["NDCG_at_10"]):
        axes[0].annotate(f"{val:.4f}", (idx, val), textcoords="offset points", xytext=(0, 6), ha="center")

    axes[1].barh(
        feat_imp_df["Đặc trưng"].iloc[::-1],
        feat_imp_df["Tỷ trọng Gain (%)"].iloc[::-1],
        color="#0f9d58",
    )
    axes[1].set_title("Mức đóng góp đặc trưng LightGBM (Information Gain %)")
    axes[1].set_xlabel("Tỷ trọng đóng góp (%)")
    axes[1].grid(axis="x", linestyle="--", alpha=0.4)

    plt.suptitle("CineMatch - Phân tích phân bố lỗi & Đặc trưng Học máy (Trần Lê Quang Hữu - N23DCCN024)")
    plt.tight_layout()
    plt.savefig(fig_path, dpi=160)
    plt.close(fig)

    print(f"[C8] Đã lưu phân tích lỗi tại {md_path} và biểu đồ tại {fig_path}")
    return {
        "by_user_bucket": by_user_bucket,
        "by_popularity": by_popularity,
        "by_genre": by_genre_df,
        "error_types": error_types_df,
        "feature_importance": feat_imp_df,
    }


if __name__ == "__main__":
    run_experiment_3()
