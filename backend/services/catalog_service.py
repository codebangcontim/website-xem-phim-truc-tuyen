"""
Tra cứu kho phim cho giao diện: tìm kiếm, chi tiết, phim tương tự.

Nguồn chính là bảng `movies` (phim admin vừa thêm / sửa thấy ngay). CSDL chưa nạp phim
thì dùng `ml/data/movies.parquet`, để web vẫn chạy trên máy mới.
"""

from __future__ import annotations

import logging
import re
import threading
import unicodedata
from typing import Any, Iterable, Mapping

from sqlalchemy import func, select

from backend.db.database import get_session_factory
from backend.db.models import Movie
from ml.context_rules import load_rules_config

logger = logging.getLogger(__name__)

TMDB_POSTER = "https://image.tmdb.org/t/p/w342"
_FIELDS = (
    "movie_id", "tmdb_id", "title", "year", "genres", "runtime", "overview", "director",
    "cast", "vote_average", "vote_count", "poster_path", "adult",
    "trailer_id", "is_custom", "created_at",
)
_LOCK = threading.Lock()
_CACHE: dict[str, Any] = {"signature": None, "movies": {}, "index": []}


def poster_url(path: Any) -> str | None:
    text = str(path or "").strip()
    if text.startswith("https://"):  # admin dán link ảnh trực tiếp
        return text
    return f"{TMDB_POSTER}{text}" if text.startswith("/") else None


def readable(value: Any) -> str | None:
    """
    Chỉ trả văn bản đọc được. Tóm tắt và diễn viên trong kho đã bị chuẩn hoá cho TF-IDF
    (chữ thường, mất dấu câu) nên không hiện cho người xem; phần admin tự nhập thì giữ.
    """
    text = str(value or "").strip()
    return text if text and text != text.lower() else None


