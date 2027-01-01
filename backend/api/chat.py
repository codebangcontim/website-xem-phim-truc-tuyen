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

import logging
from typing import Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field

from backend.auth.dependencies import get_current_user_optional
from backend.db.database import get_db
from backend.db.models import User
from backend.db.user_settings import adult_allowed, history_allowed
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

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/chat", tags=["Pillar 1 - Chat AI (RAG)"])
# Alias A9: POST /chat/search dùng chung engine với POST /api/chat
search_router = APIRouter(prefix="/chat", tags=["Pillar 1 - Chat AI (RAG) - A9"])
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
    session_key: str | None = Field(
        default=None, max_length=64, description="Mã phiên khách để ghi nhận tương tác chat."
    )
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
    user_key = {int(k): float(v) for k, v in user_ratings.items()} or None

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
        # Gộp hai thứ hạng: đúng câu hỏi (nặng hơn) và hợp gu. Chỉ xếp theo gu thì phim lệch
        # câu hỏi có thể nhảy lên đầu.
        taste_rank = {int(rec["movie_id"]): i for i, rec in enumerate(ranked)}
        order = {
            mid: 0.6 * i + 0.4 * taste_rank.get(mid, len(cands)) for i, mid in enumerate(cands)
        }
        shortlist.sort(key=lambda m: -1 if m.get("requested") else order[int(m["movie_id"])])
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


def _bind_identity(payload: ChatRequest, current_user: User | None, db: Session) -> None:
    """
    Danh tính lấy từ token, không tin `user_id` client gửi (tránh ghi hộ người khác và
    tránh nhầm tài khoản web với người dùng MovieLens cùng số).
    """
    payload.user_id = int(current_user.user_id) if current_user is not None else None
    if current_user is not None:
        payload.allow_adult = adult_allowed(db, payload.user_id)
        payload.birth_year = None


def _rate_key(payload: ChatRequest, request: Request) -> str:
    """
    Mỗi tài khoản hoặc mỗi địa chỉ mạng có lượt hỏi riêng. Không dùng `session_key`
    vì khách tự đặt được, đổi khoá là có thêm lượt.
    """
    if payload.user_id is not None:
        return f"user:{payload.user_id}"
    return f"ip:{request.client.host if request.client else 'unknown'}"


def _run_chat(payload: ChatRequest, request: Request) -> dict[str, Any]:
    """Chạy một lượt tìm phim bằng chat (dùng chung cho `/api/chat` và `/chat/search`)."""
    if inference_service.ctx is None:
        inference_service.startup_load()

    user_ctx = {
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
        user_rate_key=_rate_key(payload, request),
    )
    if isinstance(res.get("movies"), list):
        attach_posters_to_dicts(res["movies"])
        for movie in res["movies"]:
            # Văn bản đã chuẩn hoá để tìm kiếm, không dành cho người xem
            movie.pop("overview_index", None)
            movie.pop("cast", None)
            movie.pop("requested", None)
    return res


def _record_chat_query(payload: ChatRequest, result: dict[str, Any]) -> None:
    """Ghi nhận một lượt truy vấn chat vào bảng `interactions` (lỗi chỉ ghi log)."""
    if payload.user_id is None and not (payload.session_key or "").strip():
        return
    movies = result.get("movies") or []
    if not movies:
        return
    try:
        from backend.db.database import get_session_factory
        from backend.db.events import record_interaction

        movie_id = int(movies[0].get("movie_id"))
        returned_ids = [int(m.get("movie_id")) for m in movies if m.get("movie_id") is not None]
        db = get_session_factory()()
        try:
            record_interaction(
                db,
                movie_id=movie_id,
                action="chat_query",
                user_id=payload.user_id,
                session_key=payload.session_key if payload.user_id is None else None,
                context={
                    "query": payload.message[:200],
                    "returned_movie_ids": returned_ids,
                    "surface": "chat",
                },
                result="answered",
            )
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
    except Exception:  # noqa: BLE001 - ghi nhận là bước phụ
        logger.exception(
            "Không ghi được tương tác chat cho user_id=%s session_key=%s",
            payload.user_id,
            payload.session_key,
        )


@router.post("")
def ask_chat_ai(
    payload: ChatRequest,
    request: Request,
    current_user: User | None = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _bind_identity(payload, current_user, db)
    return _run_chat(payload, request)


@search_router.post("/search")
def search_chat_ai(
    payload: ChatRequest,
    request: Request,
    current_user: User | None = Depends(get_current_user_optional),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Alias A9 cho B: tìm phim bằng ngôn ngữ tự nhiên, dùng chung engine với `/api/chat`."""
    _bind_identity(payload, current_user, db)
    res = _run_chat(payload, request)
    if payload.user_id is None or history_allowed(db, payload.user_id):
        _record_chat_query(payload, res)
    return res
