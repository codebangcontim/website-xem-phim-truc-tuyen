"""Bổ sung cột mới cho bảng `movies` trên CSDL đã có (SQLite và PostgreSQL).

`Base.metadata.create_all()` chỉ tạo bảng mới, không thêm cột vào bảng đã tồn tại.
Hàm `ensure_movies_columns()` thêm các cột còn thiếu khi backend khởi động, không
sửa dữ liệu hiện có:

- `trailer_id`: mã video YouTube của trailer (quản trị viên nhập ở trang phim).
- `is_custom`: đánh dấu phim do quản trị viên thêm mới (để hiện ở hàng "Phim mới thêm").
"""

from __future__ import annotations

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine


def ensure_movies_columns(engine: Engine) -> list[str]:
    """Thêm các cột còn thiếu cho bảng `movies`; trả về danh sách cột vừa thêm."""
    inspector = inspect(engine)
    if "movies" not in inspector.get_table_names():
        return []

    existing = {col["name"] for col in inspector.get_columns("movies")}
    statements: list[str] = []
    added: list[str] = []

    if "trailer_id" not in existing:
        statements.append("ALTER TABLE movies ADD COLUMN trailer_id VARCHAR(64)")
        added.append("trailer_id")

    if "is_custom" not in existing:
        if engine.dialect.name == "postgresql":
            statements.append(
                "ALTER TABLE movies ADD COLUMN is_custom BOOLEAN NOT NULL DEFAULT FALSE"
            )
        else:
            statements.append(
                "ALTER TABLE movies ADD COLUMN is_custom BOOLEAN NOT NULL DEFAULT 0"
            )
        added.append("is_custom")

    if statements:
        with engine.begin() as conn:
            for stmt in statements:
                conn.execute(text(stmt))

    return added
