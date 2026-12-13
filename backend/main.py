"""
Điểm khởi chạy chính (Entrypoint) dịch vụ Backend FastAPI của CineMatch.

Cách chạy từ thư mục gốc dự án:
    .venv\\Scripts\\python.exe -m uvicorn backend.main:app --reload --port 8000
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.api.recommend import router as recommend_router
from backend.api.system_models import router as system_models_router
from backend.services.inference_service import inference_service


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Nạp mô hình SVD + LightGBM + Ma trận đặc trưng 1 lần duy nhất khi khởi động dịch vụ
    inference_service.startup_load()
    yield


app = FastAPI(
    title="CineMatch API - Website Xem Phim Trực Tuyến Tích Hợp AI",
    description=(
        "Hệ thống khuyến nghị phim cá nhân hoá 2 tầng (TF-IDF + PureSVD -> LightGBM Ranker) "
        "với vòng đời cải thiện theo thời gian."
    ),
    version="3.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(recommend_router)
app.include_router(system_models_router)


@app.get("/api/health", tags=["System"])
def health_check() -> dict[str, str]:
    return {
        "status": "ok",
        "service": "CineMatch AI Backend",
        "active_model_version": inference_service.active_version,
    }
