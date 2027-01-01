"""
Task C9: Xuất báo cáo hợp nhất `models/system_report.json` cho Trang Hệ thống (/admin/system).
Phụ trách: Trần Lê Quang Hữu - MSSV: N23DCCN024

Gộp đầy đủ mọi bằng chứng của Trụ cột 2 vào một file JSON thống nhất mà Backend API
(`/api/system/models`) và Frontend (`/admin/system`) đọc trực tiếp để vẽ bảng và biểu đồ:
1. Thông tin phiên bản đang chạy (active_version) và bảng toàn bộ phiên bản (`v1..v4` + bản bị loại).
2. Chỉ số `NDCG@10`, `Recall@10`, `Precision@10`, `HR@10`, `Coverage`, trạng thái Cổng đánh giá.
3. Chuỗi dữ liệu phát lại theo thời gian (`v1 -> v4`) vẽ biểu đồ đường.
4. Bảng so sánh 5 phương pháp trên `T3` (`C6`) vẽ biểu đồ đối sánh.
5. Phân bố lỗi theo nhóm người dùng, phim Head/Long-tail, thể loại & Feature Importance (`C8`).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from ml.config import DATA_DIR, FEATURE_COLS, MEMBER_C_INFO, MODELS_DIR, TARGET_GOALS
from ml.registry import ModelRegistry, get_library_versions


def _load_json_if_exists(path: Path) -> Any:
    if not path.exists():
        return None
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def export_system_report(models_dir: Path = MODELS_DIR) -> Path:
    registry = ModelRegistry(models_dir)
    manifest = _load_json_if_exists(models_dir / "metadata.json") or {"active_version": None, "versions": {}}
    retrain_history = _load_json_if_exists(models_dir / "retrain_history.json") or []
    time_replay_raw = _load_json_if_exists(models_dir / "time_replay_summary.json") or {}
    compare_5 = _load_json_if_exists(models_dir / "compare_5_summary.json") or {}
    error_analysis = _load_json_if_exists(models_dir / "error_analysis_summary.json") or {}

    # Tóm tắt tập dữ liệu chính thức đang dùng
    dataset_summary: dict[str, Any] = {}
    movies_path = DATA_DIR / "movies.parquet"
    if movies_path.exists():
        movies_df = pd.read_parquet(movies_path)
        dataset_summary["num_movies"] = int(len(movies_df))
        dataset_summary["tmdb_matched_movies"] = (
            int(movies_df["tmdb_matched"].sum()) if "tmdb_matched" in movies_df.columns else int(len(movies_df))
        )
        dataset_summary["has_tmdb_metadata"] = bool(
            "overview" in movies_df.columns and (movies_df["overview"].fillna("").str.len() > 0).sum() > 100
        )
    for split_name in ("clean", "T1", "T2", "T3"):
        p = DATA_DIR / f"ratings_{split_name}.parquet"
        if p.exists():
            df_s = pd.read_parquet(p)
            dataset_summary[f"ratings_{split_name}"] = int(len(df_s))
            if split_name == "clean":
                dataset_summary["num_users"] = int(df_s["user_id"].nunique())

    active_ver = manifest.get("active_version")
    history_by_ver = {ev.get("candidate_version"): ev for ev in retrain_history}

    # Chuẩn hoá danh sách phiên bản (bao gồm cả phiên bản đạt lẫn phiên bản bị cổng đánh giá loại)
    versions_table: list[dict[str, Any]] = []
    for ver_key, v_meta in manifest.get("versions", {}).items():
        m = v_meta.get("metrics", {})
        ev = history_by_ver.get(ver_key, {})
        gate_passed = bool(v_meta.get("gate_passed", ev.get("gate_passed", False)))
        smoke_ok = bool(v_meta.get("smoke_test_ok", ev.get("smoke_test_ok", True)))
        if ver_key == active_ver:
            status_label = "Đang kích hoạt"
            status_code = "active"
        elif gate_passed:
            status_label = "Đạt cổng (Lịch sử)"
            status_code = "passed"
        else:
            status_label = "Bị cổng đánh giá loại"
            status_code = "rejected"

        versions_table.append(
            {
                "version": ver_key,
                "trained_at": v_meta.get("trained_at"),
                "train_waves": v_meta.get("data_range", {}).get("train_waves", ""),
                "eval_wave": v_meta.get("data_range", {}).get("eval_wave", ""),
                "num_train_ratings": v_meta.get("data_range", {}).get("num_train_ratings"),
                "ndcg_at_10": float(m.get("NDCG@10", 0.0)),
                "ndcg_at_10_prev_same_wave": m.get("NDCG@10_prev_model_same_wave"),
                "ndcg_at_10_fixed_wave5": m.get("NDCG@10_fixed_wave5"),
                "recall_at_10": float(m.get("Recall@10", 0.0)),
                "precision_at_10": float(m.get("Precision@10", 0.0)),
                "hr_at_10": float(m.get("HR@10", 0.0)),
                "coverage_pure": float(m.get("Coverage_pure", 0.0)),
                "coverage_exploration": float(m.get("Coverage_with_exploration", m.get("Coverage_pure", 0.0))),
                "smoke_test_ok": smoke_ok,
                "gate_passed": gate_passed,
                "status_code": status_code,
                "status_label": status_label,
                "reason": ev.get("reason", v_meta.get("notes", "")),
            }
        )

    # Chuỗi chuẩn hoá cho biểu đồ đường v1 -> v4
    replay_rows_raw = time_replay_raw.get("versions", [])
    time_replay_series = []
    for row in replay_rows_raw:
        prev_val = row.get("Bản cũ trên cùng Đợt k+1")
        time_replay_series.append(
            {
                "version": row.get("Phiên bản"),
                "train_waves": row.get("Dữ liệu huấn luyện"),
                "eval_wave": row.get("Đánh giá trên"),
                "num_train_ratings": row.get("Số rating train"),
                "ndcg_next_wave": float(row.get("NDCG@10 (trên Đợt k+1)", 0.0)),
                "ndcg_prev_same_wave": float(prev_val) if isinstance(prev_val, (int, float)) else None,
                "ndcg_fixed_wave5": float(row.get("NDCG@10 (trên Đợt 5 cố định)", 0.0)),
                "recall_at_10": float(row.get("Recall@10", 0.0)),
                "coverage_exploration_pct": round(float(row.get("Coverage (8+2)", 0.0)) * 100.0, 2),
                "new_movie_pct": float(row.get("% Phim mới ở đợt test", 0.0)),
                "gate_status": row.get("Cổng đánh giá", "ĐẠT"),
            }
        )

    v1_fixed = time_replay_series[0]["ndcg_fixed_wave5"] if time_replay_series else 0.0
    v4_fixed = time_replay_series[-1]["ndcg_fixed_wave5"] if time_replay_series else 0.0
    replay_growth_pct = round(((v4_fixed - v1_fixed) / max(1e-9, v1_fixed)) * 100.0, 2) if time_replay_series else 0.0

    passed_count = sum(1 for v in versions_table if v["gate_passed"])
    rejected_count = sum(1 for v in versions_table if not v["gate_passed"])

    report = {
        "schema_version": "1.2",
        "generated_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "pillar": "Trụ cột 2 - Trí thông minh phát triển và cải thiện theo thời gian",
        "owner": MEMBER_C_INFO,
        "active_version": active_ver,
        "feature_cols": FEATURE_COLS,
        "library_versions": get_library_versions(),
        "target_goals": TARGET_GOALS,
        "dataset_summary": dataset_summary,
        "kpi_summary": {
            "active_version": active_ver,
            "total_versions_tested": len(versions_table),
            "gate_passed_count": passed_count,
            "gate_rejected_count": rejected_count,
            "replay_v1_fixed_ndcg": v1_fixed,
            "replay_v4_fixed_ndcg": v4_fixed,
            "replay_growth_pct": replay_growth_pct,
            "ndcg_lift_over_popular_pct": compare_5.get("ndcg_lift_over_popular_pct", 0.0),
            "false_positive_rate_pct": error_analysis.get("false_positive_rate_pct", 0.0),
        },
        "versions": versions_table,
        "time_replay_series": time_replay_series,
        "method_comparison": compare_5,
        "error_distribution": error_analysis,
        "retrain_history": retrain_history,
        "gate_rejection_demo": time_replay_raw.get("gate_rejection_demo"),
    }

    out_path = models_dir / "system_report.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(f"[C9 - System Report] Đã xuất báo cáo tổng hợp tại {out_path} ({len(versions_table)} phiên bản).")
    return out_path


if __name__ == "__main__":
    export_system_report()
