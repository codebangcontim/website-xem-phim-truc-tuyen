"""
Pydantic Schemas cho hai API thu thập phản hồi (Task A2 - Trụ cột 3).

- `POST /api/events`   : ghi một lượt hiển thị danh sách phim  -> `ImpressionCreate` / `ImpressionCreatedResponse`
- `POST /api/feedback` : ghi một hành vi của người dùng        -> `FeedbackCreate` / `FeedbackCreatedResponse`

Schema chỉ kiểm tra hình dạng dữ liệu. Quy tắc trọng số / lọc nhiễu / tín hiệu âm
nằm ở `ml/config/signal_weights.json` + `ml/signals.py`, không lặp lại trong schema.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

# Các hành vi hợp lệ, khớp đúng danh sách trong `ml/config/signal_weights.json`.
# Không có "watch_short": đây là hành vi do hệ thống tự suy ra khi xem quá ngắn.
FeedbackAction = Literal[
    "click",
    "detail_view",
    "play",
    "watch",
    "complete",
    "like",
    "add_to_list",
    "remove_from_list",
    "skip",
    "not_interested",
    "dislike",
    "rating",
]


class ImpressionItem(BaseModel):
    """Một phim nằm trong danh sách đã hiển thị."""

    movie_id: int = Field(gt=0, description="ID phim (khóa mềm sang ml/data/movies.parquet).")
    position: int | None = Field(
        default=None, ge=1, description="Thứ tự trên màn hình; bỏ trống thì tự đánh số 1, 2, 3..."
    )
    score: float | None = Field(default=None, description="Điểm xếp hạng của mô hình cho phim này.")
    is_exploration: bool = Field(default=False, description="True nếu phim thuộc nhóm khám phá (2/10).")
    reason: str | None = Field(default=None, max_length=200, description="Lý do gợi ý hiển thị cho người dùng.")


class ImpressionCreate(BaseModel):
    """Dữ liệu cho `POST /api/events`: một lượt đề xuất vừa hiển thị."""

    user_id: int | None = Field(default=None, ge=1, description="ID người dùng đã đăng nhập.")
    session_key: str | None = Field(default=None, max_length=64, description="Mã phiên cho khách vãng lai.")
    request_id: str | None = Field(
        default=None, max_length=64, description="Mã lượt gọi /recommend, dùng để nối sự kiện về sau."
    )
    surface: str = Field(default="home", max_length=32, description="Vị trí hiển thị: home, search, similar...")
    model_version: str | None = Field(default=None, max_length=32)
    policy: str | None = Field(default=None, max_length=32, description="Ví dụ 8_exploit_2_explore.")
    context: dict[str, Any] = Field(
        default_factory=dict, description="Ngữ cảnh lượt hiển thị: part_of_day, device, free_minutes..."
    )
    items: list[ImpressionItem] = Field(
        min_length=1, max_length=200, description="Danh sách phim đã hiển thị, đúng thứ tự trên màn hình."
    )

    @model_validator(mode="after")
    def _need_identity(self) -> "ImpressionCreate":
        """Giữ chỗ cho kiểm tra danh tính; endpoint sẽ dùng JWT hoặc trả 422 nếu thiếu.

        Không chặn ở schema vì người dùng đã đăng nhập có thể bỏ trống `user_id`
        và `session_key` (backend tự lấy `user_id` từ token).
        """
        return self

    @field_validator("session_key")
    @classmethod
    def _clean_session_key(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class ImpressionCreatedResponse(BaseModel):
    """Kết quả `POST /api/events`."""

    impression_id: int = Field(description="Dùng ID này làm `impression_id` khi gửi /api/feedback.")
    item_count: int
    items: list[dict[str, Any]] = Field(description="Danh sách phim đã lưu, đã đánh số `position`.")
    model_version: str | None = None
    policy: str | None = None
    created_at: datetime


class FeedbackCreate(BaseModel):
    """Dữ liệu cho `POST /api/feedback`: một hành vi của người dùng với một phim."""

    movie_id: int = Field(gt=0)
    action: FeedbackAction = Field(
        description="Hành vi: click, detail_view, play, watch, complete, like, add_to_list, remove_from_list, skip, "
        "not_interested, dislike, rating."
    )
    user_id: int | None = Field(default=None, ge=1)
    session_key: str | None = Field(default=None, max_length=64)
    impression_id: int | None = Field(
        default=None, ge=1, description="ID lượt hiển thị đã sinh ra hành vi này (nếu có)."
    )
    watch_seconds: float | None = Field(default=None, ge=0, le=86400, description="Số giây đã xem.")
    watch_ratio: float | None = Field(default=None, ge=0, le=1, description="Tỉ lệ đã xem so với thời lượng phim.")
    rating: float | None = Field(default=None, ge=0.5, le=5, description="Điểm sao 0.5 - 5.0; bắt buộc khi action = rating.")
    position: int | None = Field(default=None, ge=1, description="Vị trí phim trong lần hiển thị (bias vị trí).")
    context: dict[str, Any] = Field(default_factory=dict, description="Ngữ cảnh tại lúc xảy ra hành vi.")
    occurred_at: datetime | None = Field(
        default=None, description="Thời điểm hành vi thật sự xảy ra; bỏ trống thì lấy giờ máy chủ (UTC)."
    )
    result: str | None = Field(default=None, max_length=32, description="Kết quả; bỏ trống thì hệ thống tự suy ra.")

    @model_validator(mode="after")
    def _check_action_fields(self) -> "FeedbackCreate":
        """Chấm điểm sao thì phải có `rating`; các hành vi khác không cần."""
        if self.action == "rating" and self.rating is None:
            raise ValueError("Hành vi `rating` cần trường `rating` (0.5 - 5.0).")
        return self


class FeedbackCreatedResponse(BaseModel):
    """Kết quả `POST /api/feedback`, kèm trọng số tín hiệu đã tính."""

    interaction_id: int
    impression_id: int | None = None
    movie_id: int
    action: str = Field(description="Hành vi sau chuẩn hoá, ví dụ xem 6 giây -> `watch_short`.")
    result: str | None = None
    signal_type: str = Field(description="strong | weak | neutral | noise | negative")
    signal_weight: float = Field(description="Trọng số tín hiệu (chưa nhân suy giảm thời gian).")
    exclude_from_recommendation: bool
    occurred_at: datetime
