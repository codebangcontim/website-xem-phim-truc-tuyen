"""
Module Giải thích đề xuất dựa trên SHAP `pred_contrib=True` của LightGBM (Task B5 - Trụ cột 1).
Phụ trách: Thành viên B.

Nguyên tắc (Mục 3.5 Kế hoạch CineMatch v3.1):
- Lấy mức đóng góp đặc trưng cho từng phim từ `predict(X, pred_contrib=True)`.
- Chọn 1–2 đặc trưng có đóng góp dương lớn nhất và ghép mẫu câu tiếng Việt tự nhiên.
- CHỈ đưa lý do kiểm chứng được từ dữ liệu thật (không bịa tên phim hoặc thể loại không có).
- Giao diện chuẩn phối hợp B -> A (Mục 4 Bảng phân công v1.2):
  `explain(user, movie, contribs)`
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from ml.context_rules import load_rules_config


def translate_genre_vi(genre: str) -> str:
    """Dịch tên thể loại tiếng Anh chuẩn sang tiếng Việt tự nhiên cho câu giải thích."""
    cfg = load_rules_config()
    mapping: dict[str, str] = cfg.get("genre_vi_names", {})
    return mapping.get(genre, genre)


def _extract_genres_list(movie: Mapping[str, Any]) -> list[str]:
    raw = movie.get("genres", [])
    if isinstance(raw, str):
        return [g.strip() for g in raw.split("|") if g.strip() and g.strip() != "(no genres listed)"]
    if isinstance(raw, (list, tuple, set)):
        return [str(g).strip() for g in raw if str(g).strip() and str(g).strip() != "(no genres listed)"]
    return []


def _pick_reference_liked_movie(
    user: Mapping[str, Any] | None,
    movie: Mapping[str, Any],
) -> str | None:
    """
    Tìm phim người dùng đã thích gần nhất / tương đồng thể loại nhất để đưa vào câu
    "Vì bạn thích «<phim>»" — chỉ chọn phim thật sự có trong lịch sử thích của người dùng.
    """
    if not user:
        return None
    if user.get("matched_liked_title"):
        return str(user["matched_liked_title"])

    liked_movies: Sequence[Mapping[str, Any]] = user.get("liked_movies", [])
    if not liked_movies:
        return None

    cand_genres = set(_extract_genres_list(movie))
    cand_id = movie.get("movie_id", movie.get("id"))

    best_title: str | None = None
    best_overlap = -1.0
    for idx, lm in enumerate(liked_movies):
        if isinstance(lm, str):
            best_title = lm
            continue
        if cand_id is not None and lm.get("movie_id", lm.get("id")) == cand_id:
            continue
        l_genres = set(_extract_genres_list(lm))
        union = len(cand_genres | l_genres)
        jacc = (len(cand_genres & l_genres) / union) if union > 0 else 0.0
        # Ưu tiên nhẹ phim thích gần đây (chỉ số idx lớn hơn) khi độ trùng thể loại bằng nhau
        score = jacc + 0.01 * idx
        if score > best_overlap and lm.get("title"):
            best_overlap = score
            best_title = str(lm["title"])
    return best_title


def explain(
    user: Mapping[str, Any] | None,
    movie: Mapping[str, Any],
    contribs: Mapping[str, float] | None,
    context: Mapping[str, Any] | None = None,
    is_exploration: bool = False,
    exploration_type: str | None = None,
) -> str:
    """
    Hàm chuẩn giao tiếp `explain(user, movie, contribs)` (Mục 4 Bảng phân công v1.2).

    Trả về đúng 1 câu lý do ngắn gọn, kiểm chứng được từ dữ liệu thật và `pred_contrib`.
    """
    m_genres = _extract_genres_list(movie)
    runtime = movie.get("runtime")
    pref_genres = set(user.get("preferred_genres", [])) if user else set()
    free_minutes = context.get("free_minutes") if context else None

    # 1. Trường hợp thẻ Khám phá (2 slot trong cơ chế 8 + 2)
    if is_exploration:
        new_genres = [g for g in m_genres if g not in pref_genres]
        if exploration_type == "diverse_genre" and new_genres:
            return f"Khám phá: mở rộng sang thể loại {translate_genre_vi(new_genres[0])} hợp gu mới"
        if new_genres:
            return f"Khám phá: phim hay thuộc thể loại {translate_genre_vi(new_genres[0])} ít người biết"
        return "Khám phá: phim được đánh giá cao nhưng ít xuất hiện trên trang chủ"

    # 2. Xếp hạng các đặc trưng theo mức đóng góp SHAP dương lớn nhất
    contrib_map = dict(contribs or {})
    personal_features = [
        "content_score",
        "collab_score",
        "genre_match",
        "user_genre_affinity",
        "recency_feature",
        "duration_match",
        "rating_score",
        "popularity_score",
    ]
    positive_ranked = sorted(
        ((k, float(contrib_map[k])) for k in personal_features if k in contrib_map and float(contrib_map[k]) > 0),
        key=lambda kv: kv[1],
        reverse=True,
    )
    top_feats = [k for k, _ in positive_ranked[:2]]

    # Kiểm tra lý do thời gian rảnh nếu người dùng chủ động nêu free_minutes và phim vừa thời lượng
    duration_clause: str | None = None
    if free_minutes is not None and runtime is not None:
        try:
            rt_int = int(round(float(runtime)))
            if rt_int <= float(free_minutes) + 15:
                duration_clause = f"Dài {rt_int} phút – vừa thời gian rảnh của bạn"
        except (TypeError, ValueError):
            pass

    ref_title = _pick_reference_liked_movie(user, movie)
    overlap_genres = [g for g in m_genres if g in pref_genres]
    primary_genre_vi = translate_genre_vi(overlap_genres[0]) if overlap_genres else (
        translate_genre_vi(m_genres[0]) if m_genres else None
    )

    primary_clause: str | None = None
    for feat in top_feats:
        if feat == "content_score" and ref_title:
            primary_clause = f"Vì bạn thích «{ref_title}»"
            break
        if feat == "collab_score":
            if ref_title:
                primary_clause = f"Người thích «{ref_title}» cũng chấm cao phim này"
            else:
                primary_clause = "Cộng đồng có cùng gu với bạn đánh giá rất cao"
            break
        if feat in ("genre_match", "user_genre_affinity") and primary_genre_vi:
            primary_clause = f"Bạn hay xem phim {primary_genre_vi}"
            break
        if feat == "recency_feature" and primary_genre_vi:
            primary_clause = f"Hợp gu {primary_genre_vi} bạn vừa xem gần đây"
            break
        if feat == "duration_match" and duration_clause:
            primary_clause = duration_clause
            duration_clause = None
            break
        if feat == "rating_score":
            primary_clause = "Được đánh giá điểm trung bình rất cao"
            break
        if feat == "popularity_score":
            primary_clause = "Phim nổi bật được nhiều khán giả quan tâm"
            break

    # Dự phòng kiểm chứng từ dữ liệu nếu chưa có đóng góp SHAP dương (ví dụ cold-start)
    if primary_clause is None:
        if ref_title:
            primary_clause = f"Vì bạn thích «{ref_title}»"
        elif primary_genre_vi and overlap_genres:
            primary_clause = f"Bạn hay xem phim {primary_genre_vi}"
        elif duration_clause:
            return duration_clause
        elif primary_genre_vi:
            primary_clause = f"Nổi bật trong thể loại {primary_genre_vi}"
        else:
            primary_clause = "Phim được cộng đồng đánh giá cao"

    # Ghép thêm lý do thời lượng nếu là đặc trưng bổ trợ thứ 2 rõ ràng
    if duration_clause and primary_clause != duration_clause:
        return f"{primary_clause} · {duration_clause}"

    return primary_clause
