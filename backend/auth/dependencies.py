"""
FastAPI dependencies cho xác thực JWT: `get_current_user`, `get_current_user_optional`,
`require_admin` và các hàm phân quyền dùng chung cho API lõi.
"""

from __future__ import annotations

from datetime import timezone

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from backend.auth.security import decode_access_token
from backend.db.database import get_db
from backend.db.models import User

_bearer = HTTPBearer(auto_error=False)

_UNAUTHORIZED_HEADERS = {"WWW-Authenticate": "Bearer"}


def _unauthorized(detail: str = "Cần đăng nhập hoặc token không hợp lệ.") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers=_UNAUTHORIZED_HEADERS,
    )


def _issued_before_account(payload: dict, user: User) -> bool:
    """Token cấp trước khi tài khoản được tạo là của tài khoản cũ đã xoá, trùng mã."""
    created_at = user.created_at
    if created_at.tzinfo is None:  # SQLite trả thời gian không kèm múi giờ (đang lưu UTC)
        created_at = created_at.replace(tzinfo=timezone.utc)
    return int(payload.get("iat") or 0) < int(created_at.timestamp())


def _load_user_from_credentials(
    credentials: HTTPAuthorizationCredentials | None,
    db: Session,
) -> User | None:
    if credentials is None or credentials.scheme.lower() != "bearer":
        return None
    token = (credentials.credentials or "").strip()
    if not token:
        raise _unauthorized("Thiếu token Bearer.")
    try:
        payload = decode_access_token(token)
    except ValueError as exc:
        raise _unauthorized(str(exc)) from exc

    raw_id = payload.get("user_id", payload.get("sub"))
    try:
        user_id = int(raw_id)
    except (TypeError, ValueError) as exc:
        raise _unauthorized("Token thiếu mã người dùng.") from exc

    user = db.get(User, user_id)
    if user is None or _issued_before_account(payload, user):
        raise _unauthorized("Người dùng trong token không tồn tại.")
    if not bool(user.is_active):
        raise _unauthorized("Tài khoản đã bị khoá.")
    return user


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User:
    """Bắt buộc token hợp lệ; thiếu/sai/hết hạn hoặc tài khoản bị khoá → 401."""
    if credentials is None:
        raise _unauthorized("Thiếu token xác thực.")
    user = _load_user_from_credentials(credentials, db)
    if user is None:
        raise _unauthorized("Token xác thực không hợp lệ.")
    return user


def get_current_user_optional(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User | None:
    """Trả `User` khi token hợp lệ, trả `None` khi không gửi token (luồng khách)."""
    if credentials is None:
        return None
    return _load_user_from_credentials(credentials, db)


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    """Chỉ cho phép tài khoản có `role == "admin"`, ngược lại trả 403."""
    if str(current_user.role) != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Chỉ quản trị viên mới được thực hiện thao tác này.",
        )
    return current_user


def resolve_actor(
    current_user: User | None,
    requested_user_id: int | None,
    requested_session_key: str | None,
) -> tuple[int | None, str | None]:
    """
    Xác định danh tính hiệu lực cho thao tác dữ liệu người dùng.

    - Đã đăng nhập: mặc định dùng `current_user.user_id`; truyền `user_id` khác
      mà không phải admin → 403. Admin được phép thao tác hộ `user_id` khác.
    - Khách: chỉ được dùng `session_key`; truyền `user_id` → 403.
    """
    session_key = (requested_session_key or "").strip() or None
    if current_user is not None:
        if (
            requested_user_id is not None
            and int(requested_user_id) != int(current_user.user_id)
            and str(current_user.role) != "admin"
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Không được thao tác dữ liệu của người dùng khác.",
            )
        if str(current_user.role) == "admin" and requested_user_id is not None:
            return int(requested_user_id), session_key
        return int(current_user.user_id), session_key

    if requested_user_id is not None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Khách chưa đăng nhập chỉ được dùng `session_key`, không được dùng `user_id`.",
        )
    return None, session_key


def enforce_vector_access(current_user: User | None, include_vector: bool) -> None:
    """Chỉ admin được yêu cầu `include_vector=true`."""
    if include_vector and (current_user is None or str(current_user.role) != "admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Chỉ quản trị viên được xem vector sở thích đầy đủ.",
        )
