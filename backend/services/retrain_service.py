"""
Dịch vụ huấn luyện lại mô hình chạy nền cho khu quản trị (Trụ cột 2).

- Chạy nền (thread), không treo giao diện admin.
- Không cho chạy trùng: chỉ một tiến trình tại một thời điểm.
- Lấy dữ liệu thật từ CSDL: xuất `movies` → `movies.parquet`, tương tác người dùng
  đã đăng nhập → 4 cột chuẩn, rồi gọi `ml/retrain_pipeline.py`.
- Pipeline mới sinh phiên bản nối tiếp (v5, v6...), giữ nguyên v1..v4 và T3,
  dùng `ModelRegistry.register_version()` để chạy Smoke Test + Cổng đánh giá.
- Chỉ nạp nóng mô hình khi bản mới đạt cổng và được đặt làm active.
- Hỗ trợ kích hoạt thủ công / quay lui phiên bản hợp lệ.
- Thống kê tương tác trả về dạng TỔNG HỢP, không kèm định danh người dùng.
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import func, select

logger = logging.getLogger("cinematch.retrain")

# Chỉ gộp tương tác tích cực, đã lọc nhiễu, không bị loại trừ (dùng cho thống kê/ngưỡng)
TRAINABLE_ACTION_EXCLUDES = {"watch_short", "skip", "not_interested", "dislike"}
MIN_TRAINABLE_INTERACTIONS = 20
MIN_UNIQUE_USERS = 3

# Nhãn tiếng Việt cho hành vi tương tác (chỉ dùng lúc hiển thị)
ACTION_LABELS_VI: dict[str, str] = {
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
    "rating": "Chấm điểm",
}


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _eligible_conditions() -> tuple[Any, ...]:
    from backend.db.models import Interaction

    return (
        Interaction.user_id.is_not(None),
        Interaction.exclude_from_recommendation.is_(False),
        Interaction.signal_weight > 0,
        Interaction.action.notin_(TRAINABLE_ACTION_EXCLUDES),
    )


def _read_interaction_rows() -> list[dict[str, Any]] | dict[str, Any]:
    """Đọc dữ liệu tương tác ở mức tổng hợp (không lộ người dùng cụ thể)."""
    try:
        from backend.db.database import get_session_factory
        from backend.db.models import Interaction, Movie

        session = get_session_factory()()
        try:
            total = int(session.scalar(select(func.count()).select_from(Interaction)) or 0)
            eligible = int(
                session.scalar(
                    select(func.count())
                    .select_from(Interaction)
                    .where(*_eligible_conditions())
                )
                or 0
            )
            eligible_users = int(
                session.scalar(
                    select(func.count(func.distinct(Interaction.user_id))).where(
                        Interaction.user_id.is_not(None),
                        *_eligible_conditions(),
                    )
                )
                or 0
            )
            actors = int(
                session.scalar(
                    select(func.count(func.distinct(Interaction.user_id))).where(
                        Interaction.user_id.is_not(None)
                    )
                )
                or 0
            )
            movie_rows = session.execute(
                select(
                    Interaction.movie_id,
                    Movie.title,
                    func.count(Interaction.id).label("total"),
                    func.sum(Interaction.signal_weight).label("weight_sum"),
                    func.avg(Interaction.rating).label("avg_rating"),
                )
                .join(Movie, Movie.movie_id == Interaction.movie_id, isouter=True)
                .group_by(Interaction.movie_id, Movie.title)
                .order_by(func.count(Interaction.id).desc(), Interaction.movie_id.asc())
                .limit(20)
            ).all()
            top_movies = [
                {
                    "movie_id": int(row.movie_id),
                    "title": row.title or f"(Phim #{row.movie_id} không có trong kho)",
                    "movie_exists": row.title is not None,
                    "total": int(row.total or 0),
                    "weight_sum": round(float(row.weight_sum or 0.0), 2),
                    "avg_rating": round(float(row.avg_rating), 2) if row.avg_rating is not None else None,
                }
                for row in movie_rows
            ]
            action_rows = session.execute(
                select(Interaction.action, func.count(Interaction.id))
                .group_by(Interaction.action)
                .order_by(func.count(Interaction.id).desc())
            ).all()
            actions = [
                {
                    "action": str(key),
                    "label": ACTION_LABELS_VI.get(str(key), str(key)),
                    "count": int(count or 0),
                }
                for key, count in action_rows
            ]
            return {
                "total_interactions": total,
                "trainable_interactions": eligible,
                "trainable_unique_users": eligible_users,
                "active_users_with_interactions": actors,
                "top_movies": top_movies,
                "actions": actions,
            }
        finally:
            session.close()
    except Exception:  # noqa: BLE001 - CSDL lỗi chỉ trả số rỗng
        logger.exception("Không đọc được thống kê tương tác tổng hợp")
        return {
            "total_interactions": 0,
            "trainable_interactions": 0,
            "trainable_unique_users": 0,
            "active_users_with_interactions": 0,
            "top_movies": [],
            "actions": [],
        }


def get_interaction_summary() -> dict[str, Any]:
    """Thống kê tương tác tổng hợp cho trang admin (không có định danh người dùng)."""
    summary = _read_interaction_rows()
    summary["min_trainable_required"] = MIN_TRAINABLE_INTERACTIONS
    summary["min_unique_users_required"] = MIN_UNIQUE_USERS
    summary["privacy_note"] = (
        "Chỉ hiển thị số liệu tổng hợp theo phim và hành động. "
        "Không hiển thị tên, email hay lịch sử xem của từng người dùng."
    )
    return summary


class RetrainService:
    """Quản lý tác vụ huấn luyện lại chạy nền, chống chạy trùng."""

    def __init__(
        self,
        data_dir: str | Path | None = None,
        models_dir: str | Path | None = None,
        min_interactions: int = MIN_TRAINABLE_INTERACTIONS,
        min_unique_users: int = MIN_UNIQUE_USERS,
    ) -> None:
        from ml.config import DATA_DIR, MODELS_DIR

        self.data_dir = Path(data_dir) if data_dir is not None else Path(DATA_DIR)
        self.models_dir = Path(models_dir) if models_dir is not None else Path(MODELS_DIR)
        self.min_interactions = int(min_interactions)
        self.min_unique_users = int(min_unique_users)
        self._lock = threading.Lock()
        self._state: dict[str, Any] = self._idle_state("Chưa huấn luyện lại trong phiên này.")

    @staticmethod
    def _idle_state(message: str) -> dict[str, Any]:
        return {
            "status": "idle",
            "started_at": None,
            "finished_at": None,
            "message": message,
            "candidate_version": None,
            "candidate_ndcg_at_10": None,
            "gate_passed": None,
            "active_version_after": None,
            "new_interactions_count": None,
            "new_unique_users_count": None,
        }

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            state = dict(self._state)
        try:
            from backend.services.inference_service import inference_service

            state["active_version"] = inference_service.active_version
        except Exception:  # noqa: BLE001
            state["active_version"] = None
        return state

    def sync_movies(self) -> tuple[bool, str]:
        """Xuất bảng `movies` từ CSDL ra `movies.parquet` của thư mục dữ liệu."""
        try:
            from backend.db.database import get_session_factory
            from backend.db.export_for_retrain import export_movies_to_parquet

            session = get_session_factory()()
            try:
                count = export_movies_to_parquet(session, self.data_dir / "movies.parquet")
            finally:
                session.close()
            return True, f"Đã đồng bộ {count:,} phim từ CSDL sang movies.parquet."
        except Exception as exc:  # noqa: BLE001
            logger.exception("Đồng bộ kho phim thất bại")
            return False, f"Đồng bộ kho phim thất bại: {type(exc).__name__}: {exc}"

    def start(self) -> tuple[bool, str]:
        """Bắt đầu huấn luyện nền. Trả (đã bắt đầu?, thông báo)."""
        summary = _read_interaction_rows()
        trainable = int(summary.get("trainable_interactions", 0))
        trainable_users = int(summary.get("trainable_unique_users", 0))
        if trainable < self.min_interactions:
            return (
                False,
                f"Chưa đủ dữ liệu tương tác hợp lệ để huấn luyện lại "
                f"({trainable}/{self.min_interactions}). Hãy thu thập thêm phản hồi người dùng.",
            )
        if trainable_users < self.min_unique_users:
            return (
                False,
                f"Chưa đủ người dùng mới có tương tác hợp lệ để huấn luyện lại "
                f"({trainable_users}/{self.min_unique_users}).",
            )

        with self._lock:
            if self._state.get("status") == "running":
                return False, "Đang có tiến trình huấn luyện chạy nền, vui lòng chờ xong."
            self._state = {
                "status": "running",
                "started_at": _utc_now_iso(),
                "finished_at": None,
                "message": "Đang đồng bộ dữ liệu, huấn luyện lại và kiểm tra qua Cổng đánh giá...",
                "candidate_version": None,
                "candidate_ndcg_at_10": None,
                "gate_passed": None,
                "active_version_after": None,
                "new_interactions_count": None,
                "new_unique_users_count": None,
            }

        thread = threading.Thread(target=self._run_job, name="cinematch-retrain", daemon=True)
        thread.start()
        return True, "Đã bắt đầu huấn luyện lại ở chế độ nền."

    def _run_job(self) -> None:
        try:
            from backend.db.database import get_session_factory
            from backend.db.export_for_retrain import (
                export_interactions_to_ratings_df,
                export_movies_to_parquet,
            )
            from ml.retrain_pipeline import run_retrain_pipeline

            # 1. Xuất kho phim + tương tác từ CSDL thật sang thư mục dữ liệu
            session = get_session_factory()()
            try:
                export_movies_to_parquet(session, self.data_dir / "movies.parquet")
                interactions_df = export_interactions_to_ratings_df(session)
            finally:
                session.close()

            # 2. Chạy pipeline retrain mới (append phiên bản, không đụng v1..v4)
            result = run_retrain_pipeline(
                interactions_df=interactions_df,
                data_dir=self.data_dir,
                models_dir=self.models_dir,
                min_interactions=self.min_interactions,
                min_unique_users=self.min_unique_users,
            )

            candidate = result.get("candidate_version")
            gate_passed = bool(result.get("gate_passed"))
            active_after = result.get("active_version_after")
            metrics = result.get("metrics") or {}
            candidate_ndcg = metrics.get("NDCG@10")

            # 3. Chỉ nạp nóng khi bản mới đạt cổng và thực sự được đặt làm active
            if gate_passed and active_after == candidate:
                from backend.services.inference_service import inference_service

                inference_service.startup_load()

            if gate_passed:
                message = (
                    f"Hoàn tất: phiên bản {candidate} ĐẠT cổng đánh giá và đã kích hoạt. "
                    f"Đang dùng bản {active_after}."
                )
            else:
                message = (
                    f"Hoàn tất: phiên bản {candidate} KHÔNG đạt cổng đánh giá. "
                    f"Giữ nguyên bản {active_after}."
                )
            with self._lock:
                self._state.update(
                    {
                        "status": "completed",
                        "finished_at": _utc_now_iso(),
                        "message": message,
                        "candidate_version": candidate,
                        "candidate_ndcg_at_10": candidate_ndcg,
                        "gate_passed": gate_passed,
                        "active_version_after": active_after,
                        "new_interactions_count": result.get("new_interactions_count"),
                        "new_unique_users_count": result.get("new_unique_users_count"),
                    }
                )
        except Exception as exc:  # noqa: BLE001
            logger.exception("Huấn luyện lại thất bại")
            with self._lock:
                self._state.update(
                    {
                        "status": "failed",
                        "finished_at": _utc_now_iso(),
                        "message": f"Huấn luyện lại thất bại: {type(exc).__name__}: {exc}",
                    }
                )

    def _change_active_version(self, version: str, action: str) -> tuple[bool, str]:
        from ml.registry import ModelRegistry

        registry = ModelRegistry(self.models_dir)
        ok, message = registry.activate_version(version, action=action)
        if not ok:
            return False, message
        try:
            from backend.services.inference_service import inference_service

            inference_service.startup_load()
        except Exception as exc:  # noqa: BLE001
            logger.exception("Nạp nóng mô hình sau khi đổi phiên bản thất bại")
            return False, f"Đã đổi phiên bản sang {version} nhưng nạp nóng lỗi: {type(exc).__name__}: {exc}"
        return True, message

    def promote_version(self, version: str) -> tuple[bool, str]:
        """Kích hoạt một phiên bản hợp lệ (đã qua Smoke Test, không phải bản nhiễu)."""
        return self._change_active_version(version, "promote")

    def rollback_version(self, version: str) -> tuple[bool, str]:
        """Quay lui về một phiên bản hợp lệ trước đó."""
        return self._change_active_version(version, "rollback")


retrain_service = RetrainService()
