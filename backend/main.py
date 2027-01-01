"""
Điểm khởi chạy chính (Entrypoint) dịch vụ Backend FastAPI của CineMatch.

Cách chạy từ thư mục gốc dự án:
    .venv\\Scripts\\python.exe -m uvicorn backend.main:app --reload --port 8000
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.api.chat import router as chat_router, search_router as chat_search_router
from backend.api.events import router as events_router
from backend.api.movies import router as movies_router
from backend.auth.router import router as auth_router
from backend.admin import setup_admin
from backend.api.profile import me_router as me_profile_router, router as profile_router
from backend.api.recommend import router as recommend_router
from backend.api.system_models import router as system_models_router
from backend.db.admin_bootstrap import ensure_admin_exists
from backend.db.database import Base, get_engine
from backend.db.schema_sync import ensure_movies_columns
from backend.services.inference_service import inference_service


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Tạo sẵn các bảng ORM nếu CSDL còn trống (Task A2)
    engine = get_engine()
    Base.metadata.create_all(bind=engine)
    # Bổ sung cột mới (trailer_id, is_custom) cho bảng movies đã có sẵn
    ensure_movies_columns(engine)
    # Nạp mô hình SVD + LightGBM + Ma trận đặc trưng 1 lần duy nhất khi khởi động dịch vụ
    inference_service.startup_load()
    # Luật: hệ thống luôn có ít nhất một quản trị viên đang hoạt động
    ensure_admin_exists()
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
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
        "http://localhost:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(recommend_router)
app.include_router(movies_router)
app.include_router(system_models_router)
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
