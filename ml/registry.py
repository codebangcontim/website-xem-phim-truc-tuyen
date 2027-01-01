"""
Quản lý phiên bản mô hình, Cổng đánh giá (Evaluation Gate) và Smoke Test khi nạp (Task C5).
Phụ trách: Trần Lê Quang Hữu - MSSV: N23DCCN024

Đáp ứng trọn vẹn Trụ cột 2 (Mục 4.1 & 4.2 Kế hoạch v3.0):
1. Mỗi phiên bản `v1, v2, ...` lưu trong `models/v{n}/` kèm `metadata.json`
   (ngày huấn luyện, khoảng dữ liệu, phiên bản thư viện, thứ tự đặc trưng, NDCG@10).
2. Cổng đánh giá: mô hình mới chỉ được kích hoạt (`active_version`) khi `NDCG@10` trên tập
   kiểm thử không thấp hơn bản đang chạy; nếu thấp hơn -> từ chối và giữ nguyên bản cũ.
3. Smoke Test khi nạp: kiểm tra khớp thứ tự 8 đặc trưng `FEATURE_COLS` và chạy thử mẫu chuẩn
   (cả trường hợp đủ dữ liệu lẫn trường hợp `collab_score = NaN`); lỗi -> tự lùi về bản ổn định cũ.
4. Xuất dữ liệu `get_system_status()` cho API `/api/system/models` để hiển thị trực tiếp
   lên **Trang "Hệ thống"** trên giao diện Web.
"""

from __future__ import annotations

import json
import platform
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import lightgbm
import numpy as np
import pandas as pd
import scipy
import sklearn

from ml.collab import SVDRecommender
from ml.config import FEATURE_COLS, MEMBER_C_INFO, MODELS_DIR
from ml.ranker import CineMatchRanker


