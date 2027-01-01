"""API công khai danh sách phim mới thêm từ trang quản trị.

`GET /api/movies/new` trả về các phim có `is_custom = True` (do quản trị viên
thêm ở `/admin/movie/create`), mới thêm trước, kèm ảnh poster và mã trailer
YouTube để trang chủ hiển thị hàng "Phim mới thêm gần đây".
"""

from __future__ import annotations

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from backend.db.database import get_session_factory
from backend.db.models import Movie
from backend.services.poster_service import resolve_posters_batch

router = APIRouter(prefix="/api/movies", tags=["Movies"])

TMDB_IMAGE_BASE = "https://image.tmdb.org/t/p/w500"


def _poster_url_from_path(raw: object) -> str | None:
    """Đổi `poster_path` thành URL ảnh: link đầy đủ giữ nguyên, đường dẫn TMDB thêm tiền tố."""
    value = str(raw or "").strip()
    if not value:
        return None
    if value.startswith(("http://", "https://")):
        return value
    if value.startswith("//"):
        return f"https:{value}"
    if value.startswith("/"):
        return f"{TMDB_IMAGE_BASE}{value}"
    return None


def _split_list(raw: object, separator: str) -> list[str]:
    text = str(raw or "").strip()
    if not text:
        return []
    return [
        part.strip()
        for part in text.split(separator)
        if part.strip() and part.strip() != "(no genres listed)"
    ]


def _movie_item(movie: Movie, poster_url: str | None) -> dict[str, object]:
    genres = _split_list(movie.genres or movie.genres_all, "|")
    cast = _split_list(movie.cast, ",")
    return {
        "movie_id": int(movie.movie_id),
        "title": (movie.title or f"Phim #{movie.movie_id}").strip(),
        "year": int(movie.year) if movie.year is not None else None,
        "genres": genres,
        "runtime": float(movie.runtime) if movie.runtime is not None else None,
        "rating": float(movie.vote_average) if movie.vote_average is not None else 4.0,
        "director": (movie.director or "Đang cập nhật").strip(),
        "cast": cast,
        "overview": (movie.overview or "").strip(),
        "poster_url": poster_url,
        "trailer_id": (movie.trailer_id or "").strip() or None,
        "adult": bool(movie.adult),
        "created_at": movie.created_at.isoformat() if movie.created_at else None,
    }


@router.get("/new")
def list_new_movies(
    limit: int = Query(default=12, ge=1, le=30),
    allow_adult: bool = Query(default=False),
) -> dict[str, object]:
    """Danh sách phim mới thêm từ quản trị, mới nhất trước."""
    session = get_session_factory()()
    try:
        query = select(Movie).where(Movie.is_custom.is_(True))
        if not allow_adult:
            query = query.where(Movie.adult.is_(False))
        rows = session.scalars(
            query.order_by(Movie.created_at.desc(), Movie.movie_id.desc()).limit(limit)
        ).all()

        total = session.scalar(
            select(func.count()).select_from(Movie).where(Movie.is_custom.is_(True))
        )

        manual_posters: dict[int, str | None] = {}
        missing: list[tuple[int, str]] = []
        for movie in rows:
            poster = _poster_url_from_path(movie.poster_path)
            manual_posters[int(movie.movie_id)] = poster
            if not poster:
                missing.append((int(movie.movie_id), movie.title or ""))

        # Chưa nhập ảnh -> tự tra poster theo tên phim (lưu đệm như các API khác)
        auto_posters = resolve_posters_batch(missing) if missing else {}

        items = [
            _movie_item(
                movie,
                manual_posters.get(int(movie.movie_id))
                or auto_posters.get(str(movie.movie_id)),
            )
            for movie in rows
        ]
        return {"items": items, "total": int(total or 0)}
    finally:
        session.close()
