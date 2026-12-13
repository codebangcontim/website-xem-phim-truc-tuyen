"""
Bộ độ đo đánh giá chuẩn dùng chung toàn dự án CineMatch.
Phụ trách: Trần Lê Quang Hữu - MSSV: N23DCCN024

Cung cấp: Precision@K, Recall@K, HitRate@K, NDCG@K, Coverage.
Tất cả thực nghiệm (C6, C7, C8 và A6 của Thành viên A) dùng chung module này
để đảm bảo mọi con số trong báo cáo và slide khớp tuyệt đối.
"""

from __future__ import annotations

import math
from typing import Iterable, Mapping, Sequence

import numpy as np


def precision_at_k(recommended: Sequence[int], relevant: set[int], k: int = 10) -> float:
    """Tỷ lệ phim trúng gu trong Top-K đề xuất."""
    if k <= 0:
        return 0.0
    top_k = list(recommended)[:k]
    if not top_k:
        return 0.0
    hits = sum(1 for m in top_k if m in relevant)
    return hits / k


def recall_at_k(recommended: Sequence[int], relevant: set[int], k: int = 10) -> float:
    """Tỷ lệ phim trúng gu của người dùng được bắt trúng trong Top-K."""
    if not relevant or k <= 0:
        return 0.0
    top_k = list(recommended)[:k]
    hits = sum(1 for m in top_k if m in relevant)
    return hits / len(relevant)


def hit_rate_at_k(recommended: Sequence[int], relevant: set[int], k: int = 10) -> float:
    """Trả về 1.0 nếu có ít nhất 1 phim trúng gu trong Top-K, ngược lại 0.0."""
    if not relevant or k <= 0:
        return 0.0
    top_k = list(recommended)[:k]
    return 1.0 if any(m in relevant for m in top_k) else 0.0


def ndcg_at_k(
    recommended: Sequence[int],
    relevant: set[int] | Mapping[int, float],
    k: int = 10,
) -> float:
    """
    Normalized Discounted Cumulative Gain tại K (chỉ số chính của CineMatch).
    - Nếu `relevant` là `set[int]`: dùng mức liên quan nhị phân (1 nếu trúng, 0 nếu trượt).
    - Nếu `relevant` là `dict[movie_id, gain]`: dùng mức liên quan có trọng số.
    """
    if not relevant or k <= 0:
        return 0.0

    top_k = list(recommended)[:k]
    if isinstance(relevant, Mapping):
        gains = [float(relevant.get(m, 0.0)) for m in top_k]
        ideal_gains = sorted((float(v) for v in relevant.values() if v > 0), reverse=True)[:k]
    else:
        gains = [1.0 if m in relevant else 0.0 for m in top_k]
        ideal_gains = [1.0] * min(len(relevant), k)

    if not ideal_gains:
        return 0.0

    dcg = sum(g / math.log2(idx + 2) for idx, g in enumerate(gains) if g > 0)
    idcg = sum(g / math.log2(idx + 2) for idx, g in enumerate(ideal_gains))
    return dcg / idcg if idcg > 0 else 0.0


def catalog_coverage(
    all_recommendations: Iterable[Sequence[int]],
    catalog_size: int,
    k: int = 10,
) -> float:
    """Tỷ lệ phần trăm kho phim xuất hiện ít nhất 1 lần trong Top-K của tập người dùng."""
    if catalog_size <= 0:
        return 0.0
    unique_recommended: set[int] = set()
    for recs in all_recommendations:
        unique_recommended.update(list(recs)[:k])
    return len(unique_recommended) / catalog_size


def evaluate_recommendations(
    user_recommendations: Mapping[int, Sequence[int]],
    user_relevant_items: Mapping[int, set[int]],
    catalog_size: int,
    k: int = 10,
) -> dict[str, float]:
    """
    Đánh giá tổng hợp trên toàn bộ người dùng có ít nhất 1 phim thích trong tập kiểm thử.
    Trả về dict chứa P@10, R@10, HR@10, NDCG@10, Coverage và số user được đánh giá.
    """
    p_list, r_list, hr_list, ndcg_list = [], [], [], []
    evaluated_recs: list[Sequence[int]] = []

    for uid, rel_items in user_relevant_items.items():
        if not rel_items:
            continue
        recs = user_recommendations.get(uid, [])
        evaluated_recs.append(recs)
        p_list.append(precision_at_k(recs, rel_items, k=k))
        r_list.append(recall_at_k(recs, rel_items, k=k))
        hr_list.append(hit_rate_at_k(recs, rel_items, k=k))
        ndcg_list.append(ndcg_at_k(recs, rel_items, k=k))

    if not ndcg_list:
        return {
            f"P@{k}": 0.0,
            f"R@{k}": 0.0,
            f"HR@{k}": 0.0,
            f"NDCG@{k}": 0.0,
            "Coverage": 0.0,
            "num_users": 0,
        }

    return {
        f"P@{k}": float(np.mean(p_list)),
        f"R@{k}": float(np.mean(r_list)),
        f"HR@{k}": float(np.mean(hr_list)),
        f"NDCG@{k}": float(np.mean(ndcg_list)),
        "Coverage": float(catalog_coverage(evaluated_recs, catalog_size=catalog_size, k=k)),
        "num_users": len(ndcg_list),
    }
