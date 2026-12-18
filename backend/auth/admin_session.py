"""
Phiên quản trị dùng chung cho SQLAdmin (`/admin`), trang Hệ thống (React) và API mô hình.

Đăng nhập ở `/admin/login` tạo một cookie phiên đã ký bằng `ADMIN_SECRET_KEY`. API ngoài `/admin`
kiểm tra chính cookie đó, nên quản trị viên chỉ đăng nhập một lần.

Hai loại tài khoản vào được:
- tài khoản gốc trong `.env` (`ADMIN_USERNAME` / `ADMIN_PASSWORD`);
- tài khoản web có `role = "admin"` và đang hoạt động (kiểm tra lại ở MỖI yêu cầu, nên
  khoá hoặc hạ quyền có hiệu lực ngay).
"""

from __future__ import annotations

import json
import os
import secrets
from base64 import b64decode
from typing import Any, Mapping

from fastapi import HTTPException, Request, status
from itsdangerous import BadSignature, TimestampSigner
from sqlalchemy import select

from backend.auth.security import verify_password
from backend.db import database
from backend.db.models import User

SESSION_COOKIE = "session"
SESSION_MAX_AGE = 8 * 60 * 60  # 8 giờ, hết hạn thì đăng nhập lại

# Địa chỉ giao diện React: vừa cho CORS, vừa là nơi duy nhất được chuyển tới sau khi đăng nhập
FRONTEND_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:4173",
    "http://127.0.0.1:4173",
    "http://localhost:3000",
]


def admin_credentials() -> tuple[str, str, str]:
    """Bộ ba biến môi trường quản trị; thiếu biến nào thì khu quản trị bị chặn."""
    database._load_dotenv_once()
    return (
        os.getenv("ADMIN_USERNAME", "").strip(),
        os.getenv("ADMIN_PASSWORD", "").strip(),
        os.getenv("ADMIN_SECRET_KEY", "").strip(),
    )


def _same(a: str, b: str) -> bool:
    return secrets.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def check_admin_login(username: str, password: str) -> dict[str, Any] | None:
    """Đúng tài khoản quản trị thì trả dữ liệu phiên, sai thì trả `None`."""
    env_user, env_password, _ = admin_credentials()
    user_ok, password_ok = _same(username, env_user), _same(password, env_password)
    if user_ok and password_ok:
        return {"admin_user": env_user}
    with database.get_session_factory()() as db:
        user = db.scalars(select(User).where(User.username == username.strip())).first()
        if user is None or not verify_password(password, user.hashed_password or ""):
            return None
        if user.role != "admin" or not user.is_active:
            return None
        return {"admin_user": user.username, "admin_user_id": int(user.user_id)}


def admin_name(session: Mapping[str, Any]) -> str | None:
    """Tên quản trị viên của phiên; `None` nếu phiên không còn quyền."""
    env_user, env_password, secret_key = admin_credentials()
    if not (env_user and env_password and secret_key):
        return None
    name = session.get("admin_user")
    if not name:
        return None
    user_id = session.get("admin_user_id")
    if user_id is None:
        return env_user if _same(str(name), env_user) else None
    with database.get_session_factory()() as db:
        user = db.get(User, int(user_id))
        return user.username if user and user.role == "admin" and user.is_active else None


def _read_cookie(request: Request) -> dict[str, Any]:
    """Giải mã cookie theo đúng định dạng của Starlette SessionMiddleware."""
    raw = request.cookies.get(SESSION_COOKIE)
    secret_key = admin_credentials()[2]
    if not raw or not secret_key:
        return {}
    try:
        data = TimestampSigner(secret_key).unsign(raw.encode("utf-8"), max_age=SESSION_MAX_AGE)
        session = json.loads(b64decode(data))
    except (BadSignature, ValueError):
        return {}
    return session if isinstance(session, dict) else {}


def require_admin_session(request: Request) -> str:
    """Dependency cho API chỉ dành cho quản trị viên."""
    name = admin_name(_read_cookie(request))
    if name is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Cần đăng nhập tài khoản quản trị."
        )
    return name


def safe_next(url: str | None) -> str | None:
    """Chỉ cho quay về trang quản trị của chính web này, tránh bị lợi dụng để chuyển sang web lạ."""
    for origin in FRONTEND_ORIGINS:
        if url and (url == f"{origin}/admin" or url.startswith(f"{origin}/admin/")):
            return url
    return None
