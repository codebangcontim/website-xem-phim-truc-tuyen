"""API kho phim cho giao diện: tìm kiếm toàn kho, chi tiết, phim tương tự (TF-IDF)."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.auth.dependencies import get_current_user_optional
from backend.db.database import get_db
from backend.db.models import User
from backend.db.user_settings import adult_allowed
from backend.services.catalog_service import find_movies, get_movies, new_movies, similar_movies

router = APIRouter(prefix="/api/movies", tags=["Kho phim"])


def allow_adult(
    user: User | None = Depends(get_current_user_optional), db: Session = Depends(get_db)
) -> bool:
    return user is not None and adult_allowed(db, int(user.user_id))


@router.get("")
def list_movies(
    q: str = Query(default="", max_length=100, description="Tên phim, đạo diễn hoặc thể loại."),
    ids: str = Query(default="", max_length=4000, description="Các movie_id cách nhau bằng dấu phẩy."),
    genre: list[str] = Query(default=[], max_length=10, description="Lặp lại để chọn nhiều thể loại."),
    from_year: int | None = Query(default=None, ge=1800),
    to_year: int | None = Query(default=None, ge=1800),
    min_runtime: int | None = Query(default=None, ge=1),
    max_runtime: int | None = Query(default=None, ge=1),
    sort: Literal["rating", "popular", "newest", "title"] | None = None,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=40, ge=1, le=100),
    adult: bool = Depends(allow_adult),
) -> dict[str, Any]:
    if ids.strip():
        wanted = [int(x) for x in ids.split(",") if x.strip().isdigit()]
        items = [m for m in get_movies(wanted) if adult or not m["adult"]]
        return {"total": len(items), "items": items}
    total, items = find_movies(
        q, genre, from_year, to_year, min_runtime, max_runtime, sort, offset, limit, adult
    )
    return {"total": total, "items": items}


@router.get("/new")
def list_new_movies(
    limit: int = Query(default=12, ge=1, le=50), adult: bool = Depends(allow_adult)
) -> dict[str, Any]:
    """Phim quản trị viên mới thêm, cho hàng "Phim mới thêm gần đây" ở trang chủ."""
    total, items = new_movies(limit, adult)
    return {"total": total, "items": items}


@router.get("/{movie_id}")
def movie_detail(movie_id: int, adult: bool = Depends(allow_adult)) -> dict[str, Any]:
    found = get_movies([movie_id])
    if not found or (found[0]["adult"] and not adult):
        raise HTTPException(status_code=404, detail="Không tìm thấy phim.")
    return found[0]


@router.get("/{movie_id}/similar")
def movie_similar(
    movie_id: int, k: int = Query(default=10, ge=1, le=30), adult: bool = Depends(allow_adult)
) -> dict[str, Any]:
    return {"items": similar_movies(movie_id, k, adult)}
