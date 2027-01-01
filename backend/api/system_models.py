"""
Router API Quản lý Phiên bản Mô hình & Cổng đánh giá (Trụ cột 2).
Phụ trách: Trần Lê Quang Hữu - MSSV: N23DCCN024

Cung cấp dữ liệu trực tiếp cho **Trang "Hệ thống"** trên giao diện Web:
- `GET /api/system/models`: phiên bản đang chạy, bảng điểm v1..v4, lịch sử huấn luyện lại.
- `GET /api/system/models/verify/{version}`: chạy Smoke Test kiểm tra tính toàn vẹn mô hình.
- `POST /api/system/models/reload`: nạp nóng (hot-reload) phiên bản mới sau khi qua Cổng đánh giá.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from backend.schemas.recommendation import ModelSmokeTestResponse
from backend.services.inference_service import inference_service
from backend.services.retrain_service import get_interaction_summary, retrain_service

router = APIRouter(prefix="/api/system/models", tags=["Pillar 2 - Model Lifecycle"])


@router.get("")
def get_model_lifecycle_status() -> dict[str, Any]:
    """Lấy toàn bộ trạng thái phiên bản mô hình, biểu đồ v1->v4, phân bố lỗi và nhật ký Cổng đánh giá."""
    status = inference_service.registry.get_system_status()
    status["loaded_in_memory_version"] = inference_service.active_version
    return status


@router.get("/report")
def get_system_report() -> dict[str, Any]:
    """Trả trực tiếp nội dung `models/system_report.json` (Task C9) cho Trang Hệ thống `/admin/system`."""
    status = inference_service.registry.get_system_status()
    report = status.get("system_report")
    if report is None:
        from ml.experiments.export_system_report import export_system_report

        export_system_report(inference_service.registry.models_dir)
        status = inference_service.registry.get_system_status()
        report = status.get("system_report") or {}
    report["loaded_in_memory_version"] = inference_service.active_version
    return report


@router.get("/verify/{version}", response_model=ModelSmokeTestResponse)
def verify_model_version(version: str) -> ModelSmokeTestResponse:
    """Chạy Smoke Test kiểm tra một phiên bản mô hình cụ thể trên 3 mẫu chuẩn."""
    ok, msg = inference_service.registry.verify_version_bundle(version)
    return ModelSmokeTestResponse(
        version=version,
        smoke_test_ok=ok,
        message=msg,
    )


@router.post("/reload")
def hot_reload_active_model() -> dict[str, Any]:
    """Nạp nóng phiên bản đang được kích hoạt trong `metadata.json` mà không cần tắt server."""
    inference_service.startup_load()
    return {
        "reloaded": True,
        "active_version": inference_service.active_version,
    }


@router.post("/movies/reload")
def reload_movie_catalog() -> dict[str, Any]:
    """Nạp lại kho phim từ CSDL để phim mới/sửa/xoá có hiệu lực ngay trong gợi ý."""
    count = inference_service.reload_movie_catalog()
    return {"reloaded": True, "movie_count": count}


@router.get("/interactions/summary")
def interaction_summary() -> dict[str, Any]:
    """Thống kê tương tác tổng hợp cho trang admin (không có định danh người dùng)."""
    return get_interaction_summary()


@router.get("/retrain/status")
def retrain_status() -> dict[str, Any]:
    """Trạng thái tác vụ huấn luyện lại chạy nền."""
    return retrain_service.get_status()


@router.post("/retrain")
def start_retrain() -> dict[str, Any]:
    """Bắt đầu huấn luyện lại ở chế độ nền (chống chạy trùng)."""
    started, message = retrain_service.start()
    return {"started": started, "message": message, "status": retrain_service.get_status()}
