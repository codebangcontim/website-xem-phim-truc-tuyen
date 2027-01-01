"""
Khu quản trị CRUD phim và người dùng bằng SQLAdmin (Task A8 - Trụ cột 3).

- Gắn vào FastAPI tại `/admin` bằng `setup_admin(app)` (gọi trong `backend/main.py`).
- Dùng chung engine/session với phần còn lại của backend (`backend/db/database.py`),
  nên chạy được cả SQLite lẫn PostgreSQL theo `DATABASE_URL` trong `.env`.
- Đăng nhập quản trị dùng tài khoản trong bảng `users` có `role = 'admin'`, mật khẩu
  băm bcrypt (`hashed_password`) và `is_active = True`. Không cần cấu hình
  `ADMIN_USERNAME` / `ADMIN_PASSWORD` trong `.env` nữa. Khi khởi động, nếu CSDL chưa
  có admin đang hoạt động thì `backend/db/admin_bootstrap.py` tự tạo một tài khoản.
- Luật bảo vệ: không cho xoá, hạ vai trò hoặc khoá quản trị viên hoạt động cuối cùng.
- Khoá ký cookie phiên lấy từ `ADMIN_SECRET_KEY` (nếu có), sau đó `JWT_SECRET_KEY`,
  cuối cùng mới sinh ngẫu nhiên.
- Sau khi lưu/sửa/xoá phim, hook `after_model_change` / `after_model_delete`
  cập nhật chỉ mục TF-IDF (`models/tfidf.pkl`) ngay lập tức. Lỗi ở bước này chỉ
  ghi log, không làm hỏng transaction CSDL chính. KHÔNG huấn luyện lại SVD/LightGBM.
"""

from __future__ import annotations

import json
import logging
import os
import re
import secrets
import threading
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode

from fastapi import FastAPI
from jinja2 import ChoiceLoader, FileSystemLoader
from sqladmin import Admin, BaseView, ModelView, expose
from sqladmin.authentication import AuthenticationBackend
from sqladmin.exceptions import ModelValidationError
from sqladmin.filters import BooleanFilter, OperationColumnFilter, StaticValuesFilter
from sqlalchemy import case, delete, func, select, update
from starlette.datastructures import URL
from starlette.requests import Request
from markupsafe import Markup, escape
from starlette.responses import PlainTextResponse, RedirectResponse, Response
from wtforms import FloatField, PasswordField, SelectField, SelectMultipleField, StringField

from backend.auth.admin_session import (
    SESSION_COOKIE,
    SESSION_MAX_AGE,
    check_admin_login,
)
from backend.auth.security import hash_password, verify_password

from backend.db import database
from backend.db.database import get_engine, get_session_factory
from backend.db.models import Impression, Interaction, Movie, MovieDraft, User, utc_now

logger = logging.getLogger("cinematch.admin")

# Thư mục mẫu HTML ghi đè (chỉ đổi chữ hiển thị, không đụng SQLAdmin gốc)
ADMIN_TEMPLATES_DIR = Path(__file__).resolve().parent / "admin_templates"


# ---------------------------------------------------------------------------
# Xác thực quản trị
# ---------------------------------------------------------------------------
def _admin_session_secret() -> str:
    """Khoá ký cookie phiên `/admin`: ưu tiên ADMIN_SECRET_KEY, rồi JWT_SECRET_KEY."""
    database._load_dotenv_once()
    for key in ("ADMIN_SECRET_KEY", "JWT_SECRET_KEY"):
        value = os.getenv(key, "").strip()
        if value:
            return value
    logger.warning(
        "A8: Chưa có ADMIN_SECRET_KEY/JWT_SECRET_KEY - dùng khoá phiên tạm; "
        "đăng nhập lại sau khi khởi động lại server."
    )
    return secrets.token_urlsafe(32)


def _find_active_admin(username: str) -> User | None:
    """Tìm tài khoản quản trị đang hoạt động theo tên đăng nhập."""
    db_session = get_session_factory()()
    try:
        user = db_session.scalars(select(User).where(User.username == username)).first()
        if user is None or user.role != "admin" or not bool(user.is_active):
            return None
        return user
    finally:
        db_session.close()


def _current_admin_username(request: Request) -> str:
    """Tên quản trị viên đang đăng nhập (lấy từ phiên)."""
    try:
        name = request.session.get("admin_username")
        if name:
            return str(name)
    except Exception:
        pass
    return "admin"


def _active_admin_count(db_session, exclude_user_id: int | None = None) -> int:
    """Số quản trị viên đang hoạt động, có thể trừ một tài khoản đang xét."""
    stmt = (
        select(func.count())
        .select_from(User)
        .where(User.role == "admin", User.is_active.is_(True))
    )
    if exclude_user_id is not None:
        stmt = stmt.where(User.user_id != exclude_user_id)
    return int(db_session.scalar(stmt) or 0)


LAST_ADMIN_MESSAGE = "Không thể xoá quản trị viên cuối cùng của hệ thống."
LAST_ADMIN_ROLE_MESSAGE = (
    "Không thể hạ vai trò hoặc khoá quản trị viên cuối cùng của hệ thống."
)


# Giới hạn đăng nhập sai liên tiếp cho /admin/login (trong bộ nhớ, theo IP + username)
LOGIN_MAX_FAILURES = 5
LOGIN_LOCK_SECONDS = 300
_LOGIN_FAILURES: dict[tuple[str, str], dict[str, float]] = {}
_LOGIN_FAILURES_LOCK = threading.Lock()


def reset_admin_login_rate_limit() -> None:
    """Xoá bộ đếm đăng nhập sai (dùng cho kiểm thử)."""
    with _LOGIN_FAILURES_LOCK:
        _LOGIN_FAILURES.clear()


class AdminAuth(AuthenticationBackend):
    """Đăng nhập `/admin` bằng tài khoản `role='admin'` trong bảng `users`."""

    async def login(self, request: Request) -> Response | bool:
        form = await request.form()
        given_username = str(form.get("username") or "").strip()
        given_password = str(form.get("password") or "")

        client_ip = request.client.host if request.client else "unknown"
        rate_key = (client_ip, given_username.lower())
        now = time.monotonic()
        with _LOGIN_FAILURES_LOCK:
            record = _LOGIN_FAILURES.get(rate_key)
            if record and record["locked_until"] > now:
                retry_after = max(1, int(record["locked_until"] - now))
                return PlainTextResponse(
                    f"Bạn đã nhập sai quá nhiều lần. Vui lòng thử lại sau {retry_after} giây.",
                    status_code=429,
                    headers={"Retry-After": str(retry_after)},
                )
            if record and record["locked_until"] and record["locked_until"] <= now:
                _LOGIN_FAILURES.pop(rate_key, None)

        # Chấp nhận cả tài khoản quản trị trong bảng users (role='admin') lẫn
        # tài khoản ADMIN_USERNAME/ADMIN_PASSWORD trong .env (hàm dùng chung với
        # phần API / trang Hệ thống React, đọc session["admin_user"]).
        session_data = check_admin_login(given_username, given_password)
        if session_data:
            username = str(session_data.get("admin_user") or given_username)
            user_id = session_data.get("admin_user_id")
            if user_id is None:
                db_session = get_session_factory()()
                try:
                    row = db_session.scalars(
                        select(User).where(User.username == username)
                    ).first()
                    if row is not None:
                        user_id = int(row.user_id)
                finally:
                    db_session.close()
            with _LOGIN_FAILURES_LOCK:
                _LOGIN_FAILURES.pop(rate_key, None)
            if user_id is not None:
                request.session["admin_user_id"] = int(user_id)
            request.session["admin_username"] = username
            request.session["admin_user"] = username
            return True

        with _LOGIN_FAILURES_LOCK:
            record = _LOGIN_FAILURES.get(rate_key) or {"count": 0.0, "locked_until": 0.0}
            record["count"] += 1
            if record["count"] >= LOGIN_MAX_FAILURES:
                record["locked_until"] = time.monotonic() + LOGIN_LOCK_SECONDS
            _LOGIN_FAILURES[rate_key] = record
        return False

    async def logout(self, request: Request) -> Response | bool:
        request.session.clear()
        return True

    async def authenticate(self, request: Request) -> Response | bool:
        user_id = request.session.get("admin_user_id")
        if not user_id:
            return False
        db_session = get_session_factory()()
        try:
            user = db_session.get(User, int(user_id))
            if user is None or user.role != "admin" or not bool(user.is_active):
                return False
            return True
        except Exception:
            return False
        finally:
            db_session.close()


# ---------------------------------------------------------------------------
# Tiện ích cho MovieAdmin
# ---------------------------------------------------------------------------
def _clean_text(value: object) -> str:
    """`None`/rỗng -> chuỗi rỗng; còn lại ép về chuỗi đã bỏ khoảng trắng hai đầu."""
    if value is None:
        return ""
    return str(value).strip()


def _clean_int(value: object) -> int | None:
    """Đổi sang số nguyên; rỗng/không hợp lệ -> `None`."""
    if value is None or value == "":
        return None
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def _normalize_youtube_id(value: object) -> str | None:
    """Nhận link YouTube hoặc mã video, trả về mã video 11 ký tự; rỗng/không hợp lệ -> None."""
    from urllib.parse import parse_qs, urlparse

    text = _clean_text(value)
    if not text:
        return None

    parsed = urlparse(text if "://" in text else f"https://{text}")
    host = (parsed.netloc or "").lower()
    if host.endswith("youtu.be"):
        candidate = parsed.path.lstrip("/").split("/")[0]
        if re.fullmatch(r"[A-Za-z0-9_-]{11}", candidate):
            return candidate
    if "youtube.com" in host or "youtube-nocookie.com" in host:
        if parsed.path.startswith(("/embed/", "/shorts/", "/live/", "/v/")):
            candidate = parsed.path.split("/")[2] if len(parsed.path.split("/")) > 2 else ""
            if re.fullmatch(r"[A-Za-z0-9_-]{11}", candidate):
                return candidate
        candidate = (parse_qs(parsed.query).get("v") or [""])[0]
        if re.fullmatch(r"[A-Za-z0-9_-]{11}", candidate):
            return candidate

    if re.fullmatch(r"[A-Za-z0-9_-]{11}", text):
        return text
    return None


def _movie_to_dict(movie: Movie) -> dict[str, object]:
    """Chuyển ORM `Movie` thành dict đúng các trường `ml/content.py` cần."""
    return {
        "movie_id": int(movie.movie_id),
        "title": _clean_text(movie.title),
        "genres": _clean_text(movie.genres),
        "genres_all": _clean_text(movie.genres_all),
        "keywords": _clean_text(movie.keywords),
        "overview": _clean_text(movie.overview),
        "director": _clean_text(movie.director),
        "cast": _clean_text(movie.cast),
        "tags_text": _clean_text(movie.tags_text),
        "year": _clean_int(movie.year),
    }


def _format_text(value: object) -> str:
    """Hiển thị an toàn trong bảng quản trị (tránh chữ `None`)."""
    return _clean_text(value)


def _mask_email(value: object) -> str:
    """Che bớt email ở danh sách người dùng (CSDL vẫn lưu nguyên vẹn)."""
    text = _clean_text(value)
    if not text:
        return ""
    if "@" in text:
        local, domain = text.split("@", 1)
        keep = local[:3] if len(local) > 3 else local[:1]
        return f"{keep}***@{domain}"
    return f"{text[:2]}***" if len(text) > 2 else "***"


def _mask_full_name(value: object) -> str:
    """Che bớt họ tên ở danh sách người dùng: giữ chữ đầu, phần sau thay bằng ***."""
    text = _clean_text(value)
    if not text:
        return ""
    parts = text.split()
    if len(parts) == 1:
        first = parts[0]
        return f"{first[:2]}***" if len(first) > 2 else "***"
    return f"{parts[0]} ***"


# Thể loại chuẩn hiển thị trong biểu mẫu thêm/sửa phim (nhãn tiếng Việt)
_FORM_GENRE_CODES: list[str] = [
    "Action",
    "Adventure",
    "Animation",
    "Children",
    "Comedy",
    "Crime",
    "Documentary",
    "Drama",
    "Family",
    "Fantasy",
    "Film-Noir",
    "History",
    "Horror",
    "IMAX",
    "Music",
    "Musical",
    "Mystery",
    "Romance",
    "Sci-Fi",
    "Thriller",
    "TV Movie",
    "War",
    "Western",
]


def _genre_choices() -> list[tuple[str, str]]:
    """Lựa chọn thể loại cho ô tick: chuẩn (tiếng Việt) + thể loại mới đã có trong kho."""
    choices: list[tuple[str, str]] = [
        (code, GENRE_LABELS_VI.get(code, code)) for code in _FORM_GENRE_CODES
    ]
    known = {code.casefold() for code, _ in choices} | {
        name.casefold() for name in GENRE_LABELS_VI
    }
    extras: set[str] = set()
    try:
        db_session = get_session_factory()()
        try:
            rows = db_session.scalars(
                select(Movie.genres).where(Movie.genres.is_not(None)).distinct()
            ).all()
        finally:
            db_session.close()
        for raw in rows:
            for part in str(raw or "").split("|"):
                name = part.strip()
                if name and name.casefold() not in known:
                    extras.add(name)
    except Exception:
        logger.exception("Không đọc được danh sách thể loại hiện có trong CSDL")
    for name in sorted(extras, key=lambda s: s.casefold()):
        choices.append((name, name))
    return choices


def _canonical_genre_name(value: object) -> str:
    """Đổi nhãn tiếng Việt / mã tiếng Anh về mã chuẩn; tên mới giữ nguyên."""
    name = _clean_text(value)
    if not name:
        return ""
    low = name.casefold()
    for code in _FORM_GENRE_CODES:
        if low == code.casefold() or low == GENRE_LABELS_VI.get(code, code).casefold():
            return code
    for code, label in GENRE_LABELS_VI.items():
        if low == code.casefold() or low == label.casefold():
            return code
    return name


class GenreCheckboxWidget:
    """Vẽ ô tick chọn nhiều thể loại với nhãn tiếng Việt."""

    def __call__(self, field, **kwargs):
        selected = [str(v) for v in (field.data or [])]
        choices = list(field.choices or [])
        known = {str(value) for value, _ in choices}
        for value in selected:
            if value not in known:
                choices.append((value, value))
                known.add(value)
        parts = ['<div style="display:flex;flex-wrap:wrap;gap:8px 18px;">']
        for value, label in choices:
            value_str = str(value)
            checked = " checked" if value_str in selected else ""
            parts.append(
                '<label class="form-check form-check-inline" style="margin-right:0;">'
                f'<input class="form-check-input" type="checkbox" name="{escape(field.name)}" '
                f'value="{escape(value_str)}"{checked}> '
                f'<span class="form-check-label">{escape(label)}</span></label>'
            )
        parts.append("</div>")
        return Markup("".join(parts))


class GenresCheckboxField(SelectMultipleField):
    """Trường thể loại: nhận `Action|Drama` từ CSDL và trả về danh sách mã đã chọn."""

    widget = GenreCheckboxWidget()

    def __init__(self, label=None, validators=None, coerce=str, choices=None, **kwargs):
        super().__init__(
            label=label,
            validators=validators,
            coerce=coerce,
            choices=choices or [],
            validate_choice=False,
            **kwargs,
        )

    def process_data(self, value):
        if isinstance(value, str):
            self.data = [p.strip() for p in value.split("|") if p.strip()]
        elif value:
            self.data = [str(v) for v in value]
        else:
            self.data = []

    def process_formdata(self, valuelist):
        items: list[str] = []
        for raw in valuelist or []:
            for part in str(raw).split("|"):
                name = part.strip()
                if name and name not in items:
                    items.append(name)
        self.data = items


# Múi giờ Việt Nam (UTC+7) để hiển thị thời gian trên /admin
VN_TZ = timezone(timedelta(hours=7))


def _format_vn_time(value: datetime | None) -> str:
    """Đổi thời gian UTC trong CSDL sang giờ Việt Nam, dạng `dd/mm/YYYY HH:MM`."""
    if value is None:
        return ""
    if value.tzinfo is None:
        # SQLite lưu mất timezone: coi giá trị là UTC
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(VN_TZ).strftime("%d/%m/%Y %H:%M")


