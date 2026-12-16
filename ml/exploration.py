"""
Cơ chế Khám phá 8 + 2 chống "buồng vang" & mở rộng độ phủ kho phim (Task B6 - Trụ cột 1).
Phụ trách: Thành viên B.

Thiết kế (Mục 3.4 & 5.3 Kế hoạch CineMatch v3.1):
- Top 10 = 8 phim khai thác (xếp hạng cao nhất) + 2 phim khám phá:
  * Slot khám phá 1: chọn phim có mức liên quan tốt (hạng 9..40) nhưng mở rộng sang thể loại
    chưa xuất hiện ở nhóm phim dẫn đầu.
  * Slot khám phá 2: chọn ngẫu nhiên 1 phim trong nhóm phim chất lượng tốt (Bayesian rating cao,
    ưu tiên phim đuôi dài ít người biết) chưa xem -> giúp hệ thống quan sát cả phim chưa từng đề xuất.
- Tỷ lệ 8 + 2 và ngưỡng chất lượng được đọc từ `ml/context_rules.json` (chỉnh mà không sửa mã).
"""

from __future__ import annotations

import random
from typing import Any, Mapping, Sequence

from ml.context_rules import load_rules_config


def _get_genres(movie_id: int, movie_genres_map: Mapping[int, set[str]]) -> set[str]:
    return set(movie_genres_map.get(movie_id, set()))


def select_with_exploration(
    ranked_movie_ids: Sequence[int],
    movie_genres_map: Mapping[int, set[str]],
    seen_ids: set[int] | None = None,
    good_catalog_pool: Sequence[int] | None = None,
    k: int | None = None,
    explore_slots: int | None = None,
    seed: int | None = None,
) -> list[dict[str, Any]]:
    """
    Áp dụng cơ chế 8 khai thác + 2 khám phá trên danh sách `ranked_movie_ids`.

    Trả về danh sách tối đa `k` phần tử:
    `[{"movie_id": int, "is_exploration": bool, "exploration_type": str | None}, ...]`
    """
    cfg = load_rules_config().get("exploration", {})
    top_k = k if k is not None else int(cfg.get("top_k", 10))
    n_explore = explore_slots if explore_slots is not None else int(cfg.get("explore_slots", 2))
    window = int(cfg.get("diverse_candidate_window", 40))

    if top_k <= 0:
        return []
    if top_k < 5 or n_explore <= 0:
        return [
            {"movie_id": int(mid), "is_exploration": False, "exploration_type": None}
            for mid in list(ranked_movie_ids)[:top_k]
        ]

    n_explore = min(n_explore, max(1, top_k // 5))
    exploit_count = max(1, top_k - n_explore)
    excluded = set(int(m) for m in (seen_ids or set()))

    results: list[dict[str, Any]] = []
    chosen: set[int] = set()

    # 1. Lấy 8 phim khai thác đứng đầu bảng xếp hạng
    for mid_raw in ranked_movie_ids:
        mid = int(mid_raw)
        if mid in excluded or mid in chosen:
            continue
        results.append({"movie_id": mid, "is_exploration": False, "exploration_type": None})
        chosen.add(mid)
        if len(results) >= exploit_count:
            break

    # Thể loại chủ đạo trong 4 phim đứng đầu để đo độ mới lạ cho Slot khám phá 1
    covered_genres: set[str] = set()
    for item in results[:4]:
        covered_genres.update(_get_genres(item["movie_id"], movie_genres_map))

    # 2. Slot khám phá 1: phim liên quan trong cửa sổ ứng viên tiếp theo nhưng khác thể loại chủ đạo
    if len(results) < top_k:
        diverse_pick: int | None = None
        for mid_raw in list(ranked_movie_ids)[exploit_count : min(len(ranked_movie_ids), window)]:
            mid = int(mid_raw)
            if mid in chosen or mid in excluded:
                continue
            if _get_genres(mid, movie_genres_map) - covered_genres:
                diverse_pick = mid
                break
        if diverse_pick is None:
            for mid_raw in list(ranked_movie_ids)[exploit_count:]:
                mid = int(mid_raw)
                if mid not in chosen and mid not in excluded:
                    diverse_pick = mid
                    break
        if diverse_pick is not None:
            results.append(
                {
                    "movie_id": diverse_pick,
                    "is_exploration": True,
                    "exploration_type": "diverse_genre",
                }
            )
            chosen.add(diverse_pick)

    # 3. Slot khám phá 2: chọn ngẫu nhiên từ nhóm phim chất lượng tốt (chống buồng vang)
    rng = random.Random(seed)
    if len(results) < top_k and good_catalog_pool:
        eligible_pool = [int(m) for m in good_catalog_pool if int(m) not in chosen and int(m) not in excluded]
        if eligible_pool:
            pick = rng.choice(eligible_pool)
            results.append(
                {
                    "movie_id": pick,
                    "is_exploration": True,
                    "exploration_type": "serendipity_quality",
                }
            )
            chosen.add(pick)

    # 4. Bù đủ top_k nếu vẫn thiếu slot
    for mid_raw in ranked_movie_ids:
        if len(results) >= top_k:
            break
        mid = int(mid_raw)
        if mid not in chosen and mid not in excluded:
            results.append({"movie_id": mid, "is_exploration": False, "exploration_type": None})
            chosen.add(mid)

    return results[:top_k]
