"""
Luật ngữ cảnh, lọc an toàn cứng và khởi động nguội (Task B3 & B4 - Trụ cột 1).
Phụ trách: Thành viên B.

Nguyên tắc thiết kế (Mục 1.2 & 3.4 Kế hoạch CineMatch v3.1):
1. Lọc an toàn (phim đã xem, đã bấm "Không quan tâm", cờ `adult` theo độ tuổi) là LUẬT CỨNG:
   sai không chấp nhận được thì không giao cho mô hình có xác suất sai.
2. Ngữ cảnh (tâm trạng -> nhóm thể loại; thời gian rảnh -> thời lượng) xử lý bằng LUẬT
   đọc từ file cấu hình `ml/context_rules.json` (chỉnh được mà không sửa mã).
3. Giao diện chuẩn phối hợp B -> A (Mục 4 Bảng phân công v1.2):
   `context_rules.filter(user, movies, context)`
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping, Sequence

DEFAULT_RULES_PATH = Path(__file__).resolve().parent / "context_rules.json"
_RULES_CACHE: dict[str, Any] | None = None


def load_rules_config(path: Path | None = None, reload: bool = False) -> dict[str, Any]:
    """Đọc file cấu hình luật ngữ cảnh & khám phá (`ml/context_rules.json`)."""
    global _RULES_CACHE
    if path is None and _RULES_CACHE is not None and not reload:
        return _RULES_CACHE
    target = path or DEFAULT_RULES_PATH
    with open(target, "r", encoding="utf-8") as f:
        data = json.load(f)
    if path is None:
        _RULES_CACHE = data
    return data


def _extract_genres(movie: Mapping[str, Any]) -> set[str]:
    raw = movie.get("genres", [])
    if isinstance(raw, str):
        return {g.strip() for g in raw.split("|") if g.strip() and g.strip() != "(no genres listed)"}
    if isinstance(raw, (list, tuple, set)):
        return {str(g).strip() for g in raw if str(g).strip() and str(g).strip() != "(no genres listed)"}
    return set()


def _extract_movie_id(movie: Mapping[str, Any]) -> int:
    mid = movie.get("movie_id", movie.get("id"))
    if mid is None:
        raise ValueError("Mỗi bản ghi phim phải có trường `movie_id` hoặc `id`.")
    return int(mid)


def is_adult_allowed(user: Mapping[str, Any] | None, current_year: int | None = None) -> bool:
    """
    Luật cứng kiểm tra độ tuổi (>= 18 tuổi):
    - Nếu `user` có sẵn boolean `allow_adult`: dùng trực tiếp.
    - Nếu có `birth_year`: tính tuổi theo năm hiện tại và so với `min_adult_age` (18).
    - Mặc định an toàn: `False` (không hiển thị phim adult khi chưa xác minh tuổi).
    """
    if not user:
        return False
    if "allow_adult" in user and user["allow_adult"] is not None:
        return bool(user["allow_adult"])
    birth_year = user.get("birth_year")
    if birth_year is None:
        return False
    try:
        year_now = current_year or datetime.now().year
        min_age = int(load_rules_config().get("safety", {}).get("min_adult_age", 18))
        return (year_now - int(birth_year)) >= min_age
    except (TypeError, ValueError):
        return False


def resolve_mood_genres(mood: str | None) -> list[str]:
    """Ánh xạ tâm trạng (ví dụ 'vui', 'buon_chua_lanh', 'kich_tinh') sang nhóm thể loại."""
    if not mood:
        return []
    cfg = load_rules_config()
    mood_map: dict[str, list[str]] = cfg.get("mood_to_genres", {})
    key = mood.strip().lower()
    if key in mood_map:
        return list(mood_map[key])

    # Cho phép truyền cả chuỗi tiếng Việt tự do (ví dụ "hơi buồn", "nhẹ nhàng")
    mood_kw: dict[str, list[str]] = cfg.get("mood_keywords_vi", {})
    for canonical_mood, keywords in mood_kw.items():
        if any(kw in key for kw in keywords):
            return list(mood_map.get(canonical_mood, []))
    return []


def compute_duration_match(runtime: float | None, free_minutes: float | None) -> float:
    """
    Tính điểm phù hợp thời lượng [0.0 .. 1.0] với thời gian rảnh người dùng chọn.
    Phim ngắn hơn hoặc xấp xỉ thời gian rảnh đạt điểm cao nhất; dài vượt ngưỡng bị phạt mạnh.
    """
    if free_minutes is None or free_minutes <= 0 or runtime is None or runtime <= 0:
        return 1.0
    if runtime <= free_minutes + 10:
        diff_under = max(0.0, free_minutes - runtime)
        return float(max(0.5, min(1.0, 1.0 - diff_under / 180.0)))
    over = runtime - free_minutes
    return float(max(0.0, min(1.0, 1.0 - over / 45.0)))


def apply_hard_safety_filter(
    user: Mapping[str, Any] | None,
    movies: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """
    Bước 1: Luật cứng an toàn – KHÔNG BAO GIỜ được nới lỏng.
    Loại bỏ:
    - Phim đã xem (`seen_movie_ids`)
    - Phim đã bấm "Không quan tâm" hoặc bị chặn (`disliked_movie_ids`)
    - Phim gắn cờ `adult=True` khi người dùng < 18 tuổi hoặc chưa bật `allow_adult`
    """
    seen_ids: set[int] = set()
    disliked_ids: set[int] = set()
    if user:
        seen_ids = {int(m) for m in user.get("seen_movie_ids", [])}
        disliked_ids = {int(m) for m in user.get("disliked_movie_ids", [])}
    excluded = seen_ids | disliked_ids
    allow_adult = is_adult_allowed(user)

    safe_movies: list[dict[str, Any]] = []
    for movie in movies:
        mid = _extract_movie_id(movie)
        if mid in excluded:
            continue
        if not allow_adult and bool(movie.get("adult", False)):
            continue
        safe_movies.append(dict(movie))
    return safe_movies


def filter(  # noqa: A001 - Giữ đúng tên hàm `context_rules.filter` theo Mục 4 Bảng phân công v1.2
    user: Mapping[str, Any] | None,
    movies: Sequence[Mapping[str, Any]],
    context: Mapping[str, Any] | None = None,
    min_results: int = 5,
) -> list[dict[str, Any]]:
    """
    Hàm chuẩn giao tiếp `context_rules.filter(user, movies, context)` (Mục 4 Bảng phân công v1.2).

    Tham số:
    - `user`: dict thông tin người dùng (`allow_adult`, `birth_year`, `seen_movie_ids`, `disliked_movie_ids`).
    - `movies`: danh sách dict phim (mỗi phim có `movie_id`/`id`, `genres`, `runtime`, `adult`).
    - `context`: dict ngữ cảnh tuỳ chọn:
        * `mood`: tâm trạng (ví dụ 'vui', 'buon_chua_lanh', 'kich_tinh', ...)
        * `preferred_genres`: danh sách thể loại mong muốn
        * `excluded_genres`: danh sách thể loại cần loại trừ (ví dụ "không phải kinh dị")
        * `free_minutes`: thời gian rảnh (phút)
    - `min_results`: nếu lọc ngữ cảnh quá gắt khiến kết quả < `min_results`, hệ thống nới dần
      ràng buộc mềm (nhưng KHÔNG BAO GIỜ nới luật cứng an toàn).
    """
    safe_movies = apply_hard_safety_filter(user, movies)
    if not context or not safe_movies:
        return safe_movies

    cfg = load_rules_config()
    tolerance = float(cfg.get("safety", {}).get("runtime_tolerance_minutes", 15))

    free_minutes = context.get("free_minutes")
    try:
        free_minutes = float(free_minutes) if free_minutes is not None else None
    except (TypeError, ValueError):
        free_minutes = None

    mood_genres = set(resolve_mood_genres(context.get("mood")))
    req_genres = {str(g).strip() for g in context.get("preferred_genres", []) if str(g).strip()}
    target_genres = req_genres | mood_genres
    excluded_genres = {str(g).strip() for g in context.get("excluded_genres", []) if str(g).strip()}

    # 1. Loại trừ thể loại người dùng chủ động không muốn xem (nếu còn đủ phim)
    pool = safe_movies
    if excluded_genres:
        without_excl = [m for m in pool if not (_extract_genres(m) & excluded_genres)]
        if len(without_excl) >= min(min_results, len(pool)):
            pool = without_excl

    # 2. Lọc theo thời gian rảnh (runtime <= free_minutes + tolerance)
    time_filtered = pool
    if free_minutes is not None and free_minutes > 0:
        within_time = [
            m for m in pool
            if m.get("runtime") is None or float(m["runtime"]) <= free_minutes + tolerance
        ]
        if len(within_time) >= min(min_results, len(pool)):
            time_filtered = within_time

    # 3. Lọc theo nhóm thể loại mục tiêu (từ yêu cầu trực tiếp hoặc ánh xạ tâm trạng)
    if target_genres:
        genre_matched = [m for m in time_filtered if (_extract_genres(m) & target_genres)]
        if len(genre_matched) >= min(min_results, len(time_filtered)):
            return genre_matched
        # Nếu vừa lọc thời gian vừa lọc thể loại bị ít quá -> ưu tiên giữ phim khớp thể loại trước,
        # sau đó bổ sung phim khớp thời gian để không bao giờ trả danh sách rỗng.
        seen_mids = {_extract_movie_id(m) for m in genre_matched}
        padded = list(genre_matched)
        for m in time_filtered:
            mid = _extract_movie_id(m)
            if mid not in seen_mids:
                padded.append(m)
                seen_mids.add(mid)
            if len(padded) >= min_results:
                break
        return padded

    return time_filtered


def cold_start_recommend(
    movies: Sequence[Mapping[str, Any]],
    selected_movie_ids: Sequence[int] | None = None,
    selected_genres: Sequence[str] | None = None,
    user: Mapping[str, Any] | None = None,
    k: int | None = None,
) -> list[dict[str, Any]]:
    """
    Luật khởi động nguội (Task B3 - Mục 3.4 Kế hoạch v3.1):
    - Nếu người dùng chọn 3-5 phim và thể loại: ưu tiên phim trùng thể loại với phim & thể loại đã chọn,
      sắp xếp theo mức khớp thể loại + điểm đánh giá chất lượng.
    - Nếu người dùng BỎ QUA bước chọn phim: trả Top-K phim phổ biến / đánh giá cao đã qua lọc an toàn.
    """
    cfg = load_rules_config()
    top_k = k or int(cfg.get("cold_start", {}).get("default_top_k", 10))
    chosen_ids = {int(m) for m in (selected_movie_ids or [])}

    merged_user = dict(user or {})
    merged_seen = set(int(m) for m in merged_user.get("seen_movie_ids", [])) | chosen_ids
    merged_user["seen_movie_ids"] = list(merged_seen)

    # Thu thập thể loại từ các phim khởi động nguội đã chọn
    inferred_genres: set[str] = {str(g).strip() for g in (selected_genres or []) if str(g).strip()}
    if chosen_ids:
        for m in movies:
            if _extract_movie_id(m) in chosen_ids:
                inferred_genres.update(_extract_genres(m))

    safe_movies = apply_hard_safety_filter(merged_user, movies)

    def _quality_score(m: Mapping[str, Any]) -> float:
        rating = float(m.get("bayesian_rating", m.get("rating", m.get("vote_average", 3.5))) or 3.5)
        pop = float(m.get("popularity_score", 0.0) or 0.0)
        return rating + 0.35 * pop

    if not inferred_genres:
        # Người dùng bỏ qua khởi động nguội -> dự phòng danh sách phổ biến chất lượng cao
        ranked = sorted(safe_movies, key=_quality_score, reverse=True)
        return ranked[:top_k]

    def _cold_score(m: Mapping[str, Any]) -> tuple[float, float]:
        g_set = _extract_genres(m)
        overlap = len(g_set & inferred_genres) / max(1, len(g_set)) if g_set else 0.0
        return (overlap, _quality_score(m))

    ranked = sorted(safe_movies, key=_cold_score, reverse=True)
    return ranked[:top_k]
