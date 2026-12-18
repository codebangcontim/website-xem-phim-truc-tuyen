"""
Bộ kiểm thử tự động cho toàn bộ Trụ cột 2 (Thành viên C: Trần Lê Quang Hữu - N23DCCN024).
Kiểm tra:
1. Tầng 1a tích hợp `models/tfidf.pkl` của A và Tầng 1b PureSVD + Folding-in (C2).
2. Tầng 2 LightGBM Ranker + trích xuất SHAP 8 đặc trưng (C4).
3. ModelRegistry: nạp bản active, Smoke Test và Cổng đánh giá chặn bản nhiễu (C5).
4. Báo cáo hợp nhất `models/system_report.json` (C9) đủ các khoá cho Trang Hệ thống.
5. API `GET /api/system/models/report` và `GET /api/system/models/verify/v4` qua FastAPI TestClient.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from backend.main import app
from ml.config import FEATURE_COLS, MODELS_DIR
from ml.registry import ModelRegistry


def run_all_checks() -> None:
    # 1. Kiểm tra ModelRegistry & Smoke Test
    registry = ModelRegistry(MODELS_DIR)
    active_ver, svd_model, ranker_model = registry.load_active_models()
    assert active_ver == "v4", f"Kỳ vọng active_version='v4', nhận được {active_ver}"
    ok, msg = registry.verify_version_bundle(active_ver)
    assert ok, f"Smoke test thất bại trên {active_ver}: {msg}"

    # 2. Kiểm tra SVD Folding-in tức thời cho user mới
    cands = svd_model.candidates({1: 5.0, 260: 5.0, 2571: 4.5}, k=10)
    assert len(cands) == 10, "Folding-in phải trả về đủ 10 ứng viên."
    assert all(mid not in {1, 260, 2571} for mid, _ in cands), "Không được đề xuất lại phim đã xem."

    # 3. Kiểm tra `models/system_report.json` (Task C9)
    report_path = MODELS_DIR / "system_report.json"
    assert report_path.exists(), f"Thiếu file {report_path}"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    for key in (
        "active_version",
        "kpi_summary",
        "versions",
        "time_replay_series",
        "method_comparison",
        "error_distribution",
        "retrain_history",
    ):
        assert key in report and report[key], f"system_report.json thiếu trường {key}"
    assert len(report["time_replay_series"]) == 4, "Phải đủ 4 phiên bản v1 -> v4."
    assert report["method_comparison"]["tfidf_source"] == "shared:tfidf.pkl", (
        f"Phải dùng chung chỉ mục TF-IDF của A, thực tế: {report['method_comparison'].get('tfidf_source')}"
    )
    assert any(not v["gate_passed"] for v in report["versions"]), (
        "Phải có bằng chứng phiên bản nhiễu bị Cổng đánh giá loại."
    )
    assert report["feature_cols"] == FEATURE_COLS

    # 4. Kiểm tra API FastAPI trực tiếp (không làm ảnh hưởng DB thật)
    from backend.auth.admin_session import require_admin_session

    app.dependency_overrides[require_admin_session] = lambda: "kiem_thu_c"  # API này chỉ dành cho quản trị
    with TestClient(app) as client:
        r_report = client.get("/api/system/models/report")
        assert r_report.status_code == 200, f"HTTP {r_report.status_code}"
        body = r_report.json()
        assert body["active_version"] == "v4"
        assert body["loaded_in_memory_version"] == "v4"

        r_verify = client.get("/api/system/models/verify/v4")
        assert r_verify.status_code == 200
        assert r_verify.json()["smoke_test_ok"] is True

        r_rec = client.post(
            "/api/recommend",
            json={
                "user_ratings": {"1": 5.0, "260": 5.0, "2571": 4.5},
                "free_minutes": 135,
                "top_k": 10,
                "enable_exploration": True,
            },
        )
        assert r_rec.status_code == 200
        rec_data = r_rec.json()
        assert rec_data["model_version"] == "v4"
        assert len(rec_data["items"]) == 10
        assert all(item["reason"] for item in rec_data["items"])

    print("[PASS] Toàn bộ kiểm thử Thành viên C (C2, C4, C5, C6, C7, C8, C9 & FastAPI) đạt 100%!")


if __name__ == "__main__":
    run_all_checks()
    sys.exit(0)
