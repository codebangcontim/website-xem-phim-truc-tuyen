"""
Tiện ích mật mã cho xác thực: băm mật khẩu bằng bcrypt, tạo/giải mã JWT bằng PyJWT.

Đọc cấu hình từ `.env` (không ghi cứng secret):
- `JWT_SECRET_KEY` (bắt buộc, thiếu thì báo lỗi rõ ràng)
- `JWT_ALGORITHM` (mặc định `HS256`)
- `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` (mặc định `1440` phút = 24 giờ)
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
import jwt

from backend.db import database

_BCRYPT_MAX_BYTES = 72
_PLACEHOLDER_SECRETS = {"", "change_this_secret_key", "change_me"}


def _password_bytes(plain_password: str) -> bytes:
    """Mật khẩu dạng bytes, cắt đúng 72 byte theo giới hạn của bcrypt."""
    if not isinstance(plain_password, str):
        raise TypeError("Mật khẩu phải là chuỗi.")
    return plain_password.encode("utf-8")[:_BCRYPT_MAX_BYTES]


def hash_password(plain_password: str) -> str:
    """Băm mật khẩu bằng bcrypt, trả chuỗi ASCII để lưu vào `users.hashed_password`."""
    if not plain_password:
        raise ValueError("Mật khẩu không được để trống.")
    hashed = bcrypt.hashpw(_password_bytes(plain_password), bcrypt.gensalt())
    return hashed.decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Kiểm tra mật khẩu với chuỗi băm bcrypt; chuỗi băm lỗi/hỏng trả `False`."""
    if not plain_password or not hashed_password:
        return False
    try:
        return bcrypt.checkpw(_password_bytes(plain_password), hashed_password.encode("utf-8"))
    except (ValueError, TypeError):
        return False


def _jwt_secret() -> str:
    """Lấy khoá bí mật JWT từ biến môi trường / `.env`; thiếu thì báo lỗi rõ ràng."""
    database._load_dotenv_once()
    secret = os.getenv("JWT_SECRET_KEY", "").strip()
    if secret in _PLACEHOLDER_SECRETS:
        raise RuntimeError(
            "Thiếu JWT_SECRET_KEY hợp lệ trong .env. "
            "Hãy thêm một chuỗi bí mật dài (ví dụ sinh bằng `secrets.token_hex(32)`)."
        )
    return secret


def _jwt_algorithm() -> str:
    database._load_dotenv_once()
    return (os.getenv("JWT_ALGORITHM", "HS256").strip() or "HS256")


def _expire_minutes() -> int:
    database._load_dotenv_once()
    raw = os.getenv("JWT_ACCESS_TOKEN_EXPIRE_MINUTES", "1440").strip() or "1440"
    try:
        value = int(raw)
    except ValueError as exc:
        raise RuntimeError("JWT_ACCESS_TOKEN_EXPIRE_MINUTES phải là số nguyên (phút).") from exc
    if value <= 0:
        raise RuntimeError("JWT_ACCESS_TOKEN_EXPIRE_MINUTES phải > 0.")
    return value


def create_access_token(data: dict[str, Any], expires_delta: timedelta | None = None) -> str:
    """Tạo JWT ký bằng `JWT_SECRET_KEY`; tự thêm `exp` và `iat` (UTC)."""
    if not isinstance(data, dict):
        raise TypeError("`data` phải là dict.")
    secret = _jwt_secret()
    algorithm = _jwt_algorithm()
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta if expires_delta is not None else timedelta(minutes=_expire_minutes()))
    payload: dict[str, Any] = dict(data)
    payload.setdefault("iat", int(now.timestamp()))
    payload["exp"] = int(expire.timestamp())
    token = jwt.encode(payload, secret, algorithm=algorithm)
    return token.decode("utf-8") if isinstance(token, bytes) else str(token)


def decode_access_token(token: str) -> dict[str, Any]:
    """Giải mã và kiểm tra hạn JWT; token sai/hết hạn ném `ValueError`."""
    if not token or not token.strip():
        raise ValueError("Token rỗng.")
    secret = _jwt_secret()
    algorithm = _jwt_algorithm()
    try:
        payload = jwt.decode(token, secret, algorithms=[algorithm])
    except jwt.ExpiredSignatureError as exc:
        raise ValueError("Token đã hết hạn.") from exc
    except jwt.PyJWTError as exc:
        raise ValueError("Token không hợp lệ.") from exc
    if not isinstance(payload, dict):
        raise ValueError("Nội dung token không hợp lệ.")
    return payload