def get_library_versions() -> dict[str, str]:
    return {
        "python": platform.python_version(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "scipy": scipy.__version__,
        "scikit_learn": sklearn.__version__,
        "lightgbm": lightgbm.__version__,
    }


def build_smoke_test_samples() -> pd.DataFrame:
    """Tạo 3 mẫu chuẩn kiểm tra tính toàn vẹn của Ranker khi nạp (gồm cả user mới có NaN)."""
    return pd.DataFrame(
        [
            {
                "movie_id": 1,
                "content_score": 0.72,
                "collab_score": 4.35,
                "genre_match": 0.80,
                "user_genre_affinity": 0.78,
                "popularity_score": 0.85,
                "rating_score": 4.10,
                "recency_feature": 0.75,
                "duration_match": 1.00,
            },
            {
                "movie_id": 2,
                "content_score": 0.55,
                "collab_score": np.nan,  # kiểm tra xử lý cold-start user mới
                "genre_match": 0.50,
                "user_genre_affinity": 0.60,
                "popularity_score": 0.40,
                "rating_score": 3.65,
                "recency_feature": 0.30,
                "duration_match": 0.90,
            },
            {
                "movie_id": 3,
                "content_score": 0.08,
                "collab_score": 2.10,
                "genre_match": 0.00,
                "user_genre_affinity": 0.25,
                "popularity_score": 0.20,
                "rating_score": 2.80,
                "recency_feature": 0.00,
                "duration_match": 0.40,
            },
        ]
    )[["movie_id", *FEATURE_COLS]]


class ModelRegistry:
    """Bộ quản lý vòng đời phiên bản mô hình cho Trụ cột 2."""

    def __init__(self, models_dir: Path = MODELS_DIR):
        self.models_dir = models_dir
        self.models_dir.mkdir(parents=True, exist_ok=True)
        self.manifest_path = self.models_dir / "metadata.json"
        self.history_path = self.models_dir / "retrain_history.json"

        self.active_version_: str | None = None
        self.active_svd_: SVDRecommender | None = None
        self.active_ranker_: CineMatchRanker | None = None

    def _read_manifest(self) -> dict[str, Any]:
        if not self.manifest_path.exists():
            return {"active_version": None, "versions": {}}
        with open(self.manifest_path, "r", encoding="utf-8") as f:
            return json.load(f)

    def _write_manifest(self, data: dict[str, Any]) -> None:
        with open(self.manifest_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def _append_history(self, event: dict[str, Any]) -> None:
        history: list[dict[str, Any]] = []
        if self.history_path.exists():
            with open(self.history_path, "r", encoding="utf-8") as f:
                history = json.load(f)
        history.append(event)
        with open(self.history_path, "w", encoding="utf-8") as f:
            json.dump(history, f, ensure_ascii=False, indent=2)

    def verify_version_bundle(self, version: str) -> tuple[bool, str]:
        """
        Smoke Test khi nạp mô hình (Mục 4.2 Kế hoạch v3.0):
        1. Kiểm tra tồn tại `version_metadata.json`, `svd.pkl`, `ranker.txt`.
        2. Đối chiếu đúng danh sách và thứ tự 8 đặc trưng `FEATURE_COLS`.
        3. Chạy thử 3 mẫu chuẩn qua cả SVD và LightGBM (`predict` + `pred_contrib`).
        """
        v_dir = self.models_dir / version
        meta_file = v_dir / "version_metadata.json"
        svd_file = v_dir / "svd.pkl"
        ranker_file = v_dir / "ranker.txt"

        for required in (meta_file, svd_file, ranker_file):
            if not required.exists():
                return False, f"Thiếu file bắt buộc: {required.name}"

        try:
            with open(meta_file, "r", encoding="utf-8") as f:
                v_meta = json.load(f)
            if v_meta.get("feature_cols") != FEATURE_COLS:
                return (
                    False,
                    f"Lệch thứ tự đặc trưng! Metadata={v_meta.get('feature_cols')} != Chuẩn={FEATURE_COLS}",
                )

            svd = SVDRecommender.load(svd_file)
            if len(svd.movie_to_idx_) == 0:
                return False, "Mô hình SVD rỗng."

            ranker = CineMatchRanker.load(ranker_file)
            booster_feats = ranker.booster_.feature_name() if ranker.booster_ else []
            if booster_feats and booster_feats != FEATURE_COLS:
                return False, f"Lệch tên cột trong file LightGBM: {booster_feats}"

            sample_df = build_smoke_test_samples()
            ranked = ranker.rank_candidates_df(sample_df)
            if len(ranked) != len(sample_df):
                return False, "Số lượng kết quả đầu ra của Ranker không khớp mẫu chuẩn."
            if any(not np.isfinite(item["score"]) for item in ranked):
                return False, "Điểm dự đoán chứa NaN hoặc Inf trên mẫu chuẩn."
            if any(len(item["contribs"]) != len(FEATURE_COLS) for item in ranked):
                return False, "Kích thước vector giải thích SHAP không khớp 8 đặc trưng."
        except Exception as exc:  # noqa: BLE001
            return False, f"Lỗi ngoại lệ khi nạp mô hình {version}: {exc}"

        return True, "Smoke test thành công."

    def register_version(
        self,
        version: str,
        svd_model: SVDRecommender,
        ranker_model: CineMatchRanker,
        metrics: dict[str, float],
        data_range: dict[str, Any],
        notes: str = "",
        tolerance: float = 0.0,
        prev_ndcg_same_eval: float | None = None,
    ) -> dict[str, Any]:
        """
        Lưu phiên bản mới, chạy Smoke Test và xét duyệt qua Cổng đánh giá (Evaluation Gate):
        - So sánh công bằng trên cùng tập kiểm thử (`prev_ndcg_same_eval` nếu được cung cấp,
          hoặc điểm của phiên bản đang chạy): chỉ kích hoạt khi `new_ndcg >= ref_ndcg - tolerance`.
        """
        v_dir = self.models_dir / version
        v_dir.mkdir(parents=True, exist_ok=True)

        svd_path = v_dir / "svd.pkl"
        ranker_path = v_dir / "ranker.txt"
        svd_model.save(svd_path)
        ranker_model.save(ranker_path)

        trained_at = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
        v_meta = {
            "version": version,
            "trained_at": trained_at,
            "author": f"{MEMBER_C_INFO['name']} ({MEMBER_C_INFO['student_id']})",
            "data_range": data_range,
            "library_versions": get_library_versions(),
            "feature_cols": FEATURE_COLS,
            "metrics": metrics,
            "notes": notes,
        }
        with open(v_dir / "version_metadata.json", "w", encoding="utf-8") as f:
            json.dump(v_meta, f, ensure_ascii=False, indent=2)

        ok, msg = self.verify_version_bundle(version)
        manifest = self._read_manifest()
        prev_active = manifest.get("active_version")
        prev_ndcg = 0.0
        if prev_ndcg_same_eval is not None:
            prev_ndcg = float(prev_ndcg_same_eval)
        elif prev_active and prev_active in manifest.get("versions", {}):
            prev_ndcg = float(manifest["versions"][prev_active]["metrics"].get("NDCG@10", 0.0))

        new_ndcg = float(metrics.get("NDCG@10", 0.0))
        gate_passed = bool(ok and (prev_active is None or new_ndcg + tolerance >= prev_ndcg))

        v_meta["smoke_test_ok"] = ok
        v_meta["smoke_test_message"] = msg
        v_meta["gate_passed"] = gate_passed

        manifest.setdefault("versions", {})[version] = v_meta
        if gate_passed:
            manifest["active_version"] = version
            decision_reason = (
                f"ĐẠT cổng đánh giá: NDCG@10 mới ({new_ndcg:.4f}) >= bản hiện hành ({prev_ndcg:.4f}). "
                f"Đã kích hoạt {version}."
            )
        else:
            decision_reason = (
                f"CHẶN bởi cổng đánh giá: {'Smoke test thất bại (' + msg + ')' if not ok else f'NDCG@10 mới ({new_ndcg:.4f}) < bản hiện hành {prev_active} ({prev_ndcg:.4f})'}. "
                f"Giữ nguyên phiên bản ổn định {prev_active}."
            )

        self._write_manifest(manifest)
        event = {
            "timestamp": trained_at,
            "candidate_version": version,
            "previous_active_version": prev_active,
            "active_version_after": manifest.get("active_version"),
            "candidate_ndcg_at_10": new_ndcg,
            "previous_ndcg_at_10": prev_ndcg,
            "smoke_test_ok": ok,
            "gate_passed": gate_passed,
            "reason": decision_reason,
            "notes": notes,
        }
        self._append_history(event)
        return event

    def activate_version(self, version: str, *, action: str = "promote") -> tuple[bool, str]:
        """
        Chuyển phiên bản đang kích hoạt sang `version` theo yêu cầu quản trị.

        Chỉ cho phép phiên bản có trong manifest, không phải bản nhiễu thí nghiệm,
        đã đạt cổng đánh giá và vượt qua Smoke Test khi nạp. Append một sự kiện
        vào `retrain_history.json`; không sửa file mô hình của bản cũ.
        """
        version = str(version or "").strip()
        if version == "v5_noisy_candidate" or "noisy" in version.lower():
            return False, "Không thể kích hoạt phiên bản nhiễu thí nghiệm v5_noisy_candidate."

        manifest = self._read_manifest()
        versions = manifest.get("versions", {})
        info = versions.get(version)
        if info is None:
            return False, f"Phiên bản {version} không có trong danh sách quản lý."
        if info.get("gate_passed") is False:
            return False, f"Phiên bản {version} chưa đạt cổng đánh giá, không thể kích hoạt."

        ok, msg = self.verify_version_bundle(version)
        if not ok:
            return False, f"Phiên bản {version} không vượt qua Smoke Test: {msg}"

        prev_active = manifest.get("active_version")
        if prev_active == version:
            return True, f"Phiên bản {version} đang được sử dụng."

        manifest["active_version"] = version
        self._write_manifest(manifest)

        def _metric_ndcg(ver: str | None) -> float:
            if not ver or ver not in versions:
                return 0.0
            return float(versions[ver].get("metrics", {}).get("NDCG@10", 0.0) or 0.0)

        action_label = "Quay lui (rollback)" if action == "rollback" else "Kích hoạt thủ công"
        event = {
            "timestamp": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
            "candidate_version": version,
            "previous_active_version": prev_active,
            "active_version_after": version,
            "candidate_ndcg_at_10": _metric_ndcg(version),
            "previous_ndcg_at_10": _metric_ndcg(prev_active),
            "smoke_test_ok": True,
            "gate_passed": True,
            "reason": f"{action_label}: chuyển từ {prev_active} sang {version}.",
            "notes": f"Thao tác quản trị ({action}); đã kiểm tra Smoke Test trước khi kích hoạt.",
        }
        self._append_history(event)
        return True, f"Đã kích hoạt phiên bản {version} (trước đó: {prev_active})."

    def load_active_models(self) -> tuple[str, SVDRecommender, CineMatchRanker]:
        """
        Nạp phiên bản đang kích hoạt một lần khi khởi động FastAPI (Mục 6.1 Kế hoạch v3.0).
        Nếu phiên bản `active_version` bị hỏng file, tự động lùi (rollback) về bản hợp lệ gần nhất!
        """
        manifest = self._read_manifest()
        active_ver = manifest.get("active_version")
        all_versions = list(manifest.get("versions", {}).keys())

        candidates_order = []
        if active_ver:
            candidates_order.append(active_ver)
        for v in reversed(all_versions):
            if v not in candidates_order:
                candidates_order.append(v)

        for ver in candidates_order:
            ok, msg = self.verify_version_bundle(ver)
            if ok:
                v_dir = self.models_dir / ver
                self.active_version_ = ver
                self.active_svd_ = SVDRecommender.load(v_dir / "svd.pkl")
                self.active_ranker_ = CineMatchRanker.load(v_dir / "ranker.txt")
                return ver, self.active_svd_, self.active_ranker_
            print(f"[Registry CẢNH BÁO] Phiên bản {ver} không qua Smoke Test ({msg}), thử lùi phiên bản cũ...")

        raise RuntimeError("Không tìm thấy phiên bản mô hình hợp lệ nào trong models/.")

    def get_system_status(self) -> dict[str, Any]:
        """
        Dữ liệu JSON phục vụ trực tiếp cho **Trang 'Hệ thống'** trên Web (Trụ cột 2):
        - Phiên bản đang chạy
        - Bảng tất cả phiên bản kèm NDCG@10, Recall@10, Coverage
        - Lịch sử huấn luyện lại và quyết định của Cổng đánh giá
        """
        manifest = self._read_manifest()
        history = []
        if self.history_path.exists():
            with open(self.history_path, "r", encoding="utf-8") as f:
                history = json.load(f)

        time_replay_file = self.models_dir / "time_replay_summary.json"
        time_replay = None
        if time_replay_file.exists():
            with open(time_replay_file, "r", encoding="utf-8") as f:
                time_replay = json.load(f)

        system_report_file = self.models_dir / "system_report.json"
        system_report = None
        if system_report_file.exists():
            with open(system_report_file, "r", encoding="utf-8") as f:
                system_report = json.load(f)

        return {
            "pillar": "Trụ cột 2 - Trí thông minh phát triển và cải thiện theo thời gian",
            "owner": MEMBER_C_INFO,
            "active_version": manifest.get("active_version"),
            "versions": list(manifest.get("versions", {}).values()),
            "retrain_history": history,
            "time_replay": time_replay,
            "system_report": system_report,
        }
