"""
Dịch vụ nạp mô hình một lần (Singleton) và suy luận khuyến nghị 2 tầng có dự phòng phân tầng.
Phụ trách tích hợp Học máy (Trụ cột 2): Trần Lê Quang Hữu - MSSV: N23DCCN024
"""

from __future__ import annotations

import logging
import threading
import time
import zlib
from typing import Any

import numpy as np
import pandas as pd

from backend.schemas.recommendation import (
    RecommendedMovieItem,
    RecommendRequest,
    RecommendResponse,
)
from ml.build_ranking_data import (
    HistoricalFeatureContext,
    build_feature_context,
    compute_features_for_user_candidates,
    generate_candidates_for_user,
)
from ml.collab import SVDRecommender
from ml.config import DATA_DIR, EXPLORATION_SLOTS, MAX_CANDIDATES_PER_USER, RELEVANT_THRESHOLD
from backend.services.catalog_service import poster_url
from ml.explain import explain as build_shap_explanation
from ml.exploration import select_with_exploration
from ml.prepare_dev_data import prepare_parquet_datasets
from ml.ranker import CineMatchRanker
from ml.registry import ModelRegistry

logger = logging.getLogger("cinematch.inference")

MOVIE_COLUMNS = [
    "movie_id",
    "tmdb_id",
    "title",
    "genres",
    "genres_all",
    "keywords",
    "overview",
    "director",
    "cast",
    "runtime",
    "adult",
    "vote_average",
    "vote_count",
    "popularity",
    "year",
    "created_at",
    "poster_path",
]


def _read_movies_from_db() -> pd.DataFrame | None:
    """Đọc kho phim từ bảng `movies` (nguồn admin sửa). Trả None nếu không đọc được."""
    try:
        from sqlalchemy import select

        from backend.db.database import get_session_factory
        from backend.db.models import Movie

        session = get_session_factory()()
        try:
            rows = session.scalars(select(Movie)).all()
            if not rows:
                return None
            records = []
            for row in rows:
                records.append({col: getattr(row, col, None) for col in MOVIE_COLUMNS})
            return pd.DataFrame(records)
        finally:
            session.close()
    except Exception:  # noqa: BLE001 - CSDL lỗi thì dùng parquet
        logger.exception("Không đọc được bảng movies từ CSDL, dùng movies.parquet")
        return None


