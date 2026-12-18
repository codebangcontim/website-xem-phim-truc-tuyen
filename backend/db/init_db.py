"""
Tạo các bảng ORM (`impressions`, `interactions`, `movies`, `users`, `movie_drafts`) trong CSDL đang cấu hình.

Cách chạy từ thư mục gốc dự án:
    # SQLite cục bộ (mặc định, file ./cinematch.db)
    python -m backend.db.init_db

    # PostgreSQL
    DATABASE_URL="postgresql+psycopg://cine:mat_khau@localhost:5432/cinematch" python -m backend.db.init_db

Chạy lại nhiều lần vẫn an toàn: chỉ tạo bảng còn thiếu (`checkfirst=True`).
"""

from __future__ import annotations

from sqlalchemy import inspect

from backend.db.database import Base, get_engine, get_database_url
from backend.db.models import MovieDraft, Impression, Interaction, Movie, User  # noqa: F401 - cần import để đăng ký model


def init_db(verbose: bool = True) -> None:
    """Tạo toàn bộ bảng ORM nếu chưa có."""
    engine = get_engine()
    Base.metadata.create_all(bind=engine, checkfirst=True)
    if verbose:
        print(f"[A2] CSDL: {get_database_url()}")
        tables = sorted(inspect(engine).get_table_names())
        print(f"[A2] Bảng hiện có: {', '.join(tables)}")


if __name__ == "__main__":
    init_db()
