"""
Router API Chat AI tìm phim trong kho (RAG 5 bước - Task B8, Trụ cột 1).
Phụ trách: Thành viên B.

Endpoint:
- `POST /api/chat`: Nhận câu hỏi tự nhiên tiếng Việt + hồ sơ tương tác hiện tại của người dùng,
  tách ý định -> tìm trong kho phim thật (TF-IDF + context_rules + LightGBM Ranker) ->
  (tuỳ chọn) gọi LLM viết lời mô tả -> kiểm tra cứng `movie_id` -> trả tối đa 5 thẻ phim 100% trong kho.
- `GET /api/chat/config`: Trả danh sách thể loại, nhãn tâm trạng và thông báo quyền riêng tư cho UI.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from backend.services.inference_service import inference_service
from backend.services.poster_service import attach_posters_to_dicts
from ml.build_ranking_data import compute_features_for_user_candidates
from ml.chat import (
    PRIVACY_NOTICE_VI,
    ChatRateLimiter,
    CineMatchChatEngine,
    search_catalog_fallback,
)
from ml.context_rules import load_rules_config

router = APIRouter(prefix="/api/chat", tags=["Pillar 1 - Chat AI (RAG)"])
_rate_limiter = ChatRateLimiter()


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=500, description="Câu hỏi tìm phim bằng ngôn ngữ tự nhiên.")
    user_id: int | None = Field(default=None, description="ID người dùng nếu có.")
    user_ratings: dict[int, float] = Field(
        default_factory=dict,
        description="Bản đồ {movie_id: rating} hiện tại để LightGBM cá nhân hoá thứ tự 5 phim trả về.",
    )
    disliked_movie_ids: list[int] = Field(default_factory=list)
    preferred_genres: list[str] = Field(default_factory=list)
    allow_adult: bool = Field(default=False)
    birth_year: int | None = Field(default=None)
    top_n: int = Field(default=5, ge=1, le=10)
    use_llm: bool = Field(default=True, description="Thử gọi LLM nếu có key trong .env; lỗi sẽ tự dự phòng.")


def _personalized_catalog_search(
    intent: dict[str, Any],
    user: dict[str, Any] | None,
    top_n: int,
) -> list[dict[str, Any]]:
    """
    Bước ② của RAG: dùng kho phim thật trong `inference_service`, lọc bằng `context_rules`
    rồi xếp hạng lại bằng LightGBM Ranker (nếu user có dữ liệu tương tác) để chọn 5 phim hợp gu.
    """
    if inference_service.ctx is None or inference_service.ranker_model is None:
        inference_service.startup_load()
    assert inference_service.ctx is not None

    ctx = inference_service.ctx
    catalog_records = [
        {
            **meta,
            "bayesian_rating": ctx.bayesian_rating.get(mid, 3.5),
            "popularity_score": ctx.popularity_score.get(mid, 0.0),
        }
        for mid, meta in inference_service.movie_meta.items()
    ]

    # Lấy tập ứng viên phù hợp ý định (25 phim) bằng luật ngữ cảnh + phim tham chiếu
    shortlist = search_catalog_fallback(catalog_records, intent=intent, user=user, top_n=25)
    if not shortlist:
        return []

    user_ratings = (user or {}).get("user_ratings") or {}
    user_id = (user or {}).get("user_id")
    user_key: int | dict[int, float] | None = None
    if user_ratings:
        user_key = {int(k): float(v) for k, v in user_ratings.items()}
    elif isinstance(user_id, int) and user_id in ctx.user_seen:
        user_key = user_id

    if user_key is not None and inference_service.ranker_model is not None:
        cands = [int(m["movie_id"]) for m in shortlist]
        pref_g = set(intent.get("genres", [])) | set(intent.get("mood_genres", [])) | set(
            (user or {}).get("preferred_genres", [])
        )
        feat_df = compute_features_for_user_candidates(
            ctx,
            user=user_key,
            candidate_ids=cands,
            free_minutes=intent.get("free_minutes"),
            preferred_genres=pref_g,
        )
        ranked = inference_service.ranker_model.rank_candidates_df(feat_df)
        score_map = {rec["movie_id"]: rec["score"] for rec in ranked}
        shortlist.sort(key=lambda m: score_map.get(int(m["movie_id"]), -999.0), reverse=True)
        for m in shortlist:
            m["score"] = round(float(score_map.get(int(m["movie_id"]), 0.0)), 4)

    return shortlist[:top_n]


@router.get("/config")
def get_chat_config() -> dict[str, Any]:
    cfg = load_rules_config()
    return {
        "supported_genres": cfg.get("supported_genres", []),
        "genre_vi_names": cfg.get("genre_vi_names", {}),
        "mood_labels_vi": cfg.get("mood_labels_vi", {}),
        "privacy_notice": PRIVACY_NOTICE_VI,
    }


@router.post("")
def ask_chat_ai(payload: ChatRequest) -> dict[str, Any]:
    if inference_service.ctx is None:
        inference_service.startup_load()

    user_ctx = {
        "user_id": payload.user_id,
        "user_ratings": payload.user_ratings,
        "seen_movie_ids": list(payload.user_ratings.keys()),
        "disliked_movie_ids": payload.disliked_movie_ids,
        "preferred_genres": payload.preferred_genres,
        "allow_adult": payload.allow_adult,
        "birth_year": payload.birth_year,
    }
    engine = CineMatchChatEngine(
        search_fn=_personalized_catalog_search,
        catalog_movies=list(inference_service.movie_meta.values()),
        rate_limiter=_rate_limiter,
    )
    res = engine.ask(
        message=payload.message,
        user=user_ctx,
        top_n=payload.top_n,
        use_llm=payload.use_llm,
        user_rate_key=str(payload.user_id or "guest"),
    )
    if isinstance(res.get("movies"), list):
        attach_posters_to_dicts(res["movies"])
    return res
