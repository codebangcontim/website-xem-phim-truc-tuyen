"""Pydantic schemas cho xác thực: đăng ký, đăng nhập, token và thông tin người dùng."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class RegisterRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=64, description="Tên đăng nhập duy nhất.")
    password: str = Field(..., min_length=6, max_length=128, description="Mật khẩu ít nhất 6 ký tự.")
    email: str | None = Field(default=None, max_length=255, description="Email (tuỳ chọn, không trùng).")
    full_name: str | None = Field(default=None, max_length=255)
    session_key: str | None = Field(
        default=None, max_length=64, description="Mã phiên khách cần gộp vào tài khoản mới."
    )

    @field_validator("username")
    @classmethod
    def _clean_username(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Tên đăng nhập phải có ít nhất 3 ký tự.")
        if any(ch.isspace() for ch in cleaned):
            raise ValueError("Tên đăng nhập không được chứa khoảng trắng.")
        return cleaned

    @field_validator("email")
    @classmethod
    def _clean_email(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().lower()
        if not cleaned:
            return None
        if "@" not in cleaned or "." not in cleaned.split("@")[-1]:
            raise ValueError("Email không hợp lệ.")
        return cleaned

    @field_validator("full_name")
    @classmethod
    def _clean_full_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("username")
    @classmethod
    def _strip_username(cls, value: str) -> str:
        return value.strip()


class UserResponse(BaseModel):
    """Thông tin người dùng trả ra ngoài; tuyệt đối không gồm `hashed_password`."""

    model_config = ConfigDict(from_attributes=True)

    user_id: int
    username: str
    email: str | None = None
    full_name: str | None = None
    role: str
    is_active: bool
    created_at: datetime | None = None
    updated_at: datetime | None = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse
