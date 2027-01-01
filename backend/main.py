"""
Điểm khởi chạy chính (Entrypoint) dịch vụ Backend FastAPI của CineMatch.

Cách chạy từ thư mục gốc dự án:
    .venv\\Scripts\\python.exe -m uvicorn backend.main:app --reload --port 8000
"""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from sqlalchemy import func, select
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from backend.api.chat import router as chat_router, search_router as chat_search_router
from backend.api.events import router as events_router
from backend.api.me import router as me_router
from backend.api.movies import router as movies_router
from backend.auth.admin_session import FRONTEND_ORIGINS, require_admin_session
from backend.auth.router import router as auth_router
from backend.admin import setup_admin
from backend.api.profile import me_router as me_profile_router, router as profile_router
from backend.api.recommend import router as recommend_router
from backend.api.system_models import router as system_models_router
from backend.db.admin_bootstrap import ensure_admin_exists
from backend.db.database import Base, get_engine
from backend.db.schema_sync import ensure_movies_columns
from backend.db.models import Movie
from backend.db.seed_movies import seed_movies
from backend.services.inference_service import inference_service

FAVICON_PATH = Path(__file__).resolve().parents[1] / "frontend" / "public" / "favicon.ico"


def _seed_movies_if_empty() -> None:
    """
    Máy mới: nạp kho phim từ parquet để khu quản trị và web dùng chung một nguồn.
    Đặt `AUTO_SEED_MOVIES=0` để tắt (script kiểm chứng cần bảng `movies` trống).
    """
    if os.getenv("AUTO_SEED_MOVIES", "1") == "0":
        return
    try:
        with get_engine().connect() as conn:
            empty = conn.execute(select(func.count()).select_from(Movie)).scalar_one() == 0
        if empty:
            seed_movies()
    except Exception:  # noqa: BLE001 - web vẫn chạy được từ parquet
        logging.getLogger(__name__).exception("Không nạp được kho phim vào CSDL")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Tạo sẵn các bảng còn thiếu (impressions, interactions, users, user_settings...)
    engine = get_engine()
    Base.metadata.create_all(bind=engine)
    # Bổ sung cột mới (trailer_id, is_custom) cho bảng movies đã có sẵn;
    # phải xong trước khi nạp mô hình vì bước đó đọc bảng movies
    ensure_movies_columns(engine)
    # Nạp mô hình SVD + LightGBM + Ma trận đặc trưng 1 lần duy nhất khi khởi động dịch vụ
    inference_service.startup_load()
    _seed_movies_if_empty()
    # Luật: hệ thống luôn có ít nhất một quản trị viên đang hoạt động
    try:
        ensure_admin_exists()
    except Exception:  # noqa: BLE001 - không chặn khởi động web
        logging.getLogger(__name__).exception("Không kiểm tra được tài khoản quản trị")
    yield


app = FastAPI(
    title="CineMatch API - Website Xem Phim Trực Tuyến Tích Hợp AI",
    description=(
        "Hệ thống khuyến nghị phim cá nhân hoá 2 tầng (TF-IDF + PureSVD -> LightGBM Ranker) "
        "với vòng đời cải thiện theo thời gian."
    ),
    version="3.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=FRONTEND_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def no_store_for_admin(request: Request, call_next):
    """Trang quản trị không lưu cache: đăng xuất rồi bấm Back không xem lại được nội dung cũ."""
    response = await call_next(request)
    if request.url.path.startswith("/admin") and "/statics/" not in request.url.path:
        response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/api/admin/session", tags=["Quản trị"])
def admin_session(name: str = Depends(require_admin_session)) -> dict[str, str]:
    """Giao diện React gọi để biết quản trị viên đã đăng nhập chưa."""
    return {"username": name}


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> FileResponse:
    """Biểu tượng tab cho /admin và /docs, dùng chung file với frontend."""
    return FileResponse(FAVICON_PATH)


app.include_router(auth_router)
app.include_router(me_router)
app.include_router(movies_router)
app.include_router(recommend_router)
# Trang Hệ thống: chỉ quản trị viên (có lệnh nạp lại mô hình)
app.include_router(system_models_router, dependencies=[Depends(require_admin_session)])
app.include_router(chat_router)
app.include_router(chat_search_router)
app.include_router(events_router)
app.include_router(profile_router)
app.include_router(me_profile_router)

# Khu quản trị SQLAdmin (Task A8): CRUD phim & người dùng tại /admin
setup_admin(app)


@app.get("/api/health", tags=["System"])
def health_check() -> dict[str, str]:
    return {
        "status": "ok",
        "service": "CineMatch AI Backend",
        "active_model_version": inference_service.active_version,
    }
