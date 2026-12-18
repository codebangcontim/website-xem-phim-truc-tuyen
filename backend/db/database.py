"""
Kết nối CSDL dùng chung cho Backend CineMatch (Task A2 - Trụ cột 3).

- Đọc `DATABASE_URL` từ biến môi trường hoặc file `.env` ở thư mục gốc dự án.
- Mặc định chạy cục bộ bằng SQLite (`sqlite:///./cinematch.db`) khi chưa cấu hình.
- Hỗ trợ PostgreSQL chỉ bằng cách đổi chuỗi kết nối, ví dụ:
      DATABASE_URL=postgresql+psycopg://cine:mat_khau@localhost:5432/cinematch
  (KHÔNG ghi cứng mật khẩu trong mã nguồn; chỉ đặt trong `.env`, file này đã bị .gitignore)

Ví dụ dùng trong API:
    from backend.db.database import get_db
    def endpoint(db: Session = Depends(get_db)): ...
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

# Thư mục gốc dự án: .../website-xem-phim-truc-tuyen
PROJECT_ROOT = Path(__file__).resolve().parents[2]

_DOTENV_LOADED = False
_ENGINE: Engine | None = None
_SESSION_FACTORY: sessionmaker[Session] | None = None


class Base(DeclarativeBase):
    """Lớp cơ sở cho toàn bộ ORM model của dự án."""


def _load_dotenv_once() -> None:
    """
    Nạp file `.env` một lần duy nhất (nếu có).
    Ưu tiên thư viện python-dotenv; nếu chưa cài thì tự đọc thủ công để không chặn chạy thử.
    """
    global _DOTENV_LOADED
    if _DOTENV_LOADED:
        return
    _DOTENV_LOADED = True

    env_path = PROJECT_ROOT / ".env"
    if not env_path.exists():
        return

    try:
        from dotenv import load_dotenv

        load_dotenv(env_path, override=False)
        return
    except ImportError:
        pass

    # Dự phòng: đọc từng dòng `KEY=VALUE`, bỏ qua dòng trống và dòng chú thích
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def get_database_url() -> str:
    """Trả về chuỗi kết nối CSDL đang dùng (PostgreSQL hoặc SQLite)."""
    _load_dotenv_once()
    url = os.getenv("DATABASE_URL", "").strip()
    if url:
        return url
    # Mặc định: file SQLite đặt tại thư mục gốc dự án (đã bị .gitignore)
    return f"sqlite:///{(PROJECT_ROOT / 'cinematch.db').as_posix()}"


def create_engine_from_url(url: str) -> Engine:
    """Tạo Engine phù hợp cho từng loại CSDL (SQLite cần thêm tham số kết nối)."""
    is_sqlite = url.startswith("sqlite")
    connect_args = {"check_same_thread": False} if is_sqlite else {}
    engine = create_engine(url, future=True, pool_pre_ping=True, connect_args=connect_args)

    if is_sqlite:
        # SQLite mặc định KHÔNG kiểm tra khóa ngoại -> bật lại để bảo vệ liên kết impression_id
        @event.listens_for(engine, "connect")
        def _enable_sqlite_fk(dbapi_connection, _record):  # pragma: no cover - hook hệ thống
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


def get_engine() -> Engine:
    """Engine dùng chung (khởi tạo muộn để script kiểm thử có thể đổi DATABASE_URL)."""
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = create_engine_from_url(get_database_url())
    return _ENGINE


def get_session_factory() -> sessionmaker[Session]:
    global _SESSION_FACTORY
    if _SESSION_FACTORY is None:
        _SESSION_FACTORY = sessionmaker(
            bind=get_engine(), autoflush=False, expire_on_commit=False
        )
    return _SESSION_FACTORY


def get_db() -> Iterator[Session]:
    """Dependency cho FastAPI: mở/đóng Session theo từng request."""
    db = get_session_factory()()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope() -> Iterator[Session]:
    """Ngữ cảnh giao dịch: commit khi thành công, rollback khi lỗi (dùng cho script)."""
    db = get_session_factory()()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
