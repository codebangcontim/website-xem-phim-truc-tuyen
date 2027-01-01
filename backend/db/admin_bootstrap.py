"""
Bảo đảm hệ thống luôn có ít nhất một quản trị viên đang hoạt động.

Gọi `ensure_admin_exists()` một lần khi backend khởi động (sau khi đã tạo bảng):

- Nếu CSDL đã có `users` với `role = 'admin'` và `is_active = True` -> không làm gì.
- Nếu chưa có -> tạo (hoặc nâng cấp tài khoản trùng tên) thành quản trị viên:
  - dùng `ADMIN_USERNAME` / `ADMIN_PASSWORD` trong `.env` nếu có (chỉ dùng một lần);
  - nếu không có -> username `admin`, mật khẩu ngẫu nhiên mạnh, in ra cửa sổ chạy server
    đúng một lần (không ghi mật khẩu vào log/CSDL dạng thô).

Mật khẩu luôn lưu dạng băm bcrypt trong `users.hashed_password`.
"""

from __future__ import annotations

import logging
import os
import secrets

from sqlalchemy import select

from backend.auth.security import hash_password
from backend.db import database
from backend.db.database import session_scope
from backend.db.models import User

logger = logging.getLogger("cinematch.admin")

DEFAULT_ADMIN_USERNAME = "admin"


def ensure_admin_exists() -> dict[str, object] | None:
    """Tạo quản trị viên đầu tiên nếu CSDL chưa có ai đang giữ vai trò admin.

    Trả về `None` nếu đã có admin hoạt động; ngược lại trả dict gồm
    `username`, `generated_password` (bool) và `password` (chỉ khi vừa sinh ngẫu nhiên).
    """
    database._load_dotenv_once()
    env_username = os.getenv("ADMIN_USERNAME", "").strip()
    env_password = os.getenv("ADMIN_PASSWORD", "").strip()

    with session_scope() as db:
        existing_admin = db.scalars(
            select(User).where(User.role == "admin", User.is_active.is_(True))
        ).first()
        if existing_admin is not None:
            return None

        username = env_username or DEFAULT_ADMIN_USERNAME
        generated = False
        password = env_password
        if not password:
            password = secrets.token_urlsafe(12)
            generated = True

        user = db.scalars(select(User).where(User.username == username)).first()
        if user is None:
            user = User(
                username=username,
                full_name="Quản trị viên",
                role="admin",
                is_active=True,
                hashed_password=hash_password(password),
            )
            db.add(user)
        else:
            user.role = "admin"
            user.is_active = True
            user.hashed_password = hash_password(password)
        db.flush()

    result: dict[str, object] = {
        "username": username,
        "generated_password": generated,
    }
    if generated:
        result["password"] = password
        logger.warning(
            "A8: CSDL chưa có quản trị viên - đã tự tạo tài khoản '%s' với mật khẩu ngẫu nhiên.", username
        )
        print(
            "\n[A8] Chưa có quản trị viên trong CSDL. Đã tự tạo tài khoản quản trị:\n"
            f"     Tên đăng nhập : {username}\n"
            f"     Mật khẩu      : {password}\n"
            "     Hãy đăng nhập /admin và đổi mật khẩu ngay (mục Người dùng).\n",
            flush=True,
        )
    else:
        logger.info("A8: CSDL chưa có quản trị viên - đã tạo tài khoản '%s' từ ADMIN_USERNAME/ADMIN_PASSWORD.", username)
    return result
