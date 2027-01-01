"""
Thực nghiệm 1 (Task C6): Bảng so sánh 5 phương pháp trên tập kiểm thử tương lai T3.
Phụ trách: Trần Lê Quang Hữu - MSSV: N23DCCN024

So sánh công bằng trên cùng tập kiểm thử T3 (Bước 4 của quy trình T1 -> T2 -> T3):
- 0. Phim phổ biến (điểm trung bình hiệu chỉnh Bayesian - không cá nhân hoá)
- 1. Chỉ lọc theo nội dung (TF-IDF + Cosine)
- 2. Hybrid trọng số cố định (alpha * content + (1 - alpha) * collab, chọn alpha trên T2)
- 3a. Hybrid + Cây quyết định (thuật toán Chương 2)
- 3b. Hybrid + SVM có StandardScaler (thuật toán Chương 2)
- 4. Hybrid + LightGBM Ranker (phương pháp đề xuất)
- 4+. Hybrid + LightGBM + Khám phá (8 khai thác + 2 khám phá)

Đầu ra:
- `ml/reports/c6_table_5_methods.csv`
- `ml/reports/c6_table_5_methods.md`
- `ml/reports/c6_compare_5_methods.png`
"""

from __future__ import annotations

import json
import pickle
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from ml.build_ranking_data import (
    HistoricalFeatureContext,
    build_feature_context,
    compute_features_for_user_candidates,
    generate_candidates_for_user,
)
from ml.config import (
    DATA_DIR,
    EXPLORATION_SLOTS,
    FEATURE_COLS,
    MAX_CANDIDATES_PER_USER,
    MODELS_DIR,
    RELEVANT_THRESHOLD,
    REPORTS_DIR,
    TARGET_GOALS,
    TOP_K,
)
from ml.metrics import evaluate_recommendations, ndcg_at_k
from ml.ranker import CineMatchRanker


def _normalize_minmax(arr: np.ndarray) -> np.ndarray:
    finite = np.isfinite(arr)
    if not np.any(finite):
        return np.zeros_like(arr, dtype=np.float32)
    vmin = float(np.min(arr[finite]))
    vmax = float(np.max(arr[finite]))
    out = np.zeros_like(arr, dtype=np.float32)
    if vmax - vmin < 1e-8:
        out[finite] = 0.5
    else:
        out[finite] = (arr[finite] - vmin) / (vmax - vmin)
    return out