class RecommendationInferenceService:
    """Nạp sẵn mô hình & ma trận đặc trưng khi khởi động FastAPI (Mục 6.1 Kế hoạch v3.0)."""

    def __init__(self) -> None:
        self.registry = ModelRegistry()
        self.active_version: str = "unloaded"
        self.svd_model: SVDRecommender | None = None
        self.ranker_model: CineMatchRanker | None = None
        self.ctx: HistoricalFeatureContext | None = None
        self.movie_meta: dict[int, dict[str, Any]] = {}
        self.good_exploration_pool: list[int] = []
        self._history_df: pd.DataFrame | None = None
        self._catalog_lock = threading.Lock()

    def _load_movie_frame(self) -> pd.DataFrame:
        """Lấy kho phim: ưu tiên bảng `movies` trong CSDL, nếu trống thì dùng parquet."""
        movies_df = _read_movies_from_db()
        if movies_df is None or movies_df.empty:
            movies_df = pd.read_parquet(DATA_DIR / "movies.parquet")
        # Bổ sung các cột thiếu để phần tính đặc trưng xử lý an toàn
        for col in ("genres_all", "keywords", "overview", "director", "cast", "runtime", "adult", "tmdb_id"):
            if col not in movies_df.columns:
                movies_df[col] = None
        return movies_df

    def _apply_movie_catalog(self, movies_df: pd.DataFrame) -> None:
        """Dựng lại metadata phim, ma trận TF-IDF nội dung và kho khám phá từ DataFrame phim."""
        assert self._history_df is not None
        self.ctx = build_feature_context(movies_df, self._history_df, svd_model=self.svd_model)

        self.movie_meta = {}
        for row in movies_df.itertuples(index=False):
            mid = int(row.movie_id)
            genres_raw = str(getattr(row, "genres", "") or "")
            genres_list = [
                g.strip() for g in genres_raw.split("|") if g.strip() and g.strip() != "(no genres listed)"
            ]
            self.movie_meta[mid] = {
                "movie_id": mid,
                "tmdb_id": int(row.tmdb_id) if pd.notna(getattr(row, "tmdb_id", None)) else None,
                "title": str(getattr(row, "title", f"Movie #{mid}")),
                "genres": genres_list,
                "runtime": float(getattr(row, "runtime", 105.0)) if pd.notna(getattr(row, "runtime", None)) else None,
                "adult": bool(getattr(row, "adult", False)),
                "poster_url": poster_url(getattr(row, "poster_path", None)),
                # Bản đã chuẩn hoá cho TF-IDF: chỉ đưa vào yêu cầu gửi LLM, không hiện cho người xem
                "overview_index": str(getattr(row, "overview", "") or ""),
                "year": int(row.year) if pd.notna(getattr(row, "year", None)) else None,
                "director": str(getattr(row, "director", "") or ""),
                "cast": str(getattr(row, "cast", "") or ""),
            }

        assert self.ctx is not None
        self.good_exploration_pool = [
            m for m in self.movie_meta
            if self.ctx.bayesian_rating.get(m, 3.5) >= 3.45 and self.ctx.popularity_score.get(m, 0.0) <= 0.65
        ] or list(self.movie_meta.keys())

    def reload_movie_catalog(self) -> int:
        """Nạp lại kho phim từ CSDL ngay sau khi admin thêm/sửa/xoá phim. Trả số phim."""
        with self._catalog_lock:
            if self._history_df is None or self.svd_model is None:
                self.startup_load()
                return len(self.movie_meta)
            movies_df = self._load_movie_frame()
            self._apply_movie_catalog(movies_df)
            logger.info("Đã nạp lại kho phim cho bộ khuyến nghị: %s phim", len(self.movie_meta))
            return len(self.movie_meta)

    def startup_load(self) -> None:
        """Nạp dữ liệu đệm, phiên bản mô hình đang kích hoạt và kho phim."""
        prepare_parquet_datasets(force=False)
        t1_df = pd.read_parquet(DATA_DIR / "ratings_T1.parquet")
        t2_df = pd.read_parquet(DATA_DIR / "ratings_T2.parquet")
        self._history_df = pd.concat([t1_df, t2_df], ignore_index=True)

        ver, svd_model, ranker_model = self.registry.load_active_models()
        self.active_version = ver
        self.svd_model = svd_model
        self.ranker_model = ranker_model

        with self._catalog_lock:
            self._apply_movie_catalog(self._load_movie_frame())

    def _find_most_similar_liked_title(self, candidate_id: int, liked_movie_ids: list[int]) -> str | None:
        """Tìm phim đã thích có độ tương đồng nội dung + thể loại cao nhất với phim đang đề xuất."""
        if not liked_movie_ids or self.ctx is None:
            return None
        cb = self.ctx.content_backbone
        cand_idx = cb.movie_to_idx_.get(candidate_id)
        if cand_idx is None or cb.tfidf_matrix_ is None:
            return None

        valid_liked = [m for m in liked_movie_ids if m in cb.movie_to_idx_ and m != candidate_id]
        if not valid_liked:
            return None
        liked_idxs = [cb.movie_to_idx_[m] for m in valid_liked]
        cand_vec = cb.tfidf_matrix_[cand_idx]
        tfidf_sims = (cb.tfidf_matrix_[liked_idxs] @ cand_vec.T).toarray().ravel()

        cand_genres = self.ctx.movie_genres.get(candidate_id, set())
        combined_scores = []
        for pos, mid in enumerate(valid_liked):
            g_liked = self.ctx.movie_genres.get(mid, set())
            union_len = len(cand_genres | g_liked)
            jacc = (len(cand_genres & g_liked) / union_len) if union_len > 0 else 0.0
            combined_scores.append(float(tfidf_sims[pos]) + 0.5 * jacc)

        best_mid = valid_liked[int(np.argmax(combined_scores))]
        return self.movie_meta.get(best_mid, {}).get("title")

    def _build_reason_text(
        self,
        movie_id: int,
        contribs: dict[str, float],
        liked_movie_ids: list[int],
        preferred_genres: set[str],
        free_minutes: float | None,
        is_exploration: bool,
    ) -> str:
        """Sinh câu giải thích kiểm chứng được từ SHAP `pred_contrib` và dữ liệu thực."""
        meta = self.movie_meta.get(movie_id, {})
        m_genres = meta.get("genres", [])
        runtime = meta.get("runtime")

        if is_exploration:
            new_genres = [g for g in m_genres if g not in preferred_genres]
            if new_genres:
                return f"Khám phá mới: mở rộng sang thể loại {new_genres[0]} được đánh giá tốt"
            return "Khám phá mới: phim hay ít người biết dành riêng cho bạn"

        if free_minutes is not None and runtime is not None and runtime <= free_minutes + 10:
            if contribs.get("duration_match", 0.0) >= 0.0 or len(liked_movie_ids) == 0:
                matched_title = self._find_most_similar_liked_title(movie_id, liked_movie_ids)
                if matched_title:
                    return f"Vì bạn thích «{matched_title}» · Dài {int(runtime)} phút vừa thời gian rảnh"
                return f"Dài {int(runtime)} phút – vừa với thời gian rảnh bạn chọn"

        # Ưu tiên đặc trưng cá nhân hoá có đóng góp SHAP dương lớn nhất
        personal_keys = ["content_score", "collab_score", "genre_match", "user_genre_affinity", "recency_feature"]
        best_feat = max(personal_keys, key=lambda k: contribs.get(k, -999.0))

        if best_feat == "content_score":
            matched_title = self._find_most_similar_liked_title(movie_id, liked_movie_ids)
            if matched_title:
                return f"Vì bạn thích «{matched_title}» và có nội dung tương đồng"
        if best_feat in ("genre_match", "user_genre_affinity", "recency_feature") and m_genres:
            overlap = [g for g in m_genres if g in preferred_genres]
            g_label = overlap[0] if overlap else m_genres[0]
            return f"Phù hợp gu phim {g_label} bạn thường quan tâm"
        if best_feat == "collab_score":
            matched_title = self._find_most_similar_liked_title(movie_id, liked_movie_ids)
            if matched_title:
                return f"Người xem thích «{matched_title}» cũng đánh giá rất cao phim này"
            return "Được cộng đồng có cùng gu thưởng thức với bạn yêu thích"

        if m_genres:
            return f"Nổi bật trong thể loại {', '.join(m_genres[:2])}"
        return "Phim được đánh giá cao phù hợp hồ sơ của bạn"

    def _filter_safety_and_context(
        self,
        movie_ids: list[int],
        excluded_ids: set[int],
        allow_adult: bool,
        free_minutes: float | None,
    ) -> list[int]:
        """Luật cứng an toàn (đã xem, đã chê, độ tuổi) và lọc ngữ cảnh thời lượng."""
        filtered = []
        for mid in movie_ids:
            if mid in excluded_ids:
                continue
            meta = self.movie_meta.get(mid)
            if not meta:
                continue
            if not allow_adult and meta.get("adult", False):
                continue
            if free_minutes is not None and free_minutes > 0:
                rt = meta.get("runtime")
                if rt is not None and rt > free_minutes + 15:
                    continue
            filtered.append(mid)
        return filtered

    def recommend(self, req: RecommendRequest) -> RecommendResponse:
        t0 = time.perf_counter()
        if self.ctx is None or self.ranker_model is None:
            self.startup_load()
        assert self.ctx is not None

        excluded: set[int] = set(int(m) for m in req.disliked_movie_ids)
        pref_genres: set[str] = set(req.preferred_genres)
        liked_movies: list[int] = []

        # Xác định đầu vào người dùng (ưu tiên user_ratings tức thời nếu Web gửi lên)
        user_key: int | dict[int, float] | None = None
        if req.user_ratings:
            clean_map = {int(k): float(v) for k, v in req.user_ratings.items()}
            user_key = clean_map
            excluded.update(clean_map.keys())
            liked_movies = [m for m, r in clean_map.items() if r >= RELEVANT_THRESHOLD]
            for m in liked_movies:
                pref_genres.update(self.ctx.movie_genres.get(m, set()))
        elif req.user_id is not None and int(req.user_id) in self.ctx.user_seen:
            uid = int(req.user_id)
            user_key = uid
            excluded.update(self.ctx.user_seen.get(uid, set()))
            liked_movies = [
                m for m, r in self.ctx.user_history_seq.get(uid, []) if r >= RELEVANT_THRESHOLD
            ][-10:]
            pref_genres.update(self.ctx.user_liked_genres.get(uid, set()))

        # Dự phòng phân tầng (Mục 4.2 Kế hoạch v3.0): không bao giờ trả về trang chủ trống
        try:
            if user_key is None:
                # Người dùng mới bỏ qua bước chọn phim ban đầu -> Phim phổ biến theo thể loại / toàn kho
                base_pool = self._filter_safety_and_context(
                    self.ctx.popular_ranking,
                    excluded_ids=excluded,
                    allow_adult=req.allow_adult,
                    free_minutes=req.free_minutes,
                )
                if pref_genres:
                    genre_matched = [
                        m for m in base_pool if (set(self.movie_meta[m]["genres"]) & pref_genres)
                    ]
                    if len(genre_matched) >= req.top_k:
                        base_pool = genre_matched

                selected = base_pool[: req.top_k]
                items = [
                    RecommendedMovieItem(
                        movie_id=m,
                        tmdb_id=self.movie_meta[m]["tmdb_id"],
                        title=self.movie_meta[m]["title"],
                        genres=self.movie_meta[m]["genres"],
                        runtime=self.movie_meta[m]["runtime"],
                        poster_url=self.movie_meta[m]["poster_url"],
                        score=round(float(self.ctx.bayesian_rating.get(m, 3.5)), 4),
                        is_exploration=False,
                        reason=(
                            f"Phim thịnh hành thuộc thể loại {', '.join(self.movie_meta[m]['genres'][:2])}"
                            if pref_genres
                            else "Phim thịnh hành được cộng đồng đánh giá cao"
                        ),
                    )
                    for m in selected
                ]
                return RecommendResponse(
                    model_version=self.active_version,
                    fallback_used="popular_cold_start",
                    latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                    items=items,
                )

            # Luồng chính 2 tầng: Tầng 1 (TF-IDF U SVD) -> Luật lọc -> Tầng 2 (LightGBM Ranker)
            raw_candidates = generate_candidates_for_user(
                self.ctx,
                user=user_key,
                max_candidates=MAX_CANDIDATES_PER_USER,
                exclude_extra=excluded,
            )
            candidates = self._filter_safety_and_context(
                raw_candidates,
                excluded_ids=excluded,
                allow_adult=req.allow_adult,
                free_minutes=req.free_minutes,
            )
            if len(candidates) < req.top_k:
                extra_pop = self._filter_safety_and_context(
                    self.ctx.popular_ranking[:300],
                    excluded_ids=excluded | set(candidates),
                    allow_adult=req.allow_adult,
                    free_minutes=req.free_minutes,
                )
                candidates.extend(extra_pop[: max(0, 40 - len(candidates))])

            feat_df = compute_features_for_user_candidates(
                self.ctx,
                user=user_key,
                candidate_ids=candidates,
                free_minutes=req.free_minutes,
                preferred_genres=pref_genres,
            )
            assert self.ranker_model is not None
            ranked_records = self.ranker_model.rank_candidates_df(feat_df)
            record_map = {rec["movie_id"]: rec for rec in ranked_records}
            ordered_ids = [rec["movie_id"] for rec in ranked_records]

            if req.enable_exploration and req.top_k >= 5:
                exp_slots = min(EXPLORATION_SLOTS, max(1, req.top_k // 5))
                safe_good_pool = self._filter_safety_and_context(
                    self.good_exploration_pool,
                    excluded_ids=excluded,
                    allow_adult=req.allow_adult,
                    free_minutes=req.free_minutes,
                )
                selected_entries = select_with_exploration(
                    ordered_ids,
                    movie_genres_map=self.ctx.movie_genres,
                    seen_ids=excluded,
                    good_catalog_pool=safe_good_pool,
                    k=req.top_k,
                    explore_slots=exp_slots,
                    # crc32 thay cho hash(): hash chuỗi của Python đổi theo mỗi lần khởi động
                    seed=zlib.crc32(str(user_key).encode("utf-8")),
                )
            else:
                selected_entries = [
                    {"movie_id": mid, "is_exploration": False, "exploration_type": None}
                    for mid in ordered_ids[: req.top_k]
                ]

            items = []
            for entry in selected_entries:
                mid = int(entry["movie_id"])
                meta = self.movie_meta[mid]
                rec_info = record_map.get(mid, {"score": 0.0, "contribs": {}, "top_reasons": []})
                is_exp = bool(entry["is_exploration"])
                matched_title = self._find_most_similar_liked_title(mid, liked_movies)
                reason = build_shap_explanation(
                    user={
                        "preferred_genres": list(pref_genres),
                        "matched_liked_title": matched_title,
                    },
                    movie=meta,
                    contribs=rec_info["contribs"],
                    context={"free_minutes": req.free_minutes},
                    is_exploration=is_exp,
                    exploration_type=entry.get("exploration_type"),
                )
                items.append(
                    RecommendedMovieItem(
                        movie_id=mid,
                        tmdb_id=meta["tmdb_id"],
                        title=meta["title"],
                        genres=meta["genres"],
                        runtime=meta["runtime"],
                        poster_url=meta["poster_url"],
                        score=round(float(rec_info["score"]), 4),
                        is_exploration=is_exp,
                        reason=reason,
                        top_reasons=rec_info["top_reasons"],
                        feature_contributions={
                            k: round(float(v), 4) for k, v in rec_info["contribs"].items()
                        },
                    )
                )

            return RecommendResponse(
                model_version=self.active_version,
                fallback_used=None,
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                items=items,
            )

        except Exception as exc:  # noqa: BLE001
            # Dự phòng khẩn cấp: không để lỗi mô hình làm sập giao diện người dùng
            safe_pop = self._filter_safety_and_context(
                self.ctx.popular_ranking[:100],
                excluded_ids=excluded,
                allow_adult=req.allow_adult,
                free_minutes=req.free_minutes,
            )[: req.top_k]
            items = [
                RecommendedMovieItem(
                    movie_id=m,
                    tmdb_id=self.movie_meta[m]["tmdb_id"],
                    title=self.movie_meta[m]["title"],
                    genres=self.movie_meta[m]["genres"],
                    runtime=self.movie_meta[m]["runtime"],
                    poster_url=self.movie_meta[m]["poster_url"],
                    score=round(float(self.ctx.bayesian_rating.get(m, 3.5)), 4),
                    is_exploration=False,
                    reason="Đề xuất từ danh sách phim nổi bật được yêu thích",
                )
                for m in safe_pop
            ]
            return RecommendResponse(
                model_version=self.active_version,
                fallback_used=f"emergency_popular_fallback ({type(exc).__name__})",
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                items=items,
            )


inference_service = RecommendationInferenceService()
