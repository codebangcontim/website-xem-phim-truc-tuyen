"""
Xây dựng tập dữ liệu huấn luyện xếp hạng Tầng 2 chống rò rỉ dữ liệu (Task C3).
Phụ trách: Trần Lê Quang Hữu - MSSV: N23DCCN024

Quy trình đúng Mục 3.3 Kế hoạch v3.0:
1. Chỉ dùng dữ liệu quá khứ `history_df` (T1 khi huấn luyện, hoặc T1+T2 khi đánh giá T3)
   để huấn luyện Tầng 1 (TF-IDF + SVD) và tính thống kê độ phổ biến / điểm Bayesian.
2. Sinh 50–100 ứng viên cho mỗi người dùng từ hợp ứng viên `TF-IDF ∪ SVD`, loại phim đã xem.
3. Trích xuất đúng 8 đặc trưng `FEATURE_COLS`.
4. Gán nhãn mức độ phù hợp từ tập tương lai kế tiếp `label_df` (T2):
   - rating >= 4.0 -> nhãn 2
   - 3.0 <= rating <= 3.5 -> nhãn 1
   - 0.5 <= rating <= 2.5 -> nhãn 0
   - ứng viên không có tương tác trong T2 -> nhãn 0 ("chưa chọn"), lấy mẫu âm tỷ lệ 1 : 4.
5. Sắp xếp theo `user_id` và xuất mảng `groups` chuẩn cho `LGBMRanker`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Sequence

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize

from ml.collab import SVDRecommender
from ml.config import (
    CANDIDATES_FROM_CONTENT,
    CANDIDATES_FROM_SVD,
    DATA_DIR,
    FEATURE_COLS,
    MAX_CANDIDATES_PER_USER,
    NEGATIVE_SAMPLE_RATIO,
    RELEVANT_THRESHOLD,
)


class FastContentBackbone:
    """
    Bộ tính `content_score` TF-IDF + Cosine tốc độ cao bằng ma trận thưa chuẩn hoá L2.
    - Ưu tiên nạp trực tiếp chỉ mục `models/tfidf.pkl` do Thành viên A (`ml/content.py`,
      20.000 đặc trưng từ `genres_all`, `keywords`, `director`, `cast`, `tags_text`, `overview`)
      để Tầng 1a giữa A và C đồng nhất 100%.
    - Nếu thiếu `models/tfidf.pkl` hoặc tập phim thử nghiệm khác kho chuẩn, tự dựng lại tại chỗ.
    """

    def __init__(self, max_features: int = 20000):
        self.max_features = max_features
        self.vectorizer = TfidfVectorizer(
            max_features=max_features,
            ngram_range=(1, 2),
            stop_words="english",
            sublinear_tf=True,
            min_df=1,
        )
        self.movie_ids_: np.ndarray = np.array([], dtype=int)
        self.movie_to_idx_: dict[int, int] = {}
        self.tfidf_matrix_ = None  # L2-normalized CSR matrix (n_movies, vocab)
        self.source_name_: str = "in_memory"

    def fit(self, movies_df: pd.DataFrame, prefer_shared_index: bool = True) -> "FastContentBackbone":
        # Ưu tiên dùng chung chỉ mục TF-IDF chính thức của Thành viên A (models/tfidf.pkl)
        if prefer_shared_index:
            try:
                from ml.content import ContentIndex, DEFAULT_ARTIFACT_PATH

                if DEFAULT_ARTIFACT_PATH.exists():
                    idx = ContentIndex.load(DEFAULT_ARTIFACT_PATH)
                    req_ids = set(movies_df["movie_id"].astype(int).tolist())
                    if req_ids.issubset(idx.movie_to_idx_.keys()):
                        self.movie_ids_ = idx.movie_ids_.astype(int)
                        self.movie_to_idx_ = dict(idx.movie_to_idx_)
                        self.tfidf_matrix_ = idx.matrix_.tocsr()
                        self.vectorizer = idx.vectorizer_
                        self.source_name_ = f"shared:{DEFAULT_ARTIFACT_PATH.name}"
                        return self
            except Exception:  # noqa: BLE001
                pass

        df = movies_df.sort_values("movie_id").reset_index(drop=True)
        self.movie_ids_ = df["movie_id"].astype(int).to_numpy()
        self.movie_to_idx_ = {int(m): i for i, m in enumerate(self.movie_ids_)}

        genres_col = "genres_all" if "genres_all" in df.columns else "genres"
        genres_text = (
            df[genres_col]
            .fillna("")
            .astype(str)
            .str.replace("|", " ", regex=False)
            .str.replace("-", "_", regex=False)
        )
        keywords_text = df["keywords"].fillna("").astype(str) if "keywords" in df.columns else ""
        overview_text = df["overview"].fillna("").astype(str) if "overview" in df.columns else ""
        director_text = df["director"].fillna("").astype(str) if "director" in df.columns else ""
        cast_text = df["cast"].fillna("").astype(str) if "cast" in df.columns else ""
        tags_text = df["tags_text"].fillna("").astype(str) if "tags_text" in df.columns else ""

        # Trích xuất thập niên phát hành từ tiêu đề (ví dụ "(1994)" -> "era_1990s") để không nhiễu từ vựng tên phim
        years = df["title"].fillna("").astype(str).str.extract(r"\((\d{4})\)", expand=False)
        decades = years.dropna().astype(int).apply(lambda y: f"era_{(y // 10) * 10}s")
        era_text = decades.reindex(df.index, fill_value="")

        corpus = (
            genres_text + " " + genres_text + " " + genres_text + " "
            + keywords_text + " " + keywords_text + " "
            + director_text + " " + director_text + " "
            + cast_text + " " + tags_text + " " + era_text + " "
            + overview_text
        )
        raw_mat = self.vectorizer.fit_transform(corpus)
        self.tfidf_matrix_ = normalize(raw_mat, norm="l2", axis=1).tocsr()
        self.source_name_ = "in_memory"
        return self

    def build_user_vector(
        self,
        interactions: Sequence[tuple[int, float]],
    ) -> np.ndarray | None:
        """
        Tạo vector sở thích nội dung = trung bình có trọng số các phim đã tương tác
        (ưu tiên tương tác gần đây ở cuối danh sách).
        `interactions`: danh sách `(movie_id, rating_or_signal_weight)` theo thứ tự thời gian.
        """
        assert self.tfidf_matrix_ is not None
        idxs: list[int] = []
        weights: list[float] = []
        n_total = len(interactions)

        for pos, (mid, rating_val) in enumerate(interactions):
            m_idx = self.movie_to_idx_.get(int(mid))
            if m_idx is None:
                continue
            # Chuyển đổi điểm rating (0.5-5.0) sang tín hiệu sở thích có dấu
            if rating_val >= 4.0:
                base_w = 1.0
            elif rating_val >= 3.0:
                base_w = 0.25
            elif rating_val <= 2.5 and rating_val > 0:
                base_w = -0.5
            else:
                base_w = float(rating_val)  # trường hợp truyền trực tiếp trọng số tín hiệu (-1..+1)

            recency_boost = 0.6 + 0.4 * ((pos + 1) / max(1, n_total))
            w = base_w * recency_boost
            if abs(w) > 1e-6:
                idxs.append(m_idx)
                weights.append(w)

        if not idxs:
            return None

        sub_mat = self.tfidf_matrix_[idxs]
        w_arr = np.array(weights, dtype=np.float32)
        prof = np.asarray(w_arr @ sub_mat).ravel()
        norm_val = float(np.linalg.norm(prof))
        if norm_val <= 1e-9:
            return None
        return (prof / norm_val).astype(np.float32)

    def score_movies(self, user_vec: np.ndarray | None, movie_ids: Sequence[int]) -> np.ndarray:
        assert self.tfidf_matrix_ is not None
        out = np.zeros(len(movie_ids), dtype=np.float32)
        if user_vec is None:
            return out

        valid_pos = []
        valid_m_idx = []
        for pos, mid in enumerate(movie_ids):
            m_idx = self.movie_to_idx_.get(int(mid))
            if m_idx is not None:
                valid_pos.append(pos)
                valid_m_idx.append(m_idx)
        if valid_m_idx:
            sims = self.tfidf_matrix_[valid_m_idx] @ user_vec
            out[valid_pos] = np.clip(np.asarray(sims).ravel(), -1.0, 1.0)
        return out

    def candidates_from_vector(
        self,
        user_vec: np.ndarray | None,
        k: int = CANDIDATES_FROM_CONTENT,
        exclude_movie_ids: set[int] | None = None,
    ) -> list[tuple[int, float]]:
        assert self.tfidf_matrix_ is not None
        if user_vec is None:
            return []

        sims = np.asarray(self.tfidf_matrix_ @ user_vec).ravel().astype(np.float32)
        if exclude_movie_ids:
            excl_idxs = [self.movie_to_idx_[m] for m in exclude_movie_ids if m in self.movie_to_idx_]
            if excl_idxs:
                sims[excl_idxs] = -np.inf

        k_eff = min(k, int(np.isfinite(sims).sum()))
        if k_eff <= 0:
            return []
        top_idxs = np.argpartition(sims, -k_eff)[-k_eff:]
        top_idxs = top_idxs[np.argsort(sims[top_idxs])[::-1]]
        return [(int(self.movie_ids_[i]), float(sims[i])) for i in top_idxs]


@dataclass
class HistoricalFeatureContext:
    """Bối cảnh thống kê chỉ tính trên dữ liệu quá khứ (chống rò rỉ dữ liệu 100%)."""

    movies_df: pd.DataFrame
    svd_model: SVDRecommender
    content_backbone: FastContentBackbone
    movie_genres: dict[int, set[str]]
    movie_runtime: dict[int, float]
    popularity_score: dict[int, float]
    bayesian_rating: dict[int, float]
    popular_ranking: list[int]
    user_history_seq: dict[int, list[tuple[int, float]]]
    user_seen: dict[int, set[int]]
    user_content_vec: dict[int, np.ndarray | None]
    user_liked_genres: dict[int, set[str]]
    user_genre_affinity: dict[int, dict[str, float]]
    user_recent_genres: dict[int, list[set[str]]]


# Chuẩn hoá tên thể loại đồng nghĩa giữa MovieLens và TMDB để tránh đếm trùng 2 cột cùng nghĩa
GENRE_ALIAS_MAP: dict[str, str] = {
    "Science Fiction": "Sci-Fi",
    "Children": "Family",
}


def normalize_genre_set(raw_genres: str | None) -> set[str]:
    text = str(raw_genres or "")
    out: set[str] = set()
    for token in text.split("|"):
        g = token.strip()
        if not g or g == "(no genres listed)":
            continue
        out.add(GENRE_ALIAS_MAP.get(g, g))
    return out


def build_feature_context(
    movies_df: pd.DataFrame,
    history_df: pd.DataFrame,
    svd_model: SVDRecommender | None = None,
    content_backbone: FastContentBackbone | None = None,
) -> HistoricalFeatureContext:
    """Chuẩn bị toàn bộ thống kê Tầng 1 và đặc trưng lịch sử chỉ từ `history_df`."""
    all_movie_ids = movies_df["movie_id"].astype(int).tolist()
    if svd_model is None:
        svd_model = SVDRecommender().fit(history_df, all_movie_ids=all_movie_ids)
    if content_backbone is None:
        content_backbone = FastContentBackbone().fit(movies_df)

    movie_genres: dict[int, set[str]] = {}
    movie_runtime: dict[int, float] = {}
    for row in movies_df.itertuples(index=False):
        mid = int(row.movie_id)
        g_raw = str(getattr(row, "genres_all", None) or getattr(row, "genres", "") or "")
        movie_genres[mid] = normalize_genre_set(g_raw)
        rt = getattr(row, "runtime", 105.0)
        movie_runtime[mid] = float(rt) if pd.notna(rt) else 105.0

    # Độ phổ biến log-normalized và điểm trung bình hiệu chỉnh Bayesian (m0 = 15)
    stats = history_df.groupby("movie_id")["rating"].agg(["count", "mean"])
    global_mean = float(history_df["rating"].mean()) if not history_df.empty else 3.5
    m0 = 15.0
    max_log_cnt = float(np.log1p(stats["count"].max())) if not stats.empty else 1.0

    popularity_score: dict[int, float] = {}
    bayesian_rating: dict[int, float] = {}
    for mid in all_movie_ids:
        if mid in stats.index:
            cnt = float(stats.loc[mid, "count"])
            avg = float(stats.loc[mid, "mean"])
        else:
            cnt = 0.0
            avg = global_mean
        popularity_score[mid] = float(np.log1p(cnt) / max(1e-6, max_log_cnt))
        bayesian_rating[mid] = float((cnt / (cnt + m0)) * avg + (m0 / (cnt + m0)) * global_mean)

    popular_ranking = sorted(
        all_movie_ids,
        key=lambda m: (bayesian_rating[m] + 0.35 * popularity_score[m]),
        reverse=True,
    )

    # Hồ sơ lịch sử từng người dùng sắp xếp theo thời gian
    hist_sorted = history_df.sort_values(["user_id", "timestamp", "movie_id"])
    user_history_seq: dict[int, list[tuple[int, float]]] = {}
    user_seen: dict[int, set[int]] = {}
    user_content_vec: dict[int, np.ndarray | None] = {}
    user_liked_genres: dict[int, set[str]] = {}
    user_genre_affinity: dict[int, dict[str, float]] = {}
    user_recent_genres: dict[int, list[set[str]]] = {}

    for uid_raw, grp in hist_sorted.groupby("user_id", sort=False):
        uid = int(uid_raw)
        seq = [(int(r.movie_id), float(r.rating)) for r in grp.itertuples(index=False)]
        user_history_seq[uid] = seq
        user_seen[uid] = {m for m, _ in seq}
        user_content_vec[uid] = content_backbone.build_user_vector(seq)

        u_mean = float(np.mean([r for _, r in seq]))
        liked_g: set[str] = set()
        genre_sum: dict[str, float] = {}
        genre_cnt: dict[str, int] = {}
        recent_pos_movies = [m for m, r in seq if r >= RELEVANT_THRESHOLD][-5:]

        for mid, r in seq:
            g_set = movie_genres.get(mid, set())
            if r >= RELEVANT_THRESHOLD:
                liked_g.update(g_set)
            # Chuẩn hoá mức yêu thích thể loại quanh [0, 1]
            norm_pref = np.clip((r - 0.5) / 4.5, 0.0, 1.0)
            for g in g_set:
                genre_sum[g] = genre_sum.get(g, 0.0) + float(norm_pref)
                genre_cnt[g] = genre_cnt.get(g, 0) + 1

        prior_pref = float(np.clip((u_mean - 0.5) / 4.5, 0.0, 1.0))
        g_aff = {
            g: (genre_sum[g] + 2.0 * prior_pref) / (genre_cnt[g] + 2.0)
            for g in genre_sum
        }
        user_liked_genres[uid] = liked_g
        user_genre_affinity[uid] = g_aff
        user_recent_genres[uid] = [movie_genres.get(m, set()) for m in reversed(recent_pos_movies)]

    return HistoricalFeatureContext(
        movies_df=movies_df,
        svd_model=svd_model,
        content_backbone=content_backbone,
        movie_genres=movie_genres,
        movie_runtime=movie_runtime,
        popularity_score=popularity_score,
        bayesian_rating=bayesian_rating,
        popular_ranking=popular_ranking,
        user_history_seq=user_history_seq,
        user_seen=user_seen,
        user_content_vec=user_content_vec,
        user_liked_genres=user_liked_genres,
        user_genre_affinity=user_genre_affinity,
        user_recent_genres=user_recent_genres,
    )


def generate_candidates_for_user(
    ctx: HistoricalFeatureContext,
    user: int | Mapping[int, float],
    max_candidates: int = MAX_CANDIDATES_PER_USER,
    exclude_extra: set[int] | None = None,
) -> list[int]:
    """
    Hợp nhất ứng viên Tầng 1: `TF-IDF (1a) ∪ SVD (1b)` -> giữ tối đa 50-100 ứng viên.
    Xen kẽ thứ hạng từ hai nguồn (round-robin rank fusion) để cả 2 nguồn đều được đại diện công bằng.
    """
    excluded: set[int] = set(exclude_extra or set())
    if isinstance(user, (int, np.integer)):
        uid = int(user)
        excluded.update(ctx.user_seen.get(uid, set()))
        u_vec = ctx.user_content_vec.get(uid)
    else:
        excluded.update(int(m) for m in user.keys())
        seq = [(int(m), float(r)) for m, r in user.items()]
        u_vec = ctx.content_backbone.build_user_vector(seq)

    svd_cands = [m for m, _ in ctx.svd_model.candidates(user, k=CANDIDATES_FROM_SVD, exclude_movie_ids=excluded)]
    cnt_cands = [
        m for m, _ in ctx.content_backbone.candidates_from_vector(
            u_vec, k=CANDIDATES_FROM_CONTENT, exclude_movie_ids=excluded
        )
    ]

    merged: list[int] = []
    seen_in_pool: set[int] = set()
    max_len = max(len(svd_cands), len(cnt_cands))
    for i in range(max_len):
        if i < len(svd_cands) and svd_cands[i] not in seen_in_pool:
            seen_in_pool.add(svd_cands[i])
            merged.append(svd_cands[i])
            if len(merged) >= max_candidates:
                return merged
        if i < len(cnt_cands) and cnt_cands[i] not in seen_in_pool:
            seen_in_pool.add(cnt_cands[i])
            merged.append(cnt_cands[i])
            if len(merged) >= max_candidates:
                return merged

    # Nếu người dùng mới hoàn toàn chưa đủ ứng viên, bổ sung từ phim phổ biến chất lượng cao
    if len(merged) < min(30, max_candidates):
        for mid in ctx.popular_ranking:
            if mid not in excluded and mid not in seen_in_pool:
                seen_in_pool.add(mid)
                merged.append(mid)
                if len(merged) >= max_candidates:
                    break
    return merged


def compute_features_for_user_candidates(
    ctx: HistoricalFeatureContext,
    user: int | Mapping[int, float],
    candidate_ids: Sequence[int],
    free_minutes: float | None = None,
    preferred_genres: set[str] | None = None,
) -> pd.DataFrame:
    """
    Tính bảng 8 đặc trưng chuẩn `FEATURE_COLS` cho một người dùng và danh sách ứng viên.
    Dùng chung cho cả bước huấn luyện offline (C3) và bước suy luận trực tuyến `/recommend` (C4/C5).
    """
    cands = [int(m) for m in candidate_ids]
    if not cands:
        return pd.DataFrame(columns=["movie_id", *FEATURE_COLS])

    if isinstance(user, (int, np.integer)):
        uid = int(user)
        u_vec = ctx.user_content_vec.get(uid)
        liked_g = set(ctx.user_liked_genres.get(uid, set()))
        if preferred_genres:
            liked_g.update(preferred_genres)
        g_aff_map = ctx.user_genre_affinity.get(uid, {})
        recent_g_list = ctx.user_recent_genres.get(uid, [])
    else:
        seq = [(int(m), float(r)) for m, r in user.items()]
        u_vec = ctx.content_backbone.build_user_vector(seq)
        liked_g = set(preferred_genres or set())
        g_aff_map = {}
        for mid, r in seq:
            for g in ctx.movie_genres.get(mid, set()):
                if r >= RELEVANT_THRESHOLD:
                    liked_g.add(g)
                g_aff_map[g] = max(g_aff_map.get(g, 0.5), float(np.clip((r - 0.5) / 4.5, 0.0, 1.0)))
        recent_pos = [m for m, r in seq if r >= RELEVANT_THRESHOLD][-5:]
        recent_g_list = [ctx.movie_genres.get(m, set()) for m in reversed(recent_pos)]

    content_scores = ctx.content_backbone.score_movies(u_vec, cands)
    collab_scores = ctx.svd_model.predict_for_movies(user, cands, cold_as_nan=True)

    # Chuẩn hoá theo truy vấn người dùng (Query-Level Normalization chuẩn Learning-to-Rank)
    # giúp thang điểm content_score và collab_score bất biến khi kích thước dữ liệu T1 -> T1+T2 tăng lên
    if len(cands) > 1:
        c_std = float(np.std(content_scores))
        if c_std > 1e-6:
            content_scores = ((content_scores - float(np.mean(content_scores))) / c_std).astype(np.float32)
        finite_mask = np.isfinite(collab_scores)
        if int(np.sum(finite_mask)) > 1:
            s_vals = collab_scores[finite_mask]
            s_std = float(np.std(s_vals))
            if s_std > 1e-6:
                collab_scores = collab_scores.copy()
                collab_scores[finite_mask] = ((s_vals - float(np.mean(s_vals))) / s_std).astype(np.float32)

    default_aff = float(np.mean(list(g_aff_map.values()))) if g_aff_map else 0.5
    decay_weights = [np.exp(-0.35 * idx) for idx in range(len(recent_g_list))]
    decay_norm = sum(decay_weights) if decay_weights else 1.0

    genre_match_arr = np.zeros(len(cands), dtype=np.float32)
    genre_aff_arr = np.zeros(len(cands), dtype=np.float32)
    pop_arr = np.zeros(len(cands), dtype=np.float32)
    rating_arr = np.zeros(len(cands), dtype=np.float32)
    recency_arr = np.zeros(len(cands), dtype=np.float32)
    duration_arr = np.ones(len(cands), dtype=np.float32)

    for i, mid in enumerate(cands):
        m_genres = ctx.movie_genres.get(mid, set())
        if m_genres and liked_g:
            genre_match_arr[i] = len(m_genres & liked_g) / len(m_genres)
        if m_genres and g_aff_map:
            genre_aff_arr[i] = float(np.mean([g_aff_map.get(g, default_aff) for g in m_genres]))
        else:
            genre_aff_arr[i] = default_aff

        pop_arr[i] = ctx.popularity_score.get(mid, 0.0)
        rating_arr[i] = ctx.bayesian_rating.get(mid, 3.5)

        if m_genres and recent_g_list:
            rec_score = sum(
                w * (len(m_genres & rg) / len(m_genres))
                for w, rg in zip(decay_weights, recent_g_list)
                if rg
            )
            recency_arr[i] = float(rec_score / decay_norm)

        if free_minutes is not None and free_minutes > 0:
            rt = ctx.movie_runtime.get(mid, 105.0)
            if rt <= free_minutes + 10:
                # Vừa khít thời gian rảnh được thưởng điểm cao nhất
                diff_under = max(0.0, free_minutes - rt)
                duration_arr[i] = float(np.clip(1.0 - diff_under / 180.0, 0.5, 1.0))
            else:
                over = rt - free_minutes
                duration_arr[i] = float(np.clip(1.0 - over / 45.0, 0.0, 1.0))

    df = pd.DataFrame(
        {
            "movie_id": cands,
            "content_score": content_scores,
            "collab_score": collab_scores,
            "genre_match": genre_match_arr,
            "user_genre_affinity": genre_aff_arr,
            "popularity_score": pop_arr,
            "rating_score": rating_arr,
            "recency_feature": recency_arr,
            "duration_match": duration_arr,
        }
    )
    return df[["movie_id", *FEATURE_COLS]]


def rating_to_relevance_label(rating: float) -> int:
    """Ánh xạ rating sang nhãn mức độ phù hợp 2 / 1 / 0 theo đúng Mục 3.3 Kế hoạch v3.0."""
    if rating >= 4.0:
        return 2
    if rating >= 3.0:
        return 1
    return 0


def build_ranking_training_dataframe(
    ctx: HistoricalFeatureContext,
    label_df: pd.DataFrame,
    negative_ratio: int = NEGATIVE_SAMPLE_RATIO,
    random_state: int = 42,
) -> tuple[pd.DataFrame, np.ndarray]:
    """
    Sinh bảng huấn luyện xếp hạng trên tập `label_df` (T2).
    Trả về `(ranking_df, groups)` đã sắp xếp chuẩn theo `user_id`.
    """
    rng = np.random.default_rng(random_state)
    user_t2_map: dict[int, dict[int, float]] = {}
    for row in label_df.itertuples(index=False):
        user_t2_map.setdefault(int(row.user_id), {})[int(row.movie_id)] = float(row.rating)

    rows_list: list[pd.DataFrame] = []
    for uid in sorted(user_t2_map.keys()):
        t2_ratings = user_t2_map[uid]
        cands = generate_candidates_for_user(ctx, uid, max_candidates=MAX_CANDIDATES_PER_USER)
        if not cands:
            continue

        interacted = [m for m in cands if m in t2_ratings]
        uninteracted = [m for m in cands if m not in t2_ratings]
        if not interacted:
            continue

        # Lấy mẫu ứng viên chưa tương tác theo tỷ lệ 1 : negative_ratio (Mục 3.3)
        n_neg = min(len(uninteracted), max(negative_ratio, negative_ratio * len(interacted)))
        if n_neg > 0:
            sampled_neg = rng.choice(uninteracted, size=n_neg, replace=False).tolist()
        else:
            sampled_neg = []

        selected_movies = interacted + [int(m) for m in sampled_neg]
        feat_df = compute_features_for_user_candidates(ctx, uid, selected_movies)
        labels = [
            rating_to_relevance_label(t2_ratings[m]) if m in t2_ratings else 0
            for m in feat_df["movie_id"].tolist()
        ]
        # LambdaRank cần nhóm có ít nhất 1 mẫu dương (label > 0) và >= 2 ứng viên
        if max(labels) == 0 or len(labels) < 2:
            continue

        feat_df.insert(0, "user_id", uid)
        feat_df["label"] = np.array(labels, dtype=np.int32)
        rows_list.append(feat_df)

    if not rows_list:
        raise RuntimeError("Không tạo được tập huấn luyện xếp hạng (kiểm tra lại dữ liệu T1/T2).")

    ranking_df = pd.concat(rows_list, ignore_index=True)
    ranking_df = ranking_df.sort_values(["user_id", "movie_id"]).reset_index(drop=True)
    groups = ranking_df.groupby("user_id", sort=False).size().to_numpy(dtype=np.int32)
    return ranking_df, groups


def run_build_and_save_ranking_data() -> Path:
    """Chạy độc lập để xuất `ml/data/ranking_train_T2.parquet` (Task C3)."""
    movies_df = pd.read_parquet(DATA_DIR / "movies.parquet")
    t1_df = pd.read_parquet(DATA_DIR / "ratings_T1.parquet")
    t2_df = pd.read_parquet(DATA_DIR / "ratings_T2.parquet")

    ctx = build_feature_context(movies_df, t1_df)
    ranking_df, groups = build_ranking_training_dataframe(ctx, t2_df)

    out_path = DATA_DIR / "ranking_train_T2.parquet"
    ranking_df.to_parquet(out_path, index=False)
    label_counts = ranking_df["label"].value_counts().to_dict()
    print(
        f"[C3 - Ranking Data] Đã lưu {out_path}: {len(ranking_df)} dòng, "
        f"{len(groups)} nhóm user, phân bố nhãn={label_counts}."
    )
    return out_path


if __name__ == "__main__":
    run_build_and_save_ranking_data()