def select_best_alpha_on_t2(
    ctx_t1: HistoricalFeatureContext,
    t2_df: pd.DataFrame,
) -> float:
    """Chọn trọng số alpha tối ưu cho Hybrid cố định trên tập validation T2 (không chạm vào T3)."""
    t2_rel: dict[int, set[int]] = {}
    for row in t2_df.itertuples(index=False):
        if float(row.rating) >= RELEVANT_THRESHOLD:
            t2_rel.setdefault(int(row.user_id), set()).add(int(row.movie_id))

    eval_users = [u for u, items in t2_rel.items() if items][:250]
    user_feat_cache: dict[int, tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
    for uid in eval_users:
        cands = generate_candidates_for_user(ctx_t1, uid, max_candidates=MAX_CANDIDATES_PER_USER)
        if not cands:
            continue
        fdf = compute_features_for_user_candidates(ctx_t1, uid, cands)
        c_norm = _normalize_minmax(fdf["content_score"].to_numpy(dtype=np.float32))
        s_norm = _normalize_minmax(fdf["collab_score"].to_numpy(dtype=np.float32))
        user_feat_cache[uid] = (fdf["movie_id"].to_numpy(dtype=int), c_norm, s_norm)

    best_alpha = 0.4
    best_ndcg = -1.0
    for alpha in np.linspace(0.0, 1.0, 11):
        scores = []
        for uid, (mids, c_norm, s_norm) in user_feat_cache.items():
            blended = alpha * c_norm + (1.0 - alpha) * s_norm
            order = np.argsort(blended)[::-1][:TOP_K]
            scores.append(ndcg_at_k(mids[order].tolist(), t2_rel[uid], k=TOP_K))
        mean_ndcg = float(np.mean(scores)) if scores else 0.0
        if mean_ndcg > best_ndcg:
            best_ndcg = mean_ndcg
            best_alpha = float(round(alpha, 2))
    return best_alpha


def apply_8_plus_2_exploration(
    ranked_ids: list[int],
    ctx: HistoricalFeatureContext,
    seen_ids: set[int],
    good_catalog_pool: list[int],
    rng: np.random.Generator,
    k: int = TOP_K,
    explore_slots: int = EXPLORATION_SLOTS,
) -> list[int]:
    """
    Cơ chế 8 khai thác + 2 khám phá (Mục 3.4 Kế hoạch v3.0):
    - 8 phim đứng đầu theo điểm LightGBM Ranker.
    - 1 phim khám phá có liên quan (từ hạng 9..35 của Ranker nhưng khác thể loại chính của Top 8).
    - 1 phim khám phá ngẫu nhiên trong nhóm phim chất lượng tốt (Bayesian rating cao) chưa xem.
    """
    exploit_count = max(1, k - explore_slots)
    top_exploit = list(ranked_ids[:exploit_count])
    chosen = set(top_exploit)

    covered_genres: set[str] = set()
    for mid in top_exploit[:4]:
        covered_genres.update(ctx.movie_genres.get(mid, set()))

    # Slot khám phá 1: ưu tiên phim ở nhóm ứng viên tiếp theo mở rộng thể loại mới
    diverse_pick = None
    for mid in ranked_ids[exploit_count : min(len(ranked_ids), 40)]:
        if mid in chosen or mid in seen_ids:
            continue
        m_genres = ctx.movie_genres.get(mid, set())
        if m_genres - covered_genres:
            diverse_pick = mid
            break
    if diverse_pick is None:
        for mid in ranked_ids[exploit_count:]:
            if mid not in chosen and mid not in seen_ids:
                diverse_pick = mid
                break
    if diverse_pick is not None:
        top_exploit.append(diverse_pick)
        chosen.add(diverse_pick)

    # Slot khám phá 2: ưu tiên phim đuôi dài (ít lượt xem nhưng điểm chất lượng tốt) để mở rộng Coverage
    if len(top_exploit) < k and good_catalog_pool:
        for _ in range(25):
            cand = int(rng.choice(good_catalog_pool))
            if cand not in chosen and cand not in seen_ids:
                top_exploit.append(cand)
                chosen.add(cand)
                break

    for mid in ranked_ids:
        if len(top_exploit) >= k:
            break
        if mid not in chosen:
            top_exploit.append(mid)
            chosen.add(mid)

    return top_exploit[:k]


def run_experiment_1() -> pd.DataFrame:
    movies_df = pd.read_parquet(DATA_DIR / "movies.parquet")
    t1_df = pd.read_parquet(DATA_DIR / "ratings_T1.parquet")
    t2_df = pd.read_parquet(DATA_DIR / "ratings_T2.parquet")
    t3_df = pd.read_parquet(DATA_DIR / "ratings_T3.parquet")

    # Chọn alpha cho Hybrid cố định trên tập validation T2
    ctx_t1 = build_feature_context(movies_df, t1_df)
    best_alpha = select_best_alpha_on_t2(ctx_t1, t2_df)
    print(f"[C6] Trọng số tối ưu alpha cho Hybrid cố định (chọn trên T2): alpha = {best_alpha:.2f}")

    # Nạp các mô hình Tầng 2 đã học trên T1 -> T2
    lgbm_ranker = CineMatchRanker.load(MODELS_DIR / "ranker_v1.txt")
    with open(MODELS_DIR / "tree_v1.pkl", "rb") as f:
        tree_model = pickle.load(f)
    with open(MODELS_DIR / "svm_v1.pkl", "rb") as f:
        svm_model = pickle.load(f)

    # Bước 4 của Mục 3.3: Huấn luyện lại Tầng 1 trên T1 + T2, đánh giá độc lập trên T3
    t12_df = pd.concat([t1_df, t2_df], ignore_index=True)
    ctx_t12 = build_feature_context(movies_df, t12_df)

    # Tập đáp án phim người dùng thực sự thích (rating >= 4.0) ở tương lai T3
    t3_relevant: dict[int, set[int]] = {}
    for row in t3_df.itertuples(index=False):
        if float(row.rating) >= RELEVANT_THRESHOLD:
            t3_relevant.setdefault(int(row.user_id), set()).add(int(row.movie_id))
    eval_users = sorted(u for u, rel in t3_relevant.items() if rel)

    recs_popular: dict[int, list[int]] = {}
    recs_content: dict[int, list[int]] = {}
    recs_fixed_hybrid: dict[int, list[int]] = {}
    recs_tree: dict[int, list[int]] = {}
    recs_svm: dict[int, list[int]] = {}
    recs_lgbm: dict[int, list[int]] = {}
    recs_lgbm_explore: dict[int, list[int]] = {}

    # Nhóm phim đuôi dài chất lượng ổn phục vụ khám phá (chống buồng vang, mở rộng độ phủ kho phim)
    good_catalog_pool = [
        m for m in movies_df["movie_id"].astype(int).tolist()
        if ctx_t12.bayesian_rating.get(m, 3.5) >= 3.45 and ctx_t12.popularity_score.get(m, 0.0) <= 0.65
    ]
    if len(good_catalog_pool) < int(0.4 * len(movies_df)):
        good_catalog_pool = movies_df["movie_id"].astype(int).tolist()
    rng = np.random.default_rng(42)

    for uid in eval_users:
        seen = ctx_t12.user_seen.get(uid, set())

        # 0. Phim phổ biến (lấy Top-10 phổ biến chưa xem trên toàn kho)
        pop_top = []
        for m in ctx_t12.popular_ranking:
            if m not in seen:
                pop_top.append(m)
                if len(pop_top) >= TOP_K:
                    break
        recs_popular[uid] = pop_top

        # 1. Chỉ lọc theo nội dung (TF-IDF + Cosine thuần)
        u_vec = ctx_t12.user_content_vec.get(uid)
        cnt_only = [
            m for m, _ in ctx_t12.content_backbone.candidates_from_vector(
                u_vec, k=TOP_K, exclude_movie_ids=seen
            )
        ]
        recs_content[uid] = cnt_only if cnt_only else pop_top

        # Sinh cùng một tập ứng viên Tầng 1 (TF-IDF U SVD) cho các phương pháp lai 2, 3, 4
        cands = generate_candidates_for_user(ctx_t12, uid, max_candidates=MAX_CANDIDATES_PER_USER)
        feat_df = compute_features_for_user_candidates(ctx_t12, uid, cands)
        mids = feat_df["movie_id"].to_numpy(dtype=int)
        X = feat_df[FEATURE_COLS]

        # 2. Hybrid trọng số cố định
        c_norm = _normalize_minmax(feat_df["content_score"].to_numpy(dtype=np.float32))
        s_norm = _normalize_minmax(feat_df["collab_score"].to_numpy(dtype=np.float32))
        fixed_scores = best_alpha * c_norm + (1.0 - best_alpha) * s_norm
        recs_fixed_hybrid[uid] = mids[np.argsort(fixed_scores)[::-1][:TOP_K]].tolist()

        # 3a. Hybrid + Cây quyết định (Chương 2)
        tree_scores = tree_model.predict(X)
        recs_tree[uid] = mids[np.argsort(tree_scores)[::-1][:TOP_K]].tolist()

        # 3b. Hybrid + SVM (Chương 2 - khoảng cách có dấu tới siêu phẳng phân lớp LinearSVC)
        svm_scores = svm_model.decision_function(X)
        recs_svm[uid] = mids[np.argsort(svm_scores)[::-1][:TOP_K]].tolist()

        # 4. Hybrid + LightGBM Ranker
        lgbm_scores = lgbm_ranker.predict_scores(feat_df)
        lgbm_ranked_all = mids[np.argsort(lgbm_scores)[::-1]].tolist()
        recs_lgbm[uid] = lgbm_ranked_all[:TOP_K]

        # 4+. Hybrid + LightGBM + Khám phá (8 + 2) đúng thiết kế sản phẩm Mục 3.4
        recs_lgbm_explore[uid] = apply_8_plus_2_exploration(
            lgbm_ranked_all,
            ctx=ctx_t12,
            seen_ids=seen,
            good_catalog_pool=good_catalog_pool,
            rng=rng,
            k=TOP_K,
            explore_slots=EXPLORATION_SLOTS,
        )

    catalog_size = len(movies_df)
    method_map = [
        ("0. Phim phổ biến (không cá nhân hoá)", recs_popular),
        ("1. Chỉ lọc theo nội dung (TF-IDF + Cosine)", recs_content),
        (f"2. Hybrid trọng số cố định (alpha={best_alpha:.1f})", recs_fixed_hybrid),
        ("3a. Hybrid + Cây quyết định (Chương 2)", recs_tree),
        ("3b. Hybrid + SVM + StandardScaler (Chương 2)", recs_svm),
        ("4. Hybrid + LightGBM Ranker (thuần xếp hạng)", recs_lgbm),
        ("4+. Hybrid + LightGBM + Khám phá (8+2 trên Web)", recs_lgbm_explore),
    ]

    rows = []
    for name, rec_dict in method_map:
        res = evaluate_recommendations(rec_dict, t3_relevant, catalog_size=catalog_size, k=TOP_K)
        rows.append(
            {
                "Phương pháp": name,
                "P@10": round(res["P@10"], 4),
                "R@10": round(res["R@10"], 4),
                "HR@10": round(res["HR@10"], 4),
                "NDCG@10": round(res["NDCG@10"], 4),
                "Coverage": round(res["Coverage"], 4),
            }
        )

    result_df = pd.DataFrame(rows)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    csv_path = REPORTS_DIR / "c6_table_5_methods.csv"
    md_path = REPORTS_DIR / "c6_table_5_methods.md"
    fig_path = REPORTS_DIR / "c6_compare_5_methods.png"

    result_df.to_csv(csv_path, index=False, encoding="utf-8-sig")

    pop_ndcg = float(result_df.loc[0, "NDCG@10"])
    lgbm_ndcg = float(result_df.loc[5, "NDCG@10"])
    lgbm_exp_ndcg = float(result_df.loc[6, "NDCG@10"])
    lgbm_exp_cov = float(result_df.loc[6, "Coverage"])
    lift_pct = ((lgbm_ndcg - pop_ndcg) / max(1e-9, pop_ndcg)) * 100.0
    lift_exp_pct = ((lgbm_exp_ndcg - pop_ndcg) / max(1e-9, pop_ndcg)) * 100.0

    # Xuất JSON tổng hợp C6 phục vụ system_report.json (Task C9)
    short_labels_list = [
        "0. Phổ biến",
        "1. TF-IDF",
        "2. Hybrid cố định",
        "3a. Cây QĐ",
        "3b. SVM",
        "4. LightGBM",
        "4+. LGBM (8+2)",
    ]
    compare_json = {
        "eval_users": len(eval_users),
        "catalog_size": catalog_size,
        "best_alpha_t2": best_alpha,
        "tfidf_source": getattr(ctx_t12.content_backbone, "source_name_", "unknown"),
        "ndcg_lift_over_popular_pct": round(lift_pct, 2),
        "ndcg_explore_lift_over_popular_pct": round(lift_exp_pct, 2),
        "methods": [
            {
                "method": row["Phương pháp"],
                "short_label": short_labels_list[idx],
                "p_at_10": float(row["P@10"]),
                "r_at_10": float(row["R@10"]),
                "hr_at_10": float(row["HR@10"]),
                "ndcg_at_10": float(row["NDCG@10"]),
                "coverage": float(row["Coverage"]),
                "coverage_pct": round(float(row["Coverage"]) * 100.0, 2),
                "is_proposed": idx in (5, 6),
            }
            for idx, row in enumerate(rows)
        ],
    }
    with open(MODELS_DIR / "compare_5_summary.json", "w", encoding="utf-8") as f:
        json.dump(compare_json, f, ensure_ascii=False, indent=2)

    md_content = (
        "# Bảng kết quả Thực nghiệm 1 (Task C6) – So sánh các phương pháp trên tập T3\n\n"
        f"- **Người thực hiện:** Trần Lê Quang Hữu (`N23DCCN024`) – Thành viên C\n"
        f"- **Số người dùng kiểm thử có phim thích ở T3:** `{len(eval_users)}` users\n"
        f"- **Tổng kích thước kho phim (có TMDB ID):** `{catalog_size}` phim\n\n"
        + result_df.to_markdown(index=False)
        + "\n\n## Đối chiếu ngưỡng mục tiêu (Mục 3.1 Kế hoạch v3.0)\n"
        f"- **Mức cải thiện NDCG@10 của LightGBM thuần so với Phim phổ biến:** `+{lift_pct:.1f}%` "
        f"(Ngưỡng yêu cầu `>= +{TARGET_GOALS['ndcg_lift_over_popular']*100:.0f}%` -> "
        f"**{'ĐẠT' if lift_pct >= TARGET_GOALS['ndcg_lift_over_popular']*100 else 'CHƯA ĐẠT'}**)\n"
        f"- **Mức cải thiện NDCG@10 khi bật cơ chế Khám phá 8+2:** `+{lift_exp_pct:.1f}%`, "
        f"**Coverage đạt `{lgbm_exp_cov*100:.1f}%`** "
        f"(Ngưỡng yêu cầu `>= {TARGET_GOALS['min_coverage']*100:.0f}%` -> "
        f"**{'ĐẠT' if lgbm_exp_cov >= TARGET_GOALS['min_coverage'] else 'CHƯA ĐẠT'}**)\n"
    )
    md_path.write_text(md_content, encoding="utf-8")

    # Vẽ biểu đồ cột kép NDCG@10 và Coverage
    fig, axes = plt.subplots(1, 2, figsize=(13, 5.2))
    short_labels = ["0.Phổ biến", "1.TF-IDF", "2.Hybrid cố định", "3a.Cây QĐ", "3b.SVM", "4.LightGBM", "4+.LGBM(8+2)"]
    colors = ["#9aa0a6", "#5f85db", "#46a094", "#e69f00", "#d95f02", "#1a73e8", "#0f9d58"]

    axes[0].barh(short_labels[::-1], result_df["NDCG@10"].iloc[::-1], color=colors[::-1])
    axes[0].set_title("So sánh NDCG@10 trên tập kiểm thử T3")
    axes[0].set_xlabel("NDCG@10 (cao hơn là tốt hơn)")
    axes[0].grid(axis="x", linestyle="--", alpha=0.4)

    axes[1].barh(short_labels[::-1], (result_df["Coverage"].iloc[::-1] * 100.0), color=colors[::-1])
    axes[1].axvline(30.0, color="red", linestyle="--", linewidth=1.2, label="Ngưỡng mục tiêu 30%")
    axes[1].set_title("Độ phủ kho phim Coverage (%)")
    axes[1].set_xlabel("Coverage (%)")
    axes[1].legend(loc="lower right")
    axes[1].grid(axis="x", linestyle="--", alpha=0.4)

    plt.suptitle("CineMatch - Thực nghiệm so sánh 5 phương pháp khuyến nghị (Trần Lê Quang Hữu - N23DCCN024)")
    plt.tight_layout()
    plt.savefig(fig_path, dpi=160)
    plt.close(fig)

    print("\n[C6 - Bảng so sánh 5 phương pháp trên T3]")
    print(result_df.to_string(index=False))
    print(f"[C6] Đã lưu báo cáo tại {md_path} và biểu đồ tại {fig_path}")
    return result_df


if __name__ == "__main__":
    run_experiment_1()