def fold(text: Any) -> str:
    """Chữ thường, bỏ dấu, bỏ ký tự đặc biệt: "Amélie" -> "amelie"."""
    norm = unicodedata.normalize("NFD", str(text or "").lower().replace("đ", "d"))
    norm = "".join(ch for ch in norm if unicodedata.category(ch) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", norm).strip()


def natural_title(title: Any) -> str:
    """ "Matrix, The (1999)" -> "The Matrix" """
    text = re.sub(r"\s*\(\d{4}\)\s*$", "", str(title or "")).strip()
    match = re.match(r"^(.*), (The|A|An|La|Le|Les|Il|El|Das|Der|Die)\b(.*)$", text)
    return f"{match.group(2)} {match.group(1)}{match.group(3)}" if match else text


def _number(value: Any) -> float | None:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if num == num else None


def _record(row: Mapping[str, Any]) -> dict[str, Any]:
    year, runtime, tmdb, vote = (_number(row.get(k)) for k in ("year", "runtime", "tmdb_id", "vote_average"))
    cast = readable(row.get("cast"))
    return {
        "movie_id": int(row["movie_id"]),
        "tmdb_id": int(tmdb) if tmdb else None,
        "title": str(row.get("title") or ""),
        "year": int(year) if year else None,
        "genres": [g for g in str(row.get("genres") or "").split("|") if g and not g.startswith("(")],
        "runtime": runtime,
        "overview": readable(row.get("overview")),
        "director": readable(row.get("director")),
        "cast": [c.strip() for c in re.split(r"[|,;]", cast) if c.strip()][:6] if cast else [],
        "rating": round(vote / 2, 1) if vote else None,
        "vote_count": int(_number(row.get("vote_count")) or 0),
        "poster_url": poster_url(row.get("poster_path")),
        "adult": bool(row.get("adult")),
        "trailer_id": str(row.get("trailer_id") or "") or None,
        # Chỉ phim quản trị viên thêm mới có; phim nạp sẵn từ MovieLens thì để trống
        "added_at": row.get("created_at") if row.get("is_custom") else None,
    }


def _parquet_rows() -> Iterable[dict[str, Any]]:
    from ml.content import load_movies

    # File parquet không có các cột chỉ dùng cho web (trailer, ngày thêm): để trống
    df = load_movies().reindex(columns=list(_FIELDS)).astype(object)
    return df.where(df.notna(), None).to_dict(orient="records")


def _catalog() -> dict[str, Any]:
    """Kho phim trong bộ nhớ; tự nạp lại khi bảng `movies` có thay đổi."""
    rows: Iterable[Mapping[str, Any]] | None = None
    signature: Any = ("parquet",)
    try:
        with get_session_factory()() as db:
            count, latest = db.execute(select(func.count(Movie.movie_id), func.max(Movie.updated_at))).one()
            if count:
                signature = ("db", count, str(latest))
                if signature != _CACHE["signature"]:
                    cols = [getattr(Movie, f) for f in _FIELDS]
                    rows = [dict(r._mapping) for r in db.execute(select(*cols))]
    except Exception:  # noqa: BLE001 - CSDL lỗi thì vẫn phục vụ từ parquet
        logger.exception("Không đọc được bảng movies, dùng movies.parquet")
    if signature == _CACHE["signature"]:
        return _CACHE
    movies = {m["movie_id"]: m for m in map(_record, rows if rows is not None else _parquet_rows())}
    index = [(fold(natural_title(m["title"])), fold(m["director"]), m) for m in movies.values()]
    with _LOCK:
        _CACHE.update(signature=signature, movies=movies, index=index)
    return _CACHE


def get_movies(ids: Iterable[int]) -> list[dict[str, Any]]:
    movies = _catalog()["movies"]
    return [movies[i] for i in dict.fromkeys(int(x) for x in ids) if i in movies]


def new_movies(limit: int, allow_adult: bool = False) -> tuple[int, list[dict[str, Any]]]:
    """Phim quản trị viên thêm, mới nhất trước. Trả về (tổng số, `limit` phim đầu)."""
    added = [m for m in _catalog()["movies"].values() if m["added_at"] and (allow_adult or not m["adult"])]
    added.sort(key=lambda m: m["added_at"], reverse=True)
    return len(added), added[:limit]


def _match_rank(q: str, genres: set[str], title: str, director: str, movie: dict[str, Any]) -> int | None:
    """Mức khớp với ô tìm kiếm, 0 là khớp nhất; không khớp thì `None`."""
    if title == q:
        return 0
    if title.startswith(q):
        return 1
    tokens = title.split()
    if all(any(t.startswith(w) for t in tokens) for w in q.split()):
        return 2
    if len(q) >= 4 and q in director:
        return 3
    return 4 if genres & set(movie["genres"]) else None


def _weighted_rating(m: dict[str, Any]) -> float:
    """Điểm hiệu chỉnh theo số lượt chấm: phim 10 điểm nhưng chỉ vài người chấm không leo top."""
    return ((m["rating"] or 0) * m["vote_count"] + 3.3 * 2000) / (m["vote_count"] + 2000)


def find_movies(
    query: str = "",
    genres: Iterable[str] = (),
    from_year: int | None = None,
    to_year: int | None = None,
    min_runtime: int | None = None,
    max_runtime: int | None = None,
    sort: str | None = None,
    offset: int = 0,
    limit: int = 40,
    allow_adult: bool = False,
) -> tuple[int, list[dict[str, Any]]]:
    """
    Tìm và lọc toàn kho. `query` khớp tên phim, đạo diễn, tên thể loại (không cần dấu); phim phải
    có ĐỦ các thể loại trong `genres`. Không chọn `sort`: có từ khoá thì xếp theo mức khớp,
    không thì theo điểm. Trả về (tổng số phim khớp, trang hiện tại).
    """
    q = fold(query)
    if query.strip() and not q:
        return 0, []
    names = load_rules_config().get("genre_vi_names", {})
    named = {g for g, vi in names.items() if q and (q in (fold(vi), fold(g)) or (len(q) >= 4 and q in fold(vi)))}
    wanted = set(genres)
    # Chỉ giới hạn "ngắn hơn" thì bỏ phim ngắn dưới 40 phút, vốn không phải phim chiếu rạp
    low = min_runtime if min_runtime is not None else (40 if max_runtime is not None else None)

    hits: list[tuple[int, dict[str, Any]]] = []
    for title, director, m in _catalog()["index"]:
        if (m["adult"] and not allow_adult) or not wanted <= set(m["genres"]):
            continue
        if (from_year and (m["year"] or 0) < from_year) or (to_year and not 0 < (m["year"] or 0) <= to_year):
            continue
        if (low is not None and (m["runtime"] or 0) < low) or (max_runtime and (m["runtime"] or 0) > max_runtime):
            continue
        rank = _match_rank(q, named, title, director, m) if q else 0
        if rank is not None:
            hits.append((rank, m))

    keys = {
        None: (lambda h: (h[0], -h[1]["vote_count"])) if q else (lambda h: -_weighted_rating(h[1])),
        "rating": lambda h: -_weighted_rating(h[1]),
        "popular": lambda h: -h[1]["vote_count"],
        "newest": lambda h: (-(h[1]["year"] or 0), -h[1]["vote_count"]),
        "title": lambda h: fold(natural_title(h[1]["title"])),
    }
    hits.sort(key=keys[sort])
    return len(hits), [m for _, m in hits[offset : offset + limit]]


def similar_movies(movie_id: int, k: int, allow_adult: bool = False) -> list[dict[str, Any]]:
    """Phim giống nhất theo TF-IDF + Cosine (chỉ mục của `ml/content.py`)."""
    from ml.content import similar

    scores = {int(s["movie_id"]): float(s["score"]) for s in similar(int(movie_id), k * 2)}
    result = []
    for movie in get_movies(scores):
        if movie["adult"] and not allow_adult:
            continue
        result.append({**movie, "similarity": round(scores[movie["movie_id"]], 4)})
    return result[:k]
