"""
Pydantic Schemas cho dịch vụ Khuyến nghị & Quản lý phiên bản mô hình.
Tích hợp Trụ cột 2: Trần Lê Quang Hữu (N23DCCN024).
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class RecommendRequest(BaseModel):
    user_id: int | None = Field(
        default=None,
        description="ID người dùng trong CSDL (nếu đã có lịch sử trong MovieLens/DB).",
    )
    user_ratings: dict[int, float] = Field(
        default_factory=dict,
        description="Bản đồ {movie_id: rating_hoặc_trọng_số} cập nhật tức thời cho tài khoản mới trên Web.",
    )
    session_key: str | None = Field(
        default=None,
        max_length=64,
        description="Mã phiên khách chưa đăng nhập, dùng để nạp hồ sơ sở thích từ tương tác A2–A5.",
    )
    disliked_movie_ids: list[int] = Field(
        default_factory=list,
        description="Danh sách phim người dùng đã bấm 'Không quan tâm' hoặc chấm thấp.",
    )
    preferred_genres: list[str] = Field(
        default_factory=list,
        description="Thể loại người dùng chọn lúc khởi động nguội hoặc lọc theo tâm trạng.",
    )
    free_minutes: float | None = Field(
        default=None,
        description="Thời gian rảnh người dùng chủ động chọn (phút), ví dụ 90 hoặc 120.",
    )
    allow_adult: bool = Field(
        default=False,
        description="Kết quả kiểm tra luật cứng độ tuổi (>= 18 tuổi).",
    )
    top_k: int = Field(default=10, ge=1, le=50)
    enable_exploration: bool = Field(
        default=True,
        description="Bật cơ chế 8 phim khai thác + 2 phim khám phá chống buồng vang.",
    )


class RecommendedMovieItem(BaseModel):
    movie_id: int
    tmdb_id: int | None = None
    title: str
    genres: list[str]
    runtime: float | None = None
    poster_url: str | None = None
    score: float
    is_exploration: bool = False
    reason: str
    top_reasons: list[str] = Field(default_factory=list)
    feature_contributions: dict[str, float] = Field(default_factory=dict)


class RecommendResponse(BaseModel):
    model_version: str
    fallback_used: str | None = None
    latency_ms: float
    items: list[RecommendedMovieItem]


class ModelSmokeTestResponse(BaseModel):
    version: str
    smoke_test_ok: bool
    message: str
    details: dict[str, Any] = Field(default_factory=dict)
