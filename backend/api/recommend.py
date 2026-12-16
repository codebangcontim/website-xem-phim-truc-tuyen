"""
Router API Khuyến nghị phim cá nhân hoá `/api/recommend`.
Kết nối mô hình 2 tầng (SVD + LightGBM Ranker + SHAP) vào FastAPI.
"""

from __future__ import annotations

from fastapi import APIRouter

from backend.schemas.recommendation import RecommendRequest, RecommendResponse
from backend.services.inference_service import inference_service
from backend.services.poster_service import resolve_posters_batch

router = APIRouter(prefix="/api/recommend", tags=["Recommendation (AI Core)"])


@router.post("", response_model=RecommendResponse)
def get_personalized_recommendations(payload: RecommendRequest) -> RecommendResponse:
    """
    Trả về Top-K phim cá nhân hoá kèm lý do giải thích từ LightGBM SHAP,
    nhãn khám phá (8+2), phiên bản mô hình đang chạy và thời gian suy luận (ms).
    """
    res = inference_service.recommend(payload)
    posters = resolve_posters_batch([(item.movie_id, item.title) for item in res.items])
    for item in res.items:
        url = posters.get(str(item.movie_id))
        if url:
            item.poster_url = url
    return res
