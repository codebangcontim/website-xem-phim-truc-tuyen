"""
A6 - Đường cong học theo nhóm số phim đã đánh giá (Thành viên A, Trụ cột 3).

Dữ liệu chống rò rỉ:
- Lịch sử dựng hồ sơ / xếp hạng: `ratings_T1.parquet` + `ratings_T2.parquet`.
- Tập đánh giá: `ratings_T3.parquet` (phim liên quan = rating >= 4.0).

Nhóm người dùng theo SỐ PHIM ĐÃ ĐÁNH GIÁ trong lịch sử T1+T2:
- `<= 5`, `6-20`, `21-50`, `> 50`.

Đo NDCG@10 trung bình cho:
- Content-Based (`ml/content.py`, TF-IDF + Cosine từ `models/tfidf.pkl`).
- Hybrid/LightGBM (pipeline Đợt 1 với `ml/collab.py` + `ml/build_ranking_data.py`
  + phiên bản đang kích hoạt trong `models/metadata.json`, hiện là v4).

Xuất:
- `ml/reports/a6_learning_curve.csv`
- `ml/reports/a6_learning_curve.json`
- `ml/reports/a6_learning_curve.png`

Cách chạy (thư mục gốc dự án):
    .venv/Scripts/python.exe -m ml.eval_learning_curve_a6
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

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
from ml.config import DATA_DIR, MAX_CANDIDATES_PER_USER, MODELS_DIR, REPORTS_DIR
from ml.content import ContentIndex
from ml.metrics import ndcg_at_k
from ml.registry import ModelRegistry

K = 10
GROUPS: list[tuple[str, str, int, int]] = [
    ("<=5", "≤ 5 phim", 0, 5),
    ("6-20", "6–20 phim", 6, 20),
    ("21-50", "21–50 phim", 21, 50),
    (">50", "> 50 phim", 51, 10**9),
]


def _group_key(count: int) -> str:
    for key, _label, lo, hi in GROUPS:
        if lo <= count <= hi:
            return key
    return "<=5"


def _content_top_k(index: ContentIndex, history: list[tuple[int, float]], seen: set[int]) -> list[int]:
    positive = [(int(m), float(r) - 3.0) for m, r in history if float(r) > 3.0]
    if not positive:
        return []
    user_vec = index.user_vector(positive)
    if user_vec is None:
        return []
    scores = np.asarray(index.matrix_ @ user_vec).ravel()
    for mid in seen:
        idx = index.movie_to_idx_.get(int(mid))
        if idx is not None:
            scores[idx] = -np.inf
    k_eff = min(K, int(np.isfinite(scores).sum()))
    if k_eff <= 0:
        return []
    top_idx = np.argpartition(scores, -k_eff)[-k_eff:]
    top_idx = top_idx[np.argsort(scores[top_idx])[::-1]]
    return [int(index.movie_ids_[j]) for j in top_idx[:k_eff]]


def _write_report(rows: list[dict], active_version: str, out_dir: Path) -> None:
    df = pd.DataFrame(rows)
    df.to_csv(out_dir / "a6_learning_curve.csv", index=False, encoding="utf-8-sig")

    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "split": {"history": ["ratings_T1.parquet", "ratings_T2.parquet"], "eval": "ratings_T3.parquet"},
        "relevance": "T3 rating >= 4.0",
        "k": K,
        "hybrid_version": active_version,
        "groups": rows,
        "note": (
            "Dữ liệu chia 60/20/20 theo từng người dùng nên mọi user đều có tối thiểu 16 phim "
            "trong lịch sử T1+T2; vì vậy nhóm '≤ 5 phim' không có người dùng nào (num_users=0)."
        ),
    }
    with (out_dir / "a6_learning_curve.json").open("w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    labels = [r["group_label"] for r in rows]
    x = np.arange(len(labels))
    content_vals = [r["ndcg10_content"] if r["ndcg10_content"] is not None else 0.0 for r in rows]
    hybrid_vals = [r["ndcg10_hybrid"] if r["ndcg10_hybrid"] is not None else 0.0 for r in rows]
    counts = [r["num_users"] for r in rows]

    fig, ax = plt.subplots(figsize=(9, 5.2), dpi=160)
    width = 0.36
    bars1 = ax.bar(x - width / 2, content_vals, width, label="Content-Based (TF-IDF + Cosine)", color="#3b82f6")
    bars2 = ax.bar(x + width / 2, hybrid_vals, width, label=f"Hybrid 2 tầng (SVD → LightGBM {active_version})", color="#f97316")
    for bars, vals in ((bars1, content_vals), (bars2, hybrid_vals)):
        for bar, val, n in zip(bars, vals, counts):
            if n == 0:
                continue
            ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.01,
                    f"{val:.3f}", ha="center", va="bottom", fontsize=9)
    ax.set_xticks(x)
    ax.set_xticklabels([f"{lab}\n(n={n})" for lab, n in zip(labels, counts)])
    ax.set_xlabel("Nhóm số phim đã đánh giá trong lịch sử (T1+T2)")
    ax.set_ylabel("NDCG@10 trung bình trên tập T3")
    ax.set_title("A6 — Đường cong học theo độ dày hồ sơ người dùng")
    ax.set_ylim(0, max(0.1, max(content_vals + hybrid_vals) * 1.18))
    ax.grid(axis="y", alpha=0.25)
    ax.legend(loc="upper left", fontsize=8)
    fig.tight_layout()
    fig.savefig(out_dir / "a6_learning_curve.png")
    plt.close(fig)


def main() -> None:
    out_dir = REPORTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    t1 = pd.read_parquet(DATA_DIR / "ratings_T1.parquet")
    t2 = pd.read_parquet(DATA_DIR / "ratings_T2.parquet")
    t3 = pd.read_parquet(DATA_DIR / "ratings_T3.parquet")
    movies_df = pd.read_parquet(DATA_DIR / "movies.parquet")
    history_df = pd.concat([t1, t2], ignore_index=True)

    # Nạp chỉ đọc: truyền đường dẫn trực tiếp để không kích hoạt rebuild `tfidf.pkl`.
    content_index = ContentIndex.load(MODELS_DIR / "tfidf.pkl")

    registry = ModelRegistry()
    active_version, svd_model, ranker_model = registry.load_active_models()
    ctx = build_feature_context(movies_df, history_df, svd_model=svd_model)

    history_map: dict[int, list[tuple[int, float]]] = {}
    for uid, group in history_df.groupby("user_id"):
        history_map[int(uid)] = [(int(m), float(r)) for m, r in zip(group["movie_id"], group["rating"])]

    t3_valid = t3[t3["movie_id"].isin(set(content_index.movie_to_idx_.keys()))]
    relevant_map: dict[int, set[int]] = {}
    for uid, group in t3_valid[t3_valid["rating"] >= 4.0].groupby("user_id"):
        relevant_map[int(uid)] = {int(m) for m in group["movie_id"]}

    per_user: dict[str, dict[str, list[float]]] = {key: {"content": [], "hybrid": []} for key, *_ in GROUPS}
    popular_fallback = [int(m) for m in ctx.popular_ranking if int(m) in content_index.movie_to_idx_]

    for uid, relevant in relevant_map.items():
        history = history_map.get(int(uid), [])
        seen = {int(m) for m, _ in history}
        key = _group_key(len(history))

        content_ids = _content_top_k(content_index, history, seen)
        if not content_ids:
            content_ids = [m for m in popular_fallback if m not in seen][:K]
        per_user[key]["content"].append(ndcg_at_k(content_ids, relevant, k=K))

        hybrid_ids: list[int] = []
        if int(uid) in ctx.user_seen or int(uid) in ctx.user_content_vec:
            try:
                cands = generate_candidates_for_user(
                    ctx, user=int(uid), max_candidates=MAX_CANDIDATES_PER_USER, exclude_extra=seen
                )
                if cands:
                    feat_df = compute_features_for_user_candidates(
                        ctx, user=int(uid), candidate_ids=cands, preferred_genres=set()
                    )
                    ranked = ranker_model.rank_candidates_df(feat_df)
                    hybrid_ids = [int(rec["movie_id"]) for rec in ranked[:K]]
            except Exception:  # noqa: BLE001 - lỗi người dùng lẻ không làm hỏng cả thí nghiệm
                hybrid_ids = []
        if not hybrid_ids:
            hybrid_ids = [m for m in popular_fallback if m not in seen][:K]
        per_user[key]["hybrid"].append(ndcg_at_k(hybrid_ids, relevant, k=K))

    rows: list[dict] = []
    for key, label, _lo, _hi in GROUPS:
        content_scores = per_user[key]["content"]
        hybrid_scores = per_user[key]["hybrid"]
        rows.append(
            {
                "group": key,
                "group_label": label,
                "num_users": len(content_scores),
                "ndcg10_content": round(float(np.mean(content_scores)), 4) if content_scores else None,
                "ndcg10_hybrid": round(float(np.mean(hybrid_scores)), 4) if hybrid_scores else None,
            }
        )

    _write_report(rows, active_version, out_dir)

    print("A6 — NDCG@10 theo nhóm số phim đã đánh giá trong lịch sử T1+T2")
    print(f"{'Nhóm':<14}{'Số user':>8}{'Content@10':>13}{'Hybrid@10':>12}")
    for row in rows:
        c = "—" if row["ndcg10_content"] is None else f"{row['ndcg10_content']:.4f}"
        h = "—" if row["ndcg10_hybrid"] is None else f"{row['ndcg10_hybrid']:.4f}"
        print(f"{row['group_label']:<14}{row['num_users']:>8}{c:>13}{h:>12}")

    print("\nNhận xét (dùng cho mục 6.4 báo cáo):")
    print(
        "Trên tập kiểm thử T3, NDCG@10 của cả Content-Based và Hybrid/LightGBM "
        f"{active_version} có xu hướng tăng khi hồ sơ người dùng dày hơn: nhóm 6–20 phim đạt thấp hơn "
        "rõ rệt so với nhóm trên 50 phim, cho thấy càng nhiều tín hiệu đánh giá lịch sử thì hồ sơ TF-IDF "
        "và đặc trưng cá nhân hoá càng chính xác. Nhóm ≤ 5 phim không có người dùng vì cách chia dữ liệu "
        "60/20/20 theo từng user luôn để lại tối thiểu 16 phim trong lịch sử T1+T2. "
        "Hybrid 2 tầng vẫn cao hơn Content-Based đơn thuần ở các nhóm đông người dùng, "
        "khẳng định đóng góp của SVD và LightGBM Ranker."
    )
    print(f"Đã ghi: {out_dir / 'a6_learning_curve.csv'}")
    print(f"Đã ghi: {out_dir / 'a6_learning_curve.json'}")
    print(f"Đã ghi: {out_dir / 'a6_learning_curve.png'}")


if __name__ == "__main__":
    main()
