"""
Pydantic Schemas cho API hồ sơ sở thích (Task A4/A5 - Trụ cột 3).

Khớp với `ml.profile.UserProfile.to_dict()`; vector sở thích 20.000 chiều chỉ
trả khi client yêu cầu `include_vector=true`.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class GenreAffinity(BaseModel):
    """Điểm ưa thích một thể loại (tổng trọng số hiệu dụng, đã suy giảm thời gian)."""

    genre: str
    score: float


class InfluentialMovie(BaseModel):
    """Phim ảnh hưởng mạnh nhất tới hồ sơ."""

    movie_id: int
    title: str = ""
    weight: float
    direction: str = Field(description="positive = hợp gu, negative = không hợp gu")
    last_interaction_at: datetime | None = None


class ProfileResponse(BaseModel):
    """Hồ sơ sở thích tức thời của một người dùng hoặc một phiên khách."""

    user_id: int | None = None
    session_key: str | None = None
    has_profile: bool = Field(description="False = người dùng mới, chưa có tín hiệu dương.")
    interaction_count: int = 0
    noise_count: int = 0
    source_counts: dict[str, int] = Field(default_factory=dict)
    base_decay_anchor: datetime | None = Field(
        default=None,
        description="Mốc suy giảm dùng cho điểm sao nền (lần chấm điểm cuối của người dùng).",
    )
    genre_affinities: list[GenreAffinity] = Field(default_factory=list)
    top_influential_movies: list[InfluentialMovie] = Field(default_factory=list)
    excluded_movie_ids: list[int] = Field(default_factory=list)
    preference_vector_size: int = 0
    preference_vector_norm: float = 0.0
    preference_vector: list[float] | None = Field(
        default=None, description="Chỉ có khi gọi với `include_vector=true`."
    )
    as_of: datetime
    updated_at: datetime
    recent_interactions: list[dict[str, Any]] = Field(
        default_factory=list, description="Lịch sử tương tác gần đây từ bảng `interactions` (nếu có)."
    )