def _display_iso_time(value: object) -> str:
    """Đổi chuỗi thời gian ISO (trạng thái huấn luyện) sang giờ Việt Nam để hiển thị."""
    if not value:
        return ""
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return str(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(VN_TZ).strftime("%d/%m/%Y %H:%M")


# Từ điển thể loại Anh -> Việt, CHỈ dùng lúc hiển thị trên `/admin`.
# Không ghi vào CSDL; giá trị gốc trong `movies` và `ml/content.py` giữ nguyên tiếng Anh.
GENRE_LABELS_VI: dict[str, str] = {
    "Action": "Hành động",
    "Adventure": "Phiêu lưu",
    "Animation": "Hoạt hình",
    "Children": "Thiếu nhi",
    "Comedy": "Hài",
    "Crime": "Tội phạm",
    "Documentary": "Tài liệu",
    "Drama": "Chính kịch",
    "Family": "Gia đình",
    "Fantasy": "Kỳ ảo",
    "Film-Noir": "Phim đen (Noir)",
    "History": "Lịch sử",
    "Horror": "Kinh dị",
    "IMAX": "IMAX",
    "Music": "Âm nhạc",
    "Musical": "Nhạc kịch",
    "Mystery": "Bí ẩn",
    "Romance": "Lãng mạn",
    "Sci-Fi": "Khoa học viễn tưởng",
    "Science Fiction": "Khoa học viễn tưởng",
    "TV Movie": "Phim truyền hình",
    "Thriller": "Giật gân",
    "War": "Chiến tranh",
    "Western": "Cao bồi (Western)",
    # Một số thể loại TMDB thường gặp thêm
    "Action & Adventure": "Hành động & Phiêu lưu",
    "Kids": "Thiếu nhi",
    "News": "Thời sự",
    "Reality": "Thực tế",
    "Sci-Fi & Fantasy": "Khoa học viễn tưởng & Kỳ ảo",
    "Soap": "Phim dài kỳ",
    "Talk": "Trò chuyện",
    "War & Politics": "Chiến tranh & Chính trị",
    "Short": "Phim ngắn",
    "Unknown": "Không rõ",
}

# Bản tra không phân biệt hoa/thường, bỏ khoảng trắng thừa
_GENRE_LOOKUP_VI: dict[str, str] = {k.casefold(): v for k, v in GENRE_LABELS_VI.items()}


def _translate_genres(value: object) -> str:
    """Dịch chuỗi thể loại (`A|B` hoặc `A, B`) sang tiếng Việt để hiển thị.

    - `None`/rỗng -> chuỗi rỗng.
    - Tách theo `|` hoặc `,`, bỏ khoảng trắng thừa.
    - Thể loại lạ (không có trong từ điển) giữ nguyên bản gốc.
    - Chỉ dùng cho hiển thị; không làm thay đổi dữ liệu lưu trong CSDL.
    """
    text = _clean_text(value)
    if not text:
        return ""
    parts = [part.strip() for part in text.replace(",", "|").split("|")]
    translated = [
        _GENRE_LOOKUP_VI.get(part.casefold(), part) for part in parts if part
    ]
    return ", ".join(translated)


# ---------------------------------------------------------------------------
# Dịch nhãn giao diện `/admin` (chỉ lúc hiển thị)
# ---------------------------------------------------------------------------
# Khóa là chuỗi gốc tiếng Anh trong mẫu SQLAdmin (giữ nguyên `%(... )s`), chỉ đổi bản dịch.
ADMIN_LABELS_VI: dict[str, str] = {
    # Danh sách / phân trang
    "Actions": "Hành động",
    "Delete selected items": "Xoá mục đã chọn",
    "Search": "Tìm kiếm",
    "Select all": "Chọn tất cả",
    "Select item": "Chọn mục",
    "View": "Xem",
    "Edit": "Sửa",
    "Delete": "Xoá",
    "Showing %(start)s to %(end)s of %(count)s items": "Hiển thị %(start)s–%(end)s trên tổng %(count)s mục",
    "prev": "Trước",
    "next": "Sau",
    "Show": "Hiển thị",
    "%(size)s / Page": "%(size)s / trang",
    "Filters": "Bộ lọc",
    "Apply Filter": "Áp dụng",
    "Clear filter": "Xoá bộ lọc",
    "Export": "Xuất dữ liệu",
    "New %(name)s": "Thêm %(name)s",
    "You are not authorized to view these records.": "Bạn không có quyền xem các bản ghi này.",
    # Tạo / sửa / chi tiết
    "Edit %(name)s": "Sửa %(name)s",
    "Cancel": "Huỷ",
    "Save": "Lưu",
    "Save and continue editing": "Lưu và tiếp tục sửa",
    "Save and add another": "Lưu và thêm mới",
    "Save as new": "Lưu thành bản mới",
    "Column": "Trường",
    "Value": "Giá trị",
    "Go Back": "Quay lại",
    # Đăng nhập / đăng xuất
    "Login": "Đăng nhập",
    "Login to %(title)s": "Đăng nhập %(title)s",
    "Logout": "Đăng xuất",
    "Username": "Tên đăng nhập",
    "Password": "Mật khẩu",
    "Enter username": "Nhập tên đăng nhập",
    "Language": "Ngôn ngữ",
    "Invalid credentials.": "Sai tên đăng nhập hoặc mật khẩu.",
    # Hộp thoại / thông báo
    "Please confirm": "Xác nhận",
    "This will permanently delete %(name)s %(pk)s?": "Xoá vĩnh viễn %(name)s %(pk)s?",
    "The request failed": "Yêu cầu thất bại",
    "Close": "Đóng",
    "Done": "Xong",
    "Yes": "Có",
    # Nhập / xuất CSV
    "Import CSV": "Nhập CSV",
    "Choose CSV file": "Chọn tệp CSV",
    "No file selected": "Chưa chọn tệp",
    "Import": "Nhập",
    "Import progress": "Tiến độ nhập",
    "Import result": "Kết quả nhập",
    "Missed rows": "Dòng bị bỏ qua",
    "Refresh list": "Tải lại danh sách",
    "Skip invalid rows and continue import": "Bỏ qua dòng lỗi và tiếp tục nhập",
    "Download CSV": "Tải CSV",
    "Download TXT": "Tải TXT",
    "%(processed)s/%(total)s rows processed": "Đã xử lý %(processed)s/%(total)s dòng",
    "%(imported)s imported, %(skipped)s skipped, %(processed)s/%(total)s rows processed": (
        "Đã nhập %(imported)s, bỏ qua %(skipped)s, xử lý %(processed)s/%(total)s dòng"
    ),
    "%(imported)s imported, %(skipped)s skipped, %(processed)s/%(total)s rows processed - saving valid rows... (%(seconds)ss)": (
        "Đã nhập %(imported)s, bỏ qua %(skipped)s, xử lý %(processed)s/%(total)s dòng - đang lưu các dòng hợp lệ... (%(seconds)ss)"
    ),
}


def _vi_gettext(message: object, **variables: object) -> str:
    """Hàm `_()` cho mẫu SQLAdmin: dịch nhãn theo từ điển, giữ nguyên nếu chưa có."""
    text = str(message)
    translated = ADMIN_LABELS_VI.get(text, text)
    if variables:
        try:
            return translated % variables
        except (KeyError, TypeError, ValueError):
            return translated
    return translated


def _vi_ngettext(singular: object, plural: object, n: int, **variables: object) -> str:
    """Bản dịch số ít/số nhiều cho mẫu có dùng `ngettext`."""
    text = singular if n == 1 else plural
    return _vi_gettext(text, **variables)


def vi_text(message: object) -> str:
    """Dịch một chuỗi hiển thị (dùng cho thông báo lỗi truyền từ Python)."""
    return ADMIN_LABELS_VI.get(str(message), str(message))


# ---------------------------------------------------------------------------
# Bộ lọc tiếng Việt (chỉ đổi nhãn hiển thị, giữ nguyên cách lọc)
# ---------------------------------------------------------------------------
_OPERATION_LABELS_VI: dict[str, str] = {
    "contains": "Chứa",
    "equals": "Bằng",
    "starts_with": "Bắt đầu bằng",
    "ends_with": "Kết thúc bằng",
    "greater_than": "Lớn hơn",
    "less_than": "Nhỏ hơn",
}


class ViOperationFilter(OperationColumnFilter):
    """OperationColumnFilter với nhãn phép so sánh tiếng Việt, icon và chú thích.

    - `operations`: giới hạn danh sách phép so sánh phù hợp với từng cột
      (vd cột thể loại chỉ cần 'contains', cột số chỉ cần so sánh lớn/nhỏ/bằng).
    - `operation_labels`: đổi nhãn phép so sánh cho riêng cột này
      (vd year: greater_than -> 'Sau năm', vote_average: greater_than -> 'Cao hơn').
    - `placeholder`: gợi ý nhập liệu hiển thị trong ô giá trị.
    """

    def __init__(
        self,
        column: object,
        title: str | None = None,
        parameter_name: str | None = None,
        icon: str = "",
        help_text: str = "",
        operations: list[str] | None = None,
        operation_labels: dict[str, str] | None = None,
        placeholder: str = "",
    ) -> None:
        super().__init__(column, title=title, parameter_name=parameter_name)  # type: ignore[arg-type]
        self.icon = icon
        self.help_text = help_text
        self._allowed_operations = operations
        self._operation_labels = operation_labels or {}
        self.placeholder = placeholder or "Nhập giá trị"

    def get_operation_options(self, column_obj: object) -> list[tuple[str, str]]:
        options = super().get_operation_options(column_obj)  # type: ignore[arg-type]
        result: list[tuple[str, str]] = []
        for value, label in options:
            if self._allowed_operations is not None and value not in self._allowed_operations:
                continue
            if value in self._operation_labels:
                label = self._operation_labels[value]
            else:
                label = _OPERATION_LABELS_VI.get(value, label)
            result.append((value, label))
        return result


class ViBooleanFilter(BooleanFilter):
    """BooleanFilter với nhãn Tất cả / Có / Không, icon và chú thích."""

    def __init__(
        self,
        column: object,
        title: str | None = None,
        parameter_name: str | None = None,
        icon: str = "",
        help_text: str = "",
        **kwargs: object,
    ) -> None:
        super().__init__(column, title=title, parameter_name=parameter_name, **kwargs)  # type: ignore[arg-type]
        self.icon = icon
        self.help_text = help_text

    async def lookups(self, request: Request, model: object, run_query: object) -> list[tuple[str, str]]:
        return [("all", "Tất cả"), ("true", "Có"), ("false", "Không")]


class ViStaticValuesFilter(StaticValuesFilter):
    """StaticValuesFilter với nhãn 'Tất cả' tiếng Việt, icon và chú thích."""

    def __init__(
        self,
        column: object,
        values: list[tuple[str, str]],
        title: str | None = None,
        parameter_name: str | None = None,
        icon: str = "",
        help_text: str = "",
        **kwargs: object,
    ) -> None:
        super().__init__(column, values, title=title, parameter_name=parameter_name, **kwargs)  # type: ignore[arg-type]
        self.icon = icon
        self.help_text = help_text

    async def lookups(self, request: Request, model: object, run_query: object) -> list[tuple[str, str]]:
        return [("__all", "Tất cả")] + list(self.values)


# ---------------------------------------------------------------------------
# ModelView: Phim
# ---------------------------------------------------------------------------
class MovieAdmin(ModelView, model=Movie):
    """CRUD phim; lưu/xoá xong cập nhật chỉ mục TF-IDF ngay lập tức."""

    name = "Phim"
    name_plural = "Phim"
    icon = "fa-solid fa-film"
    page_size = 50

    # movie_id nhập tay khi tạo phim (không tự tăng, khớp MovieLens)
    form_include_pk = True

    column_list = [
        Movie.movie_id,
        Movie.title,
        Movie.year,
        Movie.genres_all,
        Movie.director,
        Movie.runtime,
        Movie.vote_average,
        Movie.updated_at,
    ]
    column_searchable_list = [
        Movie.movie_id,
        Movie.title,
        Movie.director,
        Movie.cast,
        Movie.keywords,
        Movie.genres_all,
    ]
    column_filters = [
        ViOperationFilter(
            Movie.title,
            title="Tên phim",
            icon="fa-solid fa-film",
            help_text="Tìm tên phim chứa cụm từ bạn nhập.",
            operations=["contains", "equals", "starts_with"],
            operation_labels={"contains": "Chứa", "equals": "Bằng chính xác", "starts_with": "Bắt đầu bằng"},
            placeholder="Nhập tên phim",
        ),
        ViOperationFilter(
            Movie.movie_id,
            title="Mã phim",
            icon="fa-solid fa-hashtag",
            help_text="Nhập mã phim chính xác hoặc lọc theo khoảng mã phim.",
            operations=["equals", "greater_than", "less_than"],
            operation_labels={"equals": "Bằng mã", "greater_than": "Lớn hơn mã", "less_than": "Nhỏ hơn mã"},
            placeholder="Nhập mã phim",
        ),
        ViOperationFilter(
            Movie.year,
            title="Năm phát hành",
            icon="fa-solid fa-calendar-days",
            help_text="Lọc theo năm phát hành. Chọn 'Sau năm' 2000 để tìm phim từ sau năm 2000, 'Trước năm' 1990 để tìm phim cũ hơn, 'Đúng năm' để tìm đúng một năm.",
            operation_labels={"equals": "Đúng năm", "greater_than": "Sau năm", "less_than": "Trước năm"},
            placeholder="Nhập năm (vd: 2000)",
        ),
        ViOperationFilter(
            Movie.vote_average,
            title="Điểm đánh giá",
            icon="fa-solid fa-star",
            help_text="Điểm trung bình từ 0 đến 10. Chọn 'Cao hơn' 7 để tìm phim được đánh giá cao, 'Thấp hơn' 5 để tìm phim điểm thấp.",
            operation_labels={"equals": "Bằng", "greater_than": "Cao hơn", "less_than": "Thấp hơn"},
            placeholder="Nhập điểm 0–10 (vd: 7)",
        ),
        ViOperationFilter(
            Movie.runtime,
            title="Thời lượng (phút)",
            icon="fa-solid fa-clock",
            help_text="Thời lượng phim tính bằng phút. Chọn 'Dài hơn' 120 để tìm phim dài hơn 2 giờ, 'Ngắn hơn' 90 để tìm phim ngắn.",
            operation_labels={"equals": "Bằng", "greater_than": "Dài hơn", "less_than": "Ngắn hơn"},
            placeholder="Nhập số phút (vd: 120)",
        ),
        ViOperationFilter(
            Movie.genres_all,
            title="Thể loại",
            icon="fa-solid fa-tags",
            help_text="Nhập mã thể loại tiếng Anh để lọc, ví dụ Family, Drama, Comedy hoặc Action.",
            operations=["contains"],
            operation_labels={"contains": "Có thể loại"},
            placeholder="Nhập thể loại (vd: Family)",
        ),
        ViBooleanFilter(
            Movie.adult,
            title="Phim người lớn",
            icon="fa-solid fa-triangle-exclamation",
            help_text="Chọn 'Không' để ẩn phim dành cho người lớn; chọn 'Có' để chỉ hiện các phim đó.",
        ),
        ViBooleanFilter(
            Movie.tmdb_matched,
            title="Khớp TMDB",
            icon="fa-solid fa-link",
            help_text="'Có' = phim đã khớp dữ liệu TMDB; 'Không' = phim chưa khớp, thông tin có thể chưa đầy đủ.",
        ),
    ]
    column_sortable_list = [
        Movie.movie_id,
        Movie.title,
        Movie.year,
        Movie.vote_average,
        Movie.vote_count,
        Movie.popularity,
        Movie.runtime,
        Movie.created_at,
    ]
    column_default_sort = [(Movie.movie_id, True)]
    # SQLAdmin 0.34 chưa có converter cho kiểu Float -> dùng FloatField của WTForms
    form_overrides = {
        Movie.runtime: FloatField,
        Movie.popularity: FloatField,
        Movie.vote_average: FloatField,
    }
    # Biểu mẫu chỉ gồm các ô quản trị viên cần nhập, xếp theo nhóm ở create/edit.html.
    # Các cột kỹ thuật (genres_all, tmdb_genres, tags_text, tmdb_matched) được tự xử lý.
    form_columns = [
        Movie.movie_id,
        Movie.title,
        Movie.year,
        Movie.genres,
        Movie.runtime,
        Movie.vote_average,
        Movie.adult,
        Movie.overview,
        Movie.director,
        Movie.cast,
        Movie.poster_path,
        Movie.trailer_id,
        Movie.keywords,
        Movie.popularity,
        Movie.vote_count,
        Movie.tmdb_id,
        Movie.imdb_id,
    ]
    # Gợi ý ngắn dưới từng ô trong biểu mẫu thêm/sửa phim
    form_args = {
        "movie_id": {
            "description": "Tự động điền theo mã lớn nhất + 1, không cần nhập.",
        },
        "title": {
            "description": "Tên phim hiển thị trên trang chủ và trang chi tiết.",
        },
        "year": {
            "description": "Năm phát hành, ví dụ 2026.",
        },
        "runtime": {
            "description": "Thời lượng tính bằng phút, ví dụ 120.",
        },
        "vote_average": {
            "description": "Điểm trung bình từ 0 đến 10. Để trống sẽ hiển thị 4.0 khi chưa có đánh giá.",
        },
        "adult": {
            "description": "Tick nếu là phim người lớn (18+); phim bị ẩn với tài khoản chưa cho phép.",
        },
        "cast": {
            "description": "Nhiều diễn viên cách nhau bằng dấu phẩy.",
        },
        "poster_path": {
            "description": (
                "Dán link ảnh poster đầy đủ (https://...) hoặc đường dẫn TMDB dạng /abc.jpg. "
                "Để trống: hệ thống tự tìm poster theo tên phim."
            ),
        },
        "trailer_id": {
            "description": (
                "Dán link YouTube của trailer hoặc mã video 11 ký tự (ví dụ dQw4w9WgXcQ). "
                "Để trống: trang phim chỉ có nút tìm trailer trên YouTube."
            ),
        },
        "keywords": {
            "description": "Từ khoá nội dung, cách nhau bằng dấu phẩy. Giúp gợi ý và tìm kiếm theo nội dung tốt hơn.",
        },
        "tmdb_id": {
            "description": "Không bắt buộc. Nhập mã TMDB thì phim tự được đánh dấu 'Khớp TMDB'.",
        },
        "imdb_id": {
            "description": "Không bắt buộc.",
        },
        "popularity": {
            "description": "Không bắt buộc.",
        },
        "vote_count": {
            "description": "Không bắt buộc.",
        },
    }
    # Thể loại chỉ dịch sang tiếng Việt lúc hiển thị (không sửa dữ liệu gốc)
    column_formatters = {
        Movie.genres: lambda m, a: _translate_genres(m.genres),
        Movie.genres_all: lambda m, a: _translate_genres(m.genres_all),
        Movie.tmdb_genres: lambda m, a: _translate_genres(m.tmdb_genres),
        Movie.director: lambda m, a: _format_text(m.director),
        Movie.runtime: lambda m, a: "" if m.runtime is None else f"{m.runtime:g}",
        Movie.vote_average: lambda m, a: "" if m.vote_average is None else f"{m.vote_average:.2f}",
    }
    # Trang chi tiết phim: cùng thứ tự trường, cùng cách hiện giá trị cho mọi phim
    column_details_list = [
        Movie.movie_id,
        Movie.title,
        Movie.year,
        Movie.genres,
        Movie.genres_all,
        Movie.tmdb_genres,
        Movie.director,
        Movie.cast,
        Movie.runtime,
        Movie.overview,
        Movie.keywords,
        Movie.tags_text,
        Movie.vote_average,
        Movie.vote_count,
        Movie.popularity,
        Movie.adult,
        Movie.tmdb_matched,
        Movie.tmdb_id,
        Movie.imdb_id,
        Movie.poster_path,
        Movie.trailer_id,
        Movie.created_at,
        Movie.updated_at,
    ]
    column_formatters_detail = {
        Movie.movie_id: lambda m, a: str(m.movie_id),
        Movie.title: lambda m, a: _format_text(m.title) or "—",
        Movie.year: lambda m, a: "—" if m.year is None else str(m.year),
        Movie.genres: lambda m, a: _translate_genres(m.genres) or "—",
        Movie.genres_all: lambda m, a: _translate_genres(m.genres_all) or "—",
        Movie.tmdb_genres: lambda m, a: _translate_genres(m.tmdb_genres) or "—",
        Movie.director: lambda m, a: _format_text(m.director) or "—",
        Movie.cast: lambda m, a: _format_text(m.cast) or "—",
        Movie.runtime: lambda m, a: "—" if m.runtime is None else f"{m.runtime:g}",
        Movie.overview: lambda m, a: _format_text(m.overview) or "—",
        Movie.keywords: lambda m, a: _format_text(m.keywords) or "—",
        Movie.tags_text: lambda m, a: _format_text(m.tags_text) or "—",
        Movie.vote_average: lambda m, a: "—" if m.vote_average is None else f"{m.vote_average:.2f}",
        Movie.vote_count: lambda m, a: "—" if m.vote_count is None else f"{m.vote_count:,}",
        Movie.popularity: lambda m, a: "—" if m.popularity is None else f"{m.popularity:.2f}",
        Movie.adult: lambda m, a: "Có" if m.adult else "Không",
        Movie.tmdb_matched: lambda m, a: "Có" if m.tmdb_matched else "Không",
        Movie.tmdb_id: lambda m, a: "—" if m.tmdb_id is None else str(m.tmdb_id),
        Movie.imdb_id: lambda m, a: "—" if m.imdb_id is None else str(m.imdb_id),
        Movie.poster_path: lambda m, a: _format_text(m.poster_path) or "—",
        Movie.trailer_id: lambda m, a: _format_text(m.trailer_id) or "—",
        Movie.created_at: lambda m, a: _format_vn_time(m.created_at),
        Movie.updated_at: lambda m, a: _format_vn_time(m.updated_at),
    }
    column_labels = {
        "movie_id": "Mã phim",
        "title": "Tiêu đề",
        "year": "Năm",
        "genres": "Thể loại",
        "genres_all": "Thể loại (gộp)",
        "director": "Đạo diễn",
        "cast": "Diễn viên",
        "runtime": "Thời lượng (phút)",
        "vote_average": "Điểm trung bình",
        "vote_count": "Số phiếu",
        "popularity": "Độ phổ biến",
        "overview": "Tóm tắt",
        "keywords": "Từ khoá",
        "tags_text": "Thẻ",
        "poster_path": "Đường dẫn ảnh",
        "trailer_id": "Mã trailer YouTube",
        "is_custom": "Phim thêm từ quản trị",
        "tmdb_id": "TMDB ID",
        "imdb_id": "IMDb ID",
        "tmdb_genres": "Thể loại TMDB",
        "tmdb_matched": "Khớp TMDB",
        "adult": "Người lớn",
        "created_at": "Tạo lúc",
        "updated_at": "Cập nhật lúc",
    }

    async def scaffold_form(self, rules=None):
        """Ô thể loại dạng tick chọn tiếng Việt + ô thêm thể loại mới."""
        base_form = await super().scaffold_form(rules)
        genre_choices = _genre_choices()

        class _MovieAdminForm(base_form):  # type: ignore[misc, valid-type]
            genres = GenresCheckboxField(
                label="Thể loại",
                choices=genre_choices,
                description=(
                    "Chọn một hoặc nhiều thể loại (nhãn tiếng Việt, lưu mã gốc trong kho). "
                    "Muốn thêm thể loại mới thì nhập ở ô bên dưới."
                ),
            )
            new_genres = StringField(
                "Thêm thể loại mới",
                description=(
                    "Nhập tên thể loại mới, cách nhau bằng dấu phẩy nếu thêm nhiều. "
                    "Thể loại mới được lưu cùng các thể loại đã chọn và lần sau có sẵn để chọn."
                ),
                render_kw={"class": "form-control", "placeholder": "Ví dụ: Anime, Hài gia đình"},
            )

        _MovieAdminForm.__name__ = base_form.__name__
        return _MovieAdminForm

    async def list_context(self, request: Request) -> dict[str, object]:
        return {
            "title": "Danh sách phim",
            "subtitle": "Tìm kiếm, lọc, thêm, sửa hoặc xoá phim trong kho. Lưu hoặc xoá sẽ tự cập nhật chỉ mục TF-IDF.",
            "drafts": _draft_rows(),
        }

    async def create_context(self, request: Request) -> dict[str, object]:
        query_items = [
            (key, value)
            for key, value in request.query_params.multi_items()
            if key != "draft_id"
        ]
        back_query = urlencode(query_items)
        context: dict[str, object] = {
            "title": "Thêm phim mới",
            "subtitle": (
                "Nhập các thông tin chính của phim; mục không bắt buộc có thể để trống. "
                "Mã phim tự điền theo mã lớn nhất + 1 (tính cả bản nháp). "
                "Lưu xong phim được thêm vào kho, chỉ mục gợi ý và hiện ở hàng 'Phim mới thêm gần đây' trên trang chủ."
            ),
            "next_movie_id": _next_movie_id(),
            "back_url": str(request.url_for("admin:list", identity="movie"))
            + (f"?{back_query}" if back_query else ""),
        }
        context.update(_draft_context(request, "create"))
        return context

    async def edit_context(self, request: Request) -> dict[str, object]:
        context: dict[str, object] = {
            "title": "Sửa phim",
            "subtitle": "Chỉnh sửa thông tin phim. Không đổi được mã phim; lưu xong chỉ mục TF-IDF được cập nhật tự động.",
        }
        context.update(_draft_context(request, "edit"))
        return context

    async def details_context(self, request: Request) -> dict[str, object]:
        return {
            "subtitle": "Thông tin đầy đủ của phim trong kho.",
        }

    async def on_model_change(
        self,
        data: dict,
        model: Movie,
        is_created: bool,
        request: Request,
        session=None,
    ) -> None:
        """Chuẩn hoá dữ liệu trước khi lưu."""
        if not is_created:
            # Không cho đổi khóa chính: after_model_change cần đúng movie_id cũ
            old_id = getattr(model, "movie_id", None)
            if old_id is not None:
                data["movie_id"] = int(old_id)
        else:
            # Mã phim nhập tay: phải là số nguyên dương và chưa tồn tại
            try:
                new_movie_id = int(data.get("movie_id"))
            except (TypeError, ValueError):
                raise ModelValidationError("Mã phim phải là số nguyên dương.")
            if new_movie_id <= 0:
                raise ModelValidationError("Mã phim phải là số nguyên dương.")
            data["movie_id"] = new_movie_id
            own_session = session is None
            db_session = session or get_session_factory()()
            try:
                existed = db_session.scalar(
                    select(Movie.movie_id).where(Movie.movie_id == new_movie_id)
                )
            finally:
                if own_session:
                    db_session.close()
            if existed is not None:
                raise ModelValidationError(
                    f"Mã phim {new_movie_id} đã tồn tại trong kho. Hãy dùng mã khác."
                )

        # Kiểm tra miền giá trị các cột số (tránh lưu điểm 99/10 hay thời lượng âm)
        def _as_float(value: object) -> float | None:
            if value is None or value == "":
                return None
            try:
                return float(value)  # type: ignore[arg-type]
            except (TypeError, ValueError):
                return None

        vote_average = _as_float(data.get("vote_average"))
        if vote_average is not None and not (0.0 <= vote_average <= 10.0):
            raise ModelValidationError("Điểm trung bình phải nằm trong khoảng 0 đến 10.")
        runtime = _as_float(data.get("runtime"))
        if runtime is not None and runtime <= 0:
            raise ModelValidationError("Thời lượng phim phải là số phút lớn hơn 0.")
        year = _clean_int(data.get("year"))
        if data.get("year") not in (None, "") and year is not None and not (1888 <= year <= 2100):
            raise ModelValidationError("Năm phát hành phải nằm trong khoảng 1888 đến 2100.")

        # Thể loại: biểu mẫu chọn tick (dữ liệu dạng danh sách) + ô "Thêm thể loại mới".
        # `genres_all` tự đồng bộ theo; sửa phim cũ mà không đổi thể loại thì giữ nguyên `genres_all` gốc.
        raw_genres = data.get("genres")
        new_genres_raw = data.pop("new_genres", None)
        if isinstance(raw_genres, (list, tuple)):
            picked = list(raw_genres)
        else:
            picked = _clean_text(raw_genres).split("|")
        picked.extend(re.split(r"[,;|]", _clean_text(new_genres_raw)))
        genre_list: list[str] = []
        for item in picked:
            name = _canonical_genre_name(item)
            if name and name.casefold() not in {g.casefold() for g in genre_list}:
                genre_list.append(name)
        genres = "|".join(genre_list)
        data["genres"] = genres or None

        genres_all = _clean_text(data.get("genres_all"))
        old_genres = _clean_text(getattr(model, "genres", ""))
        old_genres_all = _clean_text(getattr(model, "genres_all", ""))
        if genres_all:
            if not genres:
                data["genres"] = genres_all
        elif is_created:
            data["genres_all"] = genres or None
        elif genres != old_genres:
            data["genres_all"] = genres or old_genres_all or None

        # 'Khớp TMDB' không có trong biểu mẫu: tự đánh dấu khi phim có TMDB ID
        tmdb_id = _clean_int(data.get("tmdb_id"))
        if is_created:
            data["tmdb_matched"] = tmdb_id is not None
        elif tmdb_id is not None and not getattr(model, "tmdb_matched", False):
            data["tmdb_matched"] = True

        # Chuẩn hoá link YouTube thành mã video; ô trống -> None
        if "trailer_id" in data:
            data["trailer_id"] = _normalize_youtube_id(data.get("trailer_id"))
        if "poster_path" in data:
            data["poster_path"] = _clean_text(data.get("poster_path")) or None

        data["updated_at"] = utc_now()

    async def after_model_change(
        self,
        data: dict,
        model: Movie,
        is_created: bool,
        request: Request,
        session=None,
    ) -> None:
        """Đồng bộ chỉ mục TF-IDF sau khi CSDL đã commit (chỉ TF-IDF, không SVD/LightGBM)."""
        movie_id = getattr(model, "movie_id", None)
        # Phim tạo mới từ /admin -> đánh dấu là phim mới thêm (hiện trên trang chủ)
        if is_created and movie_id is not None:
            try:
                db_session = get_session_factory()()
                try:
                    db_session.execute(
                        update(Movie)
                        .where(Movie.movie_id == int(movie_id))
                        .values(is_custom=True)
                    )
                    db_session.commit()
                finally:
                    db_session.close()
            except Exception:
                logger.exception("A8: Không đánh dấu được phim mới movie_id=%s", movie_id)
        try:
            movie = _movie_to_dict(model)
            from ml.content import add_or_update_movie

            info = add_or_update_movie(movie, save=True)
            logger.info(
                "A8: đồng bộ TF-IDF sau lưu phim movie_id=%s (%s, refit=%s)",
                movie_id,
                info.get("action"),
                info.get("vectorizer_refit"),
            )
        except Exception:
            # CSDL đã lưu xong; lỗi chỉ mục không được làm hỏng transaction chính
            logger.exception("A8: Lỗi cập nhật chỉ mục TF-IDF cho movie_id=%s", movie_id)

        # Nạp lại kho phim trong bộ khuyến nghị để phim mới/sửa có hiệu lực ngay
        _reload_recommendation_catalog(movie_id)

        # Lưu thật thành công -> xoá bản nháp tương ứng (nếu có)
        if movie_id is not None:
            try:
                draft_source = "create" if is_created else "edit"
                db_session = get_session_factory()()
                try:
                    db_session.execute(
                        delete(MovieDraft).where(
                            MovieDraft.source == draft_source,
                            MovieDraft.movie_id == int(movie_id),
                        )
                    )
                    db_session.commit()
                finally:
                    db_session.close()
            except Exception:
                logger.exception("A8: Lỗi xoá bản nháp phim movie_id=%s", movie_id)

    async def on_model_delete(
        self,
        model: Movie,
        request: Request,
        session=None,
    ) -> None:
        """Lưu lại movie_id trước khi bản ghi bị xoá (tránh lỗi truy cập sau commit)."""
        try:
            movie_id = getattr(model, "movie_id", None)
            if movie_id is not None:
                request.state.deleted_movie_id = int(movie_id)
        except Exception:
            pass

    async def after_model_delete(
        self,
        model: Movie,
        request: Request,
        session=None,
    ) -> None:
        """Xoá phim khỏi chỉ mục TF-IDF sau khi CSDL đã commit."""
        movie_id = getattr(getattr(request, "state", None), "deleted_movie_id", None)
        if movie_id is None:
            try:
                movie_id = int(model.movie_id)
            except Exception:
                movie_id = None
        if movie_id is None:
            return
        try:
            from ml.content import remove_movie

            removed = remove_movie(int(movie_id), save=True)
            logger.info("A8: đồng bộ TF-IDF sau xoá phim movie_id=%s (removed=%s)", movie_id, removed)
        except Exception:
            logger.exception("A8: Lỗi xoá phim movie_id=%s khỏi chỉ mục TF-IDF", movie_id)

        # Nạp lại kho phim trong bộ khuyến nghị để phim đã xoá không còn được gợi ý
        _reload_recommendation_catalog(movie_id)


# ---------------------------------------------------------------------------
# ModelView: Người dùng
# ---------------------------------------------------------------------------
class UserAdmin(ModelView, model=User):
    """CRUD người dùng; tuyệt đối không hiển thị `hashed_password`."""

    name = "Người dùng"
    name_plural = "Người dùng"
    icon = "fa-solid fa-users"
    page_size = 50

    column_list = [
        User.user_id,
        User.username,
        User.email,
        User.full_name,
        User.role,
        User.is_active,
        User.created_at,
    ]
    column_searchable_list = [User.username, User.email, User.full_name]
    column_filters = [
        ViStaticValuesFilter(
            User.role,
            [("user", "Người dùng"), ("admin", "Quản trị viên")],
            title="Vai trò",
            icon="fa-solid fa-user-shield",
            help_text="Chọn 'Người dùng' để lọc tài khoản thường, 'Quản trị viên' để lọc tài khoản quản trị.",
        ),
        ViBooleanFilter(
            User.is_active,
            title="Đang hoạt động",
            icon="fa-solid fa-toggle-on",
            help_text="'Có' = tài khoản đang dùng được; 'Không' = tài khoản đã bị khoá.",
        ),
        ViOperationFilter(
            User.created_at,
            title="Tạo lúc",
            icon="fa-solid fa-calendar-plus",
            help_text="Lọc theo ngày tạo tài khoản, dạng YYYY-MM-DD. Chọn 'Sau ngày' hoặc 'Trước ngày' để lọc theo mốc thời gian, 'Đúng ngày' để lọc một ngày cụ thể.",
            operation_labels={"equals": "Đúng ngày", "greater_than": "Sau ngày", "less_than": "Trước ngày"},
            placeholder="Nhập ngày YYYY-MM-DD (vd: 2026-01-01)",
        ),
    ]
    column_sortable_list = [User.user_id, User.username, User.email, User.created_at]
    column_default_sort = [(User.user_id, True)]
    # Danh sách: che bớt email và họ tên (dữ liệu trong CSDL giữ nguyên đầy đủ)
    column_formatters = {
        User.created_at: lambda u, a: _format_vn_time(u.created_at),
        User.updated_at: lambda u, a: _format_vn_time(u.updated_at),
        User.email: lambda u, a: _mask_email(u.email),
        User.full_name: lambda u, a: _mask_full_name(u.full_name),
    }
    # Chi tiết và biểu mẫu sửa: hiển thị đầy đủ để quản trị viên xem và chỉnh sửa
    column_formatters_detail = {
        User.created_at: lambda u, a: _format_vn_time(u.created_at),
        User.updated_at: lambda u, a: _format_vn_time(u.updated_at),
    }

    # Không hiện hash mật khẩu ở danh sách, chi tiết, nhập/xuất dữ liệu
    column_details_list = [
        User.user_id,
        User.username,
        User.email,
        User.full_name,
        User.role,
        User.is_active,
        User.created_at,
        User.updated_at,
    ]
    column_export_exclude_list = [User.hashed_password]
    form_excluded_columns = [User.hashed_password, User.created_at, User.updated_at]

    column_labels = {
        "user_id": "Mã người dùng",
        "username": "Tên đăng nhập",
        "email": "Email",
        "full_name": "Họ và tên",
        "role": "Vai trò",
        "is_active": "Đang hoạt động",
        "created_at": "Tạo lúc",
        "updated_at": "Cập nhật lúc",
    }

    async def scaffold_form(self, rules=None):
        """Thêm ô mật khẩu và ô nhập lại mật khẩu (không map cột DB) vào form."""
        base_form = await super().scaffold_form(rules)
        if hasattr(base_form, "password"):
            return base_form

        class _UserAdminForm(base_form):  # type: ignore[misc, valid-type]
            role = SelectField(
                "Vai trò",
                choices=[("user", "Người dùng"), ("admin", "Quản trị viên")],
                description="Chỉ có hai vai trò hợp lệ: 'user' (người dùng thường) hoặc 'admin' (quản trị viên).",
                render_kw={"class": "form-select"},
            )
            password = PasswordField(
                "Mật khẩu",
                description=(
                    "Bắt buộc khi thêm tài khoản mới. Khi sửa, chỉ nhập nếu muốn đổi mật khẩu; "
                    "để trống cả hai ô để giữ nguyên. Tối thiểu 6 ký tự."
                ),
                render_kw={"class": "form-control", "autocomplete": "new-password"},
            )
            password_confirm = PasswordField(
                "Nhập lại mật khẩu",
                description="Nhập lại đúng mật khẩu vừa điền để tránh gõ nhầm.",
                render_kw={"class": "form-control", "autocomplete": "new-password"},
            )

        _UserAdminForm.__name__ = base_form.__name__
        return _UserAdminForm

    async def list_context(self, request: Request) -> dict[str, object]:
        return {
            "title": "Danh sách người dùng",
            "subtitle": (
                "Quản lý tài khoản: vai trò, trạng thái hoạt động, đặt lại mật khẩu. "
                "Email và họ tên được che bớt ở danh sách; dữ liệu trong CSDL giữ nguyên, xem đầy đủ ở trang chi tiết hoặc sửa. "
                "Hệ thống luôn giữ ít nhất một quản trị viên đang hoạt động: không thể xoá, "
                "khoá hay hạ vai trò quản trị viên cuối cùng. Mật khẩu chỉ lưu dạng băm, không hiển thị."
            ),
        }

    async def create_context(self, request: Request) -> dict[str, object]:
        return {
            "title": "Thêm người dùng",
            "subtitle": "Tạo tài khoản mới. Mật khẩu là bắt buộc, tối thiểu 6 ký tự. Mật khẩu đã lưu không hiển thị.",
        }

    async def edit_context(self, request: Request) -> dict[str, object]:
        return {
            "title": "Sửa người dùng",
            "subtitle": (
                "Sửa thông tin tài khoản. Muốn đổi mật khẩu thì nhập mật khẩu mới hai lần; "
                "để trống cả hai ô nếu giữ nguyên. Mật khẩu đã lưu không hiển thị."
            ),
        }

    async def details_context(self, request: Request) -> dict[str, object]:
        return {
            "subtitle": "Thông tin chi tiết tài khoản người dùng.",
        }

    async def on_model_change(
        self,
        data: dict,
        model: User,
        is_created: bool,
        request: Request,
        session=None,
    ) -> None:
        """Kiểm tra và băm mật khẩu; chặn vai trò lạ, trùng tên đăng nhập, hạ vai trò/khoá admin cuối cùng."""
        # `password_confirm` có trong dữ liệu khi được gửi từ biểu mẫu web
        # (ô để trống vẫn gửi chuỗi rỗng); lời gọi trực tiếp chỉ có `password` thì bỏ qua bước so khớp.
        confirm_present = "password_confirm" in data
        raw_password = data.pop("password", None)
        raw_confirm = data.pop("password_confirm", None)
        new_password = raw_password if isinstance(raw_password, str) else ""
        confirm_password = raw_confirm if isinstance(raw_confirm, str) else ""

        if new_password.strip() or confirm_password.strip():
            if not new_password.strip():
                raise ModelValidationError("Vui lòng nhập mật khẩu mới.")
            if len(new_password) < 6:
                raise ModelValidationError("Mật khẩu phải có ít nhất 6 ký tự.")
            if len(new_password) > 128:
                raise ModelValidationError("Mật khẩu tối đa 128 ký tự.")
            if confirm_present and new_password != confirm_password:
                raise ModelValidationError("Mật khẩu nhập lại không khớp. Vui lòng nhập lại.")
            model.hashed_password = hash_password(new_password)
        elif is_created:
            raise ModelValidationError(
                "Vui lòng nhập mật khẩu khi thêm tài khoản mới (tối thiểu 6 ký tự)."
            )

        # Vai trò: chỉ nhận đúng 'user' hoặc 'admin' (tránh lỗi CHECK constraint của CSDL)
        new_role = _clean_text(data.get("role", getattr(model, "role", "user"))).lower() or "user"
        if new_role not in ("user", "admin"):
            raise ModelValidationError(
                "Vai trò chỉ được là 'user' (người dùng) hoặc 'admin' (quản trị viên)."
            )
        data["role"] = new_role

        # Tên đăng nhập không được trùng tài khoản khác
        username = _clean_text(data.get("username", getattr(model, "username", "")))
        if username:
            own_session = session is None
            db_session = session or get_session_factory()()
            try:
                stmt = select(User.user_id).where(User.username == username)
                if not is_created and getattr(model, "user_id", None) is not None:
                    stmt = stmt.where(User.user_id != int(model.user_id))
                if db_session.scalar(stmt) is not None:
                    raise ModelValidationError(
                        f"Tên đăng nhập '{username}' đã được sử dụng. Vui lòng chọn tên khác."
                    )
            finally:
                if own_session:
                    db_session.close()

        if not is_created:
            new_active = data.get("is_active", model.is_active)
            if isinstance(new_active, str):
                new_active = new_active.strip().lower() in ("y", "yes", "true", "1", "on")
            was_admin = model.role == "admin" and bool(model.is_active)
            will_be_admin = new_role == "admin" and bool(new_active)
            if was_admin and not will_be_admin:
                own_session = session is None
                db_session = session or get_session_factory()()
                try:
                    others = _active_admin_count(db_session, exclude_user_id=model.user_id)
                finally:
                    if own_session:
                        db_session.close()
                if others == 0:
                    logger.warning(
                        "A8: Chặn hạ vai trò/khoá quản trị viên cuối cùng user_id=%s",
                        model.user_id,
                    )
                    raise ModelValidationError(LAST_ADMIN_ROLE_MESSAGE)
        data["updated_at"] = utc_now()

    async def after_model_change(
        self,
        data: dict,
        model: User,
        is_created: bool,
        request: Request,
        session=None,
    ) -> None:
        """Đặt thông báo lưu thành công để hiển thị sau khi chuyển trang."""
        try:
            request.session["admin_notice"] = (
                "Đã thêm người dùng mới thành công."
                if is_created
                else "Đã cập nhật thông tin người dùng thành công."
            )
        except Exception:  # noqa: BLE001 - thiếu phiên vẫn không chặn lưu
            pass

    async def delete_model(self, request: Request, pk: object) -> None:
        """Chặn xoá quản trị viên hoạt động cuối cùng của hệ thống."""
        db_session = get_session_factory()()
        try:
            try:
                target = db_session.get(User, int(str(pk)))
            except (TypeError, ValueError):
                target = None
            if (
                target is not None
                and target.role == "admin"
                and bool(target.is_active)
                and _active_admin_count(db_session, exclude_user_id=target.user_id) == 0
            ):
                logger.warning(
                    "A8: Chặn xoá quản trị viên cuối cùng user_id=%s", target.user_id
                )
                raise ValueError(LAST_ADMIN_MESSAGE)
        finally:
            db_session.close()
        await super().delete_model(request, pk)

    async def on_model_delete(self, model: User, request: Request, session=None) -> None:
        """Lớp bảo vệ thứ hai: chặn xoá admin cuối cùng ngay trong hook xoá."""
        if model is None or model.role != "admin" or not bool(model.is_active):
            return
        own_session = session is None
        db_session = session or get_session_factory()()
        try:
            others = _active_admin_count(db_session, exclude_user_id=model.user_id)
        finally:
            if own_session:
                db_session.close()
        if others == 0:
            raise ValueError(LAST_ADMIN_MESSAGE)


# ---------------------------------------------------------------------------
# Trang Thống kê tổng quan (/admin/stats) - BaseView
# ---------------------------------------------------------------------------
_ACTION_LABELS_VI: dict[str, str] = {
    "impression": "Hiển thị",
    "click": "Nhấn vào",
    "detail_view": "Xem chi tiết",
    "play": "Bấm phát",
    "watch": "Xem",
    "complete": "Xem hết",
    "like": "Thích",
    "add_to_list": "Thêm vào danh sách",
    "skip": "Bỏ qua",
    "not_interested": "Không quan tâm",
    "dislike": "Không thích",
    "watch_short": "Xem ngắn (<10 giây)",
}

_SIGNAL_LABELS_VI: dict[str, str] = {
    "strong": "Tín hiệu dương mạnh",
    "weak": "Tín hiệu dương yếu",
    "neutral": "Trung tính",
    "negative": "Tín hiệu âm",
    "noise": "Nhiễu (xem ngắn < 10 giây)",
}


def _table_count(session, model) -> int:
    """Đếm số dòng của bảng, trả 0 nếu bảng rỗng/không có dòng."""
    return int(session.scalar(select(func.count()).select_from(model)) or 0)


def _pct(count: int, total: int) -> float:
    """Tỷ lệ phần trăm (1 chữ số thập phân), an toàn khi tổng = 0."""
    if total <= 0:
        return 0.0
    return round(count * 100.0 / total, 1)


class StatsAdminView(BaseView):
    """Trang Thống kê tổng quan của khu quản trị (chỉ đọc dữ liệu)."""

    name = "Thống kê"
    icon = "fa-solid fa-chart-pie"

    @expose("/stats", methods=["GET"], identity="stats")
    async def stats_page(self, request: Request) -> Response:
        # Import muộn để tránh vòng lặp import khi khởi động app
        from backend.services.inference_service import inference_service

        session = get_session_factory()()
        try:
            # --- 1. KPI tổng quan ---
            total_movies = _table_count(session, Movie)
            total_users = _table_count(session, User)
            total_impressions = _table_count(session, Impression)
            total_interactions = _table_count(session, Interaction)

            # --- 2. Top 10 phim được tương tác nhiều nhất ---
            interaction_count = func.count(Interaction.id)
            watches_expr = func.sum(
                case((Interaction.action.in_(["watch", "complete"]), 1), else_=0)
            )
            likes_expr = func.sum(
                case((Interaction.action == "like", 1), else_=0)
            )
            top_rows = session.execute(
                select(
                    Interaction.movie_id,
                    Movie.title,
                    interaction_count.label("total"),
                    watches_expr.label("watches"),
                    likes_expr.label("likes"),
                    func.avg(Interaction.rating).label("avg_rating"),
                )
                .join(Movie, Movie.movie_id == Interaction.movie_id, isouter=True)
                .group_by(Interaction.movie_id, Movie.title)
                .order_by(interaction_count.desc(), Interaction.movie_id.asc())
                .limit(10)
            ).all()
            top_movies = [
                {
                    "movie_id": row.movie_id,
                    "title": row.title or f"(Phim #{row.movie_id} không có trong kho)",
                    "total": int(row.total or 0),
                    "watches": int(row.watches or 0),
                    "likes": int(row.likes or 0),
                    "avg_rating": (
                        round(float(row.avg_rating), 2)
                        if row.avg_rating is not None
                        else None
                    ),
                }
                for row in top_rows
            ]

            # --- 3. Phân bố hành vi (action) và loại tín hiệu (signal_type) ---
            action_rows = session.execute(
                select(Interaction.action, func.count(Interaction.id))
                .group_by(Interaction.action)
                .order_by(func.count(Interaction.id).desc())
            ).all()
            actions = [
                {
                    "key": key,
                    "label": _ACTION_LABELS_VI.get(key, key),
                    "count": int(count or 0),
                    "pct": _pct(int(count or 0), total_interactions),
                }
                for key, count in action_rows
            ]

            signal_rows = session.execute(
                select(Interaction.signal_type, func.count(Interaction.id))
                .group_by(Interaction.signal_type)
                .order_by(func.count(Interaction.id).desc())
            ).all()
            signals = [
                {
                    "key": key,
                    "label": _SIGNAL_LABELS_VI.get(key, key),
                    "count": int(count or 0),
                    "pct": _pct(int(count or 0), total_interactions),
                }
                for key, count in signal_rows
            ]

            # --- 4. Top 10 thể loại phổ biến (đọc genres_all, fallback genres) ---
            genre_mix = Counter()
            genre_rows = session.execute(
                select(Movie.genres_all, Movie.genres)
            ).all()
            for genres_all, genres in genre_rows:
                raw = _clean_text(genres_all) or _clean_text(genres)
                if not raw:
                    continue
                for part in raw.replace(",", "|").split("|"):
                    name = part.strip()
                    if name:
                        genre_mix[name] += 1
            total_genre_tags = sum(genre_mix.values())
            top_genres = [
                {
                    "name": name,
                    "label": _translate_genres(name),
                    "count": count,
                    "pct": _pct(count, total_genre_tags),
                }
                for name, count in sorted(
                    genre_mix.items(), key=lambda item: (-item[1], item[0])
                )[:10]
            ]
        finally:
            session.close()

        context = {
            "title": "Thống kê tổng quan",
            "subtitle": "Số liệu hiện tại của kho phim, người dùng và tín hiệu hành vi",
            "total_movies": total_movies,
            "total_users": total_users,
            "total_impressions": total_impressions,
            "total_interactions": total_interactions,
            "active_version": inference_service.active_version,
            "top_movies": top_movies,
            "actions": actions,
            "signals": signals,
            "top_genres": top_genres,
        }
        return await self.templates.TemplateResponse(
            request, "admin_stats.html", context
        )


# ---------------------------------------------------------------------------
# Lưu nháp phim (trang tạo/sửa phim)
# ---------------------------------------------------------------------------
# Các trường biểu mẫu phim được lưu nguyên dạng chuỗi trong nháp
_DRAFT_FIELDS: list[str] = [
    "movie_id",
    "title",
    "genres",
    "new_genres",
    "tmdb_id",
    "keywords",
    "overview",
    "director",
    "cast",
    "runtime",
    "adult",
    "imdb_id",
    "year",
    "tmdb_genres",
    "genres_all",
    "tags_text",
    "popularity",
    "vote_average",
    "vote_count",
    "poster_path",
    "trailer_id",
    "tmdb_matched",
]


def _draft_context(request: Request, source: str) -> dict[str, object]:
    """Nếu URL có `?draft_id=...` thì nạp bản nháp để điền sẵn biểu mẫu."""
    draft_id = _clean_int(request.query_params.get("draft_id"))
    if not draft_id:
        return {}
    db_session = get_session_factory()()
    try:
        draft = db_session.get(MovieDraft, draft_id)
        if draft is None or draft.source != source:
            return {}
        payload = draft.payload or {}
        # escape `</` để nhúng an toàn vào thẻ <script type="application/json">
        draft_json = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
        return {
            "draft_id": int(draft.draft_id),
            "draft_json": draft_json,
            "draft_banner": (
                f"Đang nhập tiếp bản nháp #{int(draft.draft_id)}. "
                "Bấm 'Lưu' để đưa vào kho phim, hoặc 'Huỷ' để quay lại danh sách."
            ),
        }
    finally:
        db_session.close()


def _next_movie_id() -> int:
    """Mã phim kế tiếp = mã lớn nhất trong `movies` và nháp thêm mới + 1.

    Tính cả mã trong nháp để mỗi lần mở "Thêm phim mới" có mã riêng,
    không ghi đè lên bản nháp đang có.
    """
    db_session = get_session_factory()()
    try:
        movie_max = db_session.scalar(select(func.max(Movie.movie_id)))
        draft_max = db_session.scalar(
            select(func.max(MovieDraft.movie_id)).where(MovieDraft.source == "create")
        )
        return int(max(movie_max or 0, draft_max or 0)) + 1
    finally:
        db_session.close()


def _draft_rows() -> list[dict[str, object]]:
    """Danh sách bản nháp để hiển thị ngay trong trang danh sách phim."""
    db_session = get_session_factory()()
    try:
        drafts = db_session.scalars(
            select(MovieDraft).order_by(MovieDraft.updated_at.desc())
        ).all()
        rows: list[dict[str, object]] = []
        for draft in drafts:
            payload = draft.payload or {}
            rows.append(
                {
                    "draft_id": int(draft.draft_id),
                    "source": draft.source,
                    "movie_id": draft.movie_id,
                    "title": _clean_text(payload.get("title")) or "(chưa có tiêu đề)",
                    "admin_user": draft.admin_user,
                    "updated_at": _format_vn_time(draft.updated_at),
                }
            )
        return rows
    finally:
        db_session.close()


def _safe_admin_url(value: object) -> URL | None:
    """Chỉ cho phép chuyển hướng về đường dẫn nội bộ `/admin...`."""
    if not value:
        return None
    text = str(value).strip()
    if not text.startswith("/admin") or text.startswith("//"):
        return None
    return URL(text)


class DraftSaveView(BaseView):
    """Nhận biểu mẫu phim và lưu thành bản nháp (không ghi vào bảng `movies`)."""

    name = "Lưu nháp"
    icon = ""

    def is_visible(self, request: Request) -> bool:
        return False

    @expose("/movie/draft/save", methods=["POST"], identity="draft-save")
    async def save_draft(self, request: Request) -> Response:
        form = await request.form()
        source = "edit" if str(form.get("draft_source") or "") == "edit" else "create"

        payload: dict[str, str] = {}
        for field in _DRAFT_FIELDS:
            if field == "genres":
                # Ô tick gửi nhiều giá trị: gộp lại dạng "Action|Drama"
                values = [str(v).strip() for v in form.getlist("genres") if str(v).strip()]
                payload[field] = "|".join(values)
                continue
            raw_value = form.get(field)
            if field in ("adult", "tmdb_matched"):
                # checkbox: có mặt trong form = đang tick
                payload[field] = "true" if raw_value is not None else "false"
            else:
                payload[field] = "" if raw_value is None else str(raw_value).strip()

        if source == "edit":
            movie_id = _clean_int(form.get("draft_movie_id")) or _clean_int(payload.get("movie_id"))
            if movie_id is not None:
                payload["movie_id"] = str(movie_id)
        else:
            movie_id = _clean_int(payload.get("movie_id"))

        draft_id = _clean_int(form.get("draft_id"))
        admin_user = _current_admin_username(request)
        now = utc_now()

        db_session = get_session_factory()()
        try:
            draft: MovieDraft | None = (
                db_session.get(MovieDraft, draft_id) if draft_id else None
            )
            if draft is None and movie_id is not None:
                # Mỗi (loại, mã phim) chỉ giữ 1 bản nháp: lưu lại thì ghi đè bản cũ
                draft = db_session.scalars(
                    select(MovieDraft)
                    .where(
                        MovieDraft.source == source,
                        MovieDraft.movie_id == movie_id,
                    )
                    .order_by(MovieDraft.updated_at.desc())
                ).first()
            if draft is None:
                draft = MovieDraft(created_at=now)
                db_session.add(draft)
            draft.source = source
            draft.movie_id = movie_id
            draft.payload = payload
            draft.admin_user = admin_user
            draft.updated_at = now
            db_session.commit()
            db_session.refresh(draft)
            saved_id = int(draft.draft_id)
        finally:
            db_session.close()

        target = _safe_admin_url(form.get("draft_next")) or URL(
            str(request.url_for("admin:list", identity="movie"))
        )
        target = target.remove_query_params("draft_id").include_query_params(
            draft_id=saved_id
        )
        logger.info("A8: lưu bản nháp phim draft_id=%s source=%s movie_id=%s", saved_id, source, movie_id)
        return RedirectResponse(str(target), status_code=303)


class DraftDeleteView(BaseView):
    """Xoá một bản nháp phim."""

    name = "Xoá nháp"
    icon = ""

    def is_visible(self, request: Request) -> bool:
        return False

    @expose("/movie/draft/delete", methods=["POST"], identity="draft-delete")
    async def delete_draft(self, request: Request) -> Response:
        form = await request.form()
        draft_id = _clean_int(form.get("draft_id"))
        if draft_id:
            db_session = get_session_factory()()
            try:
                draft = db_session.get(MovieDraft, draft_id)
                if draft is not None:
                    db_session.delete(draft)
                    db_session.commit()
            finally:
                db_session.close()
        target = _safe_admin_url(form.get("draft_next")) or URL(
            str(request.url_for("admin:list", identity="movie"))
        )
        return RedirectResponse(str(target), status_code=303)


# ---------------------------------------------------------------------------
# Trang "Huấn luyện lại" (/admin/retrain) - BaseView
# ---------------------------------------------------------------------------
def _reload_recommendation_catalog(movie_id: object) -> None:
    """Nạp lại kho phim cho bộ khuyến nghị sau khi admin lưu/xoá phim."""
    try:
        from backend.services.inference_service import inference_service

        count = inference_service.reload_movie_catalog()
        logger.info("Đã nạp lại kho phim khuyến nghị sau thay đổi movie_id=%s (%s phim)", movie_id, count)
    except Exception:  # noqa: BLE001 - không làm hỏng thao tác admin
        logger.exception("Lỗi nạp lại kho phim khuyến nghị cho movie_id=%s", movie_id)


def _version_number(version: object) -> int:
    """Số thứ tự phiên bản dạng v1, v2...; trả -1 nếu không phải dạng chuẩn."""
    match = re.fullmatch(r"v(\d+)", str(version or "").strip())
    return int(match.group(1)) if match else -1


def _set_retrain_notice(request: Request, message: str) -> None:
    try:
        request.session["retrain_notice"] = message
    except Exception:  # noqa: BLE001 - không chặn chuyển hướng
        pass


class RetrainAdminView(BaseView):
    """Quản trị huấn luyện lại, đồng bộ dữ liệu và phiên bản mô hình."""

    name = "Huấn luyện lại"
    icon = "fa-solid fa-arrows-rotate"

    @expose("/retrain", methods=["GET"], identity="retrain-page")
    async def retrain_page(self, request: Request) -> Response:
        from ml.registry import ModelRegistry
        from backend.services.inference_service import inference_service
        from backend.services.retrain_service import get_interaction_summary, retrain_service

        retrain = retrain_service.get_status()
        retrain["started_at_display"] = _display_iso_time(retrain.get("started_at"))
        retrain["finished_at_display"] = _display_iso_time(retrain.get("finished_at"))

        try:
            registry = ModelRegistry(retrain_service.models_dir)
            lifecycle = registry.get_system_status()
        except Exception:  # noqa: BLE001 - manifest lỗi vẫn hiển thị phần còn lại
            logger.exception("Không đọc được trạng thái quản lý phiên bản")
            lifecycle = {"active_version": None, "versions": [], "retrain_history": []}

        manifest_active = lifecycle.get("active_version")
        loaded = inference_service.active_version
        retrain["active_version"] = (
            loaded if loaded and loaded not in ("unloaded", "None") else manifest_active
        )

        db_movies_count = 0
        try:
            db_session = get_session_factory()()
            try:
                db_movies_count = int(
                    db_session.scalar(select(func.count()).select_from(Movie)) or 0
                )
            finally:
                db_session.close()
        except Exception:  # noqa: BLE001
            logger.exception("Không đếm được số phim trong CSDL")

        summary = get_interaction_summary()
        min_required = max(1, int(summary.get("min_trainable_required") or 1))
        total = int(summary.get("total_interactions") or 0)
        trainable = int(summary.get("trainable_interactions") or 0)
        min_users_required = max(1, int(summary.get("min_unique_users_required") or 1))
        trainable_users = int(summary.get("trainable_unique_users") or 0)
        summary["ready"] = trainable >= min_required and trainable_users >= min_users_required
        summary["ready_pct"] = min(100, int(round(trainable * 100.0 / min_required)))
        for action in summary.get("actions", []):
            action["pct"] = _pct(int(action.get("count") or 0), total)

        versions = []
        for info in list(lifecycle.get("versions") or []):
            item = dict(info)
            ver = str(item.get("version") or "")
            is_active = ver == manifest_active
            is_noisy = ver == "v5_noisy_candidate" or "noisy" in ver.lower()
            item["is_active"] = is_active
            item["is_noisy"] = is_noisy
            item["can_activate"] = bool(
                not is_active
                and not is_noisy
                and item.get("smoke_test_ok") is True
                and item.get("gate_passed") is True
            )
            item["is_rollback"] = _version_number(ver) < _version_number(manifest_active)
            item["trained_at_display"] = _display_iso_time(item.get("trained_at"))
            dr = item.get("data_range") or {}
            parts = []
            if dr.get("train_waves"):
                parts.append(str(dr.get("train_waves")))
            if dr.get("eval_wave"):
                parts.append(f"KT: {dr.get('eval_wave')}")
            item["data_range_text"] = " · ".join(parts) if parts else "—"
            item["metrics"] = item.get("metrics") or {}
            versions.append(item)
        versions.sort(key=lambda v: (_version_number(v.get("version")), str(v.get("version"))), reverse=True)

        history = []
        for event in reversed(list(lifecycle.get("retrain_history") or [])):
            entry = dict(event)
            entry["timestamp_display"] = _display_iso_time(entry.get("timestamp"))
            history.append(entry)

        try:
            notice = request.session.pop("retrain_notice", None)
        except Exception:  # noqa: BLE001 - thiếu session vẫn hiển thị trang
            notice = None

        context = {
            "title": "Huấn luyện lại mô hình",
            "subtitle": "Theo dõi tương tác tổng hợp, huấn luyện lại từ dữ liệu thật và quản lý phiên bản mô hình",
            "retrain": retrain,
            "summary": summary,
            "notice": notice,
            "db_movies_count": db_movies_count,
            "versions": versions,
            "history": history,
            "manifest_active": manifest_active,
        }
        return await self.templates.TemplateResponse(request, "admin_retrain.html", context)

    @expose("/retrain/start", methods=["POST"], identity="retrain-start")
    async def retrain_start(self, request: Request) -> Response:
        from backend.services.retrain_service import retrain_service

        started, message = retrain_service.start()
        logger.info("Yêu cầu huấn luyện lại từ admin: started=%s message=%s", started, message)
        if not started and message:
            _set_retrain_notice(request, message)
        return RedirectResponse(str(request.url_for("admin:view-retrain-page")), status_code=303)

    @expose("/retrain/sync-movies", methods=["POST"], identity="retrain-sync-movies")
    async def retrain_sync_movies(self, request: Request) -> Response:
        from backend.services.retrain_service import retrain_service

        ok, message = retrain_service.sync_movies()
        logger.info("Đồng bộ kho phim từ admin: ok=%s message=%s", ok, message)
        _set_retrain_notice(request, message if ok else f"Lỗi: {message}")
        return RedirectResponse(str(request.url_for("admin:view-retrain-page")), status_code=303)

    @expose("/retrain/activate/{version}", methods=["POST"], identity="retrain-activate")
    async def retrain_activate(self, request: Request) -> Response:
        from ml.registry import ModelRegistry
        from backend.services.retrain_service import retrain_service

        # SQLAdmin BaseView chỉ truyền `request`; đọc tham số từ path_params.
        version = request.path_params.get("version") or request.query_params.get("version") or ""
        target = str(version).strip()
        try:
            registry = ModelRegistry(retrain_service.models_dir)
            active_now = registry.get_system_status().get("active_version")
        except Exception:  # noqa: BLE001
            active_now = None
        is_rollback = _version_number(target) < _version_number(active_now)
        if is_rollback:
            ok, message = retrain_service.rollback_version(target)
        else:
            ok, message = retrain_service.promote_version(target)
        logger.info("Đổi phiên bản active từ admin: target=%s ok=%s message=%s", target, ok, message)
        _set_retrain_notice(request, message if ok else f"Không thể kích hoạt {target}: {message}")
        return RedirectResponse(str(request.url_for("admin:view-retrain-page")), status_code=303)


# ---------------------------------------------------------------------------
# Trang "Tài khoản của tôi" (/admin/account) - BaseView
# ---------------------------------------------------------------------------
class AccountAdminView(BaseView):
    """Thông tin cá nhân và đổi mật khẩu của quản trị viên đang đăng nhập."""

    name = "Tài khoản"
    icon = "fa-solid fa-id-card"

    @staticmethod
    def _session_user_id(request: Request) -> int | None:
        """Mã tài khoản đang đăng nhập (lấy từ phiên `/admin`)."""
        try:
            value = request.session.get("admin_user_id")
            return int(value) if value is not None else None
        except Exception:  # noqa: BLE001
            return None

    def _load_account(self, request: Request) -> dict[str, object] | None:
        """Đọc thông tin cá nhân (không gồm mật khẩu băm) của tài khoản đang đăng nhập."""
        user_id = self._session_user_id(request)
        if user_id is None:
            return None
        db_session = get_session_factory()()
        try:
            user = db_session.get(User, user_id)
            if user is None:
                return None
            return {
                "user_id": int(user.user_id),
                "username": _clean_text(user.username),
                "full_name": _clean_text(user.full_name),
                "email": _clean_text(user.email),
                "role": _clean_text(user.role) or "user",
                "is_active": bool(user.is_active),
                "created_at": _format_vn_time(user.created_at),
                "updated_at": _format_vn_time(user.updated_at),
            }
        finally:
            db_session.close()

    @expose("/account", methods=["GET"], identity="account-page")
    async def account_page(self, request: Request) -> Response:
        account = self._load_account(request)
        if account is None:
            return RedirectResponse(str(request.url_for("admin:login")), status_code=303)
        context = {
            "title": "Tài khoản của tôi",
            "subtitle": "Xem thông tin cá nhân và đổi mật khẩu đăng nhập quản trị",
            "account": account,
            "error": None,
            "saved": request.query_params.get("saved") == "1",
        }
        return await self.templates.TemplateResponse(request, "admin_account.html", context)

    @expose("/account/change-password", methods=["POST"], identity="account-change-password")
    async def change_password(self, request: Request) -> Response:
        """Đổi mật khẩu của chính tài khoản đang đăng nhập (cần đúng mật khẩu hiện tại)."""
        account = self._load_account(request)
        if account is None:
            return RedirectResponse(str(request.url_for("admin:login")), status_code=303)

        form = await request.form()
        current_password = str(form.get("current_password") or "")
        new_password = str(form.get("new_password") or "")
        confirm_password = str(form.get("confirm_password") or "")

        error: str | None = None
        if not current_password:
            error = "Vui lòng nhập mật khẩu hiện tại."
        elif not new_password.strip():
            error = "Vui lòng nhập mật khẩu mới."
        elif len(new_password) < 6:
            error = "Mật khẩu mới phải có ít nhất 6 ký tự."
        elif len(new_password) > 128:
            error = "Mật khẩu mới tối đa 128 ký tự."
        elif new_password != confirm_password:
            error = "Mật khẩu nhập lại không khớp. Vui lòng nhập lại."
        else:
            db_session = get_session_factory()()
            try:
                user = db_session.get(User, int(account["user_id"]))
                if user is None:
                    return RedirectResponse(str(request.url_for("admin:login")), status_code=303)
                if not user.hashed_password or not verify_password(
                    current_password, user.hashed_password
                ):
                    error = "Mật khẩu hiện tại không đúng."
                elif new_password == current_password:
                    error = "Mật khẩu mới phải khác mật khẩu hiện tại."
                else:
                    user.hashed_password = hash_password(new_password)
                    user.updated_at = utc_now()
                    db_session.commit()
                    logger.info("Admin %s đã tự đổi mật khẩu", user.username)
            finally:
                db_session.close()

        if error is None:
            target = str(request.url_for("admin:view-account-page")) + "?saved=1"
            return RedirectResponse(target, status_code=303)

        context = {
            "title": "Tài khoản của tôi",
            "subtitle": "Xem thông tin cá nhân và đổi mật khẩu đăng nhập quản trị",
            "account": account,
            "error": error,
            "saved": False,
        }
        return await self.templates.TemplateResponse(
            request, "admin_account.html", context, status_code=400
        )


# ---------------------------------------------------------------------------
# Gắn vào FastAPI
# ---------------------------------------------------------------------------
def setup_admin(app: FastAPI) -> Admin:
    """Gắn khu quản trị SQLAdmin vào app tại `/admin`."""
    admin = Admin(
        app,
        engine=get_engine(),
        session_maker=get_session_factory(),
        base_url="/admin",
        title="CineMatch Admin",
        templates_dir=str(ADMIN_TEMPLATES_DIR),
        authentication_backend=AdminAuth(
            secret_key=_admin_session_secret(),
            session_cookie=SESSION_COOKIE,
            max_age=SESSION_MAX_AGE,
            same_site="lax",
        ),
    )
    # Đổi phần hiển thị sang tiếng Việt: gắn `_()`, `gettext`, `ngettext`, `vi_text`
    # vào môi trường Jinja của SQLAdmin (không sửa thư viện gốc, không đổi dữ liệu).
    env = admin.templates.env
    env.globals["_"] = _vi_gettext
    env.globals["gettext"] = _vi_gettext
    env.globals["ngettext"] = _vi_ngettext
    env.globals["vi_text"] = vi_text
    # Nút "Về trang chủ" trong khu quản trị trỏ về web người dùng
    env.globals["web_home_url"] = (
        os.getenv("FRONTEND_URL", "http://localhost:5173").strip().rstrip("/") + "/"
    )
    # Thêm thư mục mẫu riêng của dự án (backend/templates) vào bộ nạp mẫu
    project_templates_dir = str(Path(__file__).resolve().parent / "templates")
    current_loader = env.loader
    if isinstance(current_loader, ChoiceLoader):
        env.loader = ChoiceLoader(
            [*current_loader.loaders, FileSystemLoader(project_templates_dir)]
        )
    # Thống kê đặt đầu menu, sau đó Phim, Người dùng
    admin.add_view(StatsAdminView)
    admin.add_view(MovieAdmin)
    admin.add_view(UserAdmin)
    admin.add_view(RetrainAdminView)
    admin.add_view(AccountAdminView)
    # Hai endpoint ẩn (không hiện trên menu) để lưu/xoá bản nháp
    admin.add_view(DraftSaveView)
    admin.add_view(DraftDeleteView)
    return admin
