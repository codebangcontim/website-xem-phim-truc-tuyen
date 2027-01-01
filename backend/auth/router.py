"""Router xác thực `/api/auth`: đăng ký, đăng nhập, thông tin người dùng hiện tại."""

from __future__ import annotations

import logging
import threading
import time

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.auth.dependencies import get_current_user
from backend.auth.schemas import LoginRequest, RegisterRequest, TokenResponse, UserResponse
from backend.auth.security import _jwt_secret, create_access_token, hash_password, verify_password
from backend.db.database import get_db
from backend.db.models import Impression, Interaction, User

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth", tags=["Authentication"])

# Giới hạn đăng nhập sai liên tiếp cho POST /api/auth/login (trong bộ nhớ, theo IP + username)
LOGIN_MAX_FAILURES = 5
LOGIN_LOCK_SECONDS = 300
_LOGIN_FAILURES: dict[tuple[str, str], dict[str, float]] = {}
_LOGIN_FAILURES_LOCK = threading.Lock()


def reset_login_rate_limit() -> None:
    """Xoá bộ đếm đăng nhập sai (dùng cho kiểm thử)."""
    with _LOGIN_FAILURES_LOCK:
        _LOGIN_FAILURES.clear()


def ensure_jwt_configured() -> None:
    """Thiếu `JWT_SECRET_KEY` trong `.env` thì trả 503 kèm hướng dẫn."""
    try:
        _jwt_secret()
    except RuntimeError as exc:
        logger.error("%s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Máy chủ chưa cấu hình đăng nhập (thiếu JWT_SECRET_KEY trong .env).",
        ) from exc


def _build_token_response(user: User) -> TokenResponse:
    token = create_access_token(
        {
            "sub": str(user.user_id),
            "user_id": int(user.user_id),
            "username": user.username,
            "role": user.role,
        }
    )
    return TokenResponse(access_token=token, token_type="bearer", user=UserResponse.model_validate(user))


def _merge_session_data(db: Session, session_key: str, user_id: int) -> None:
    """Chuyển tương tác/lượt hiển thị của khách sang tài khoản mới (lỗi chỉ ghi log)."""
    try:
        db.query(Interaction).filter(
            Interaction.session_key == session_key,
            Interaction.user_id.is_(None),
        ).update({Interaction.user_id: user_id}, synchronize_session=False)
        db.query(Impression).filter(
            Impression.session_key == session_key,
            Impression.user_id.is_(None),
        ).update({Impression.user_id: user_id}, synchronize_session=False)
        db.commit()
    except Exception:  # noqa: BLE001
        db.rollback()
        logger.exception("Không chuyển được dữ liệu phiên %s sang user_id=%s", session_key, user_id)
    try:
        from ml.profile import merge_session_into_user

        merge_session_into_user(session_key, user_id)
    except Exception:  # noqa: BLE001
        logger.exception("Không làm mới hồ sơ sau khi gộp phiên %s vào user_id=%s", session_key, user_id)


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """Đăng ký tài khoản mới (vai trò `user`), trả JWT và thông tin người dùng."""
    # Kiểm tra cấu hình JWT trước khi lưu, tránh tạo tài khoản rồi mới báo lỗi 500
    ensure_jwt_configured()
    existing = db.scalars(select(User).where(User.username == payload.username)).first()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Tên đăng nhập đã tồn tại.",
        )
    if payload.email:
        email_taken = db.scalars(select(User).where(User.email == payload.email)).first()
        if email_taken is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Email đã được sử dụng.",
            )

    user = User(
        username=payload.username,
        email=payload.email,
        full_name=payload.full_name,
        hashed_password=hash_password(payload.password),
        role="user",
        is_active=True,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Tên đăng nhập hoặc email đã tồn tại.",
        ) from exc
    db.refresh(user)

    session_key = (payload.session_key or "").strip()
    if session_key:
        _merge_session_data(db, session_key, int(user.user_id))

    return _build_token_response(user)


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)) -> TokenResponse:
    """Xác thực username/password, trả JWT mới; khoá tạm 5 phút sau 5 lần sai liên tiếp."""
    ensure_jwt_configured()
    client_ip = request.client.host if request.client else "unknown"
    rate_key = (client_ip, payload.username.strip().lower())
    now = time.monotonic()
    with _LOGIN_FAILURES_LOCK:
        record = _LOGIN_FAILURES.get(rate_key)
        if record and record["locked_until"] > now:
            retry_after = max(1, int(record["locked_until"] - now))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Bạn đã nhập sai quá nhiều lần. Vui lòng thử lại sau {retry_after} giây.",
                headers={"Retry-After": str(retry_after)},
            )
        if record and record["locked_until"] and record["locked_until"] <= now:
            _LOGIN_FAILURES.pop(rate_key, None)

    user = db.scalars(select(User).where(User.username == payload.username)).first()
    if user is None or not verify_password(payload.password, user.hashed_password or ""):
        with _LOGIN_FAILURES_LOCK:
            record = _LOGIN_FAILURES.get(rate_key) or {"count": 0.0, "locked_until": 0.0}
            record["count"] += 1
            if record["count"] >= LOGIN_MAX_FAILURES:
                record["locked_until"] = time.monotonic() + LOGIN_LOCK_SECONDS
            _LOGIN_FAILURES[rate_key] = record
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Tên đăng nhập hoặc mật khẩu không đúng.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not bool(user.is_active):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tài khoản đã bị khoá.",
        )
    with _LOGIN_FAILURES_LOCK:
        _LOGIN_FAILURES.pop(rate_key, None)
    return _build_token_response(user)


@router.get("/me", response_model=UserResponse)
def get_me(current_user: User = Depends(get_current_user)) -> UserResponse:
    """Trả thông tin người dùng đang đăng nhập (không có `hashed_password`)."""
    return UserResponse.model_validate(current_user)
