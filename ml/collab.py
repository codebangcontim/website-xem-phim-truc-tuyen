"""
Tầng 1b - Lọc cộng tác bằng phân rã ma trận PureSVD cho bài toán Top-N Recommendation (Task C2).
Phụ trách: Trần Lê Quang Hữu - MSSV: N23DCCN024

Điểm nổi bật kỹ thuật:
1. Dùng `scipy.sparse.linalg.svds` thay cho `scikit-surprise` để tương thích 100%
   với Windows / Python 3.13+ (tránh rủi ro mục 9.2 Kế hoạch v3.0).
2. Xây dựng ma trận tương tác ưu tiên có dấu (preference-weighted interaction matrix):
   các phim được đánh giá tích cực nhận trọng số dương tăng theo số sao, phim bị chê (<= 2.0)
   nhận trọng số âm nhẹ, các phim chưa xem ở trạng thái 0 (chuẩn PureSVD của Cremonesi et al.
   cho bài toán xếp hạng Top-N, tối ưu trực tiếp Recall@10 và NDCG@10 thay vì chỉ tối ưu RMSE).
3. Hỗ trợ **chiếu tức thời (SVD Folding-in)**: `u_scaled = w_new @ V`, `scores = u_scaled @ V^T`
   cho tài khoản mới tạo trên Web ngay khi vừa chọn/chấm vài phim, không cần chờ train lại!
4. Với người dùng mới hoàn toàn (0 tương tác), `collab_score` trả về `np.nan` để
   `LightGBM Ranker` tự động xử lý giá trị thiếu và dồn trọng số sang `content_score`.
"""

from __future__ import annotations

import pickle
from pathlib import Path
from typing import Iterable, Mapping, Sequence

import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix
from scipy.sparse.linalg import svds

from ml.config import CANDIDATES_FROM_SVD, DATA_DIR, MODELS_DIR, SVD_CONFIG

UserInput = int | Mapping[int, float]


def _rating_to_preference_weight(ratings: np.ndarray) -> np.ndarray:
    """
    Chuyển điểm rating tường minh (0.5..5.0) sang cường độ ưa thích cho Top-N PureSVD:
    - 5.0 sao -> +2.5 | 4.5 -> +2.0 | 4.0 -> +1.5 | 3.5 -> +0.8 | 3.0 -> +0.3
    - <= 2.5 sao -> trọng số âm (-0.4 đến -1.0) để đẩy các mẫu tương tự phim bị ghét xuống dưới.
    """
    w = np.where(
        ratings >= 3.0,
        ratings - 2.5,
        -0.35 * (3.0 - ratings),
    )
    return w.astype(np.float32)


class SVDRecommender:
    """Mô hình lọc cộng tác PureSVD cho Tầng 1b của CineMatch."""

    def __init__(self, n_factors: int = SVD_CONFIG["n_factors"], random_state: int = 42):
        self.n_factors = n_factors
        self.random_state = random_state

        self.user_to_idx_: dict[int, int] = {}
        self.idx_to_user_: list[int] = []
        self.movie_to_idx_: dict[int, int] = {}
        self.idx_to_movie_: np.ndarray = np.array([], dtype=int)

        self.U_: np.ndarray = np.array([], dtype=np.float32)
        self.sigma_: np.ndarray = np.array([], dtype=np.float32)
        self.Vt_: np.ndarray = np.array([], dtype=np.float32)
        self.user_factors_scaled_: np.ndarray = np.array([], dtype=np.float32)  # U * Sigma
        self.user_norm_scale_: np.ndarray = np.array([], dtype=np.float32)
        self.user_seen_movies_: dict[int, set[int]] = {}

    def fit(self, ratings_df: pd.DataFrame, all_movie_ids: Iterable[int] | None = None) -> "SVDRecommender":
        """Huấn luyện PureSVD trên tập rating lịch sử (ví dụ T1 hoặc T1+T2)."""
        if ratings_df.empty:
            raise ValueError("Tập ratings_df trống, không thể huấn luyện SVD.")

        users = sorted(ratings_df["user_id"].unique().tolist())
        observed_movies = set(ratings_df["movie_id"].unique().tolist())
        if all_movie_ids is not None:
            observed_movies.update(int(m) for m in all_movie_ids)
        movies = sorted(observed_movies)

        self.user_to_idx_ = {u: i for i, u in enumerate(users)}
        self.idx_to_user_ = users
        self.movie_to_idx_ = {m: j for j, m in enumerate(movies)}
        self.idx_to_movie_ = np.array(movies, dtype=int)

        n_users = len(users)
        n_movies = len(movies)

        u_idx = ratings_df["user_id"].map(self.user_to_idx_).to_numpy()
        m_idx = ratings_df["movie_id"].map(self.movie_to_idx_).to_numpy()
        pref_weights = _rating_to_preference_weight(ratings_df["rating"].to_numpy(dtype=np.float32))

        # Chuẩn hoá theo căn bậc hai số lượt tương tác của user để user chấm 500 phim không lấn át user 20 phim
        user_counts = np.bincount(u_idx, minlength=n_users).astype(np.float32)
        self.user_norm_scale_ = 1.0 / np.sqrt(np.maximum(user_counts, 1.0))
        normed_weights = pref_weights * self.user_norm_scale_[u_idx]

        mat = csr_matrix((normed_weights, (u_idx, m_idx)), shape=(n_users, n_movies), dtype=np.float32)

        k = min(self.n_factors, min(n_users, n_movies) - 1)
        if k < 1:
            raise ValueError("Kích thước ma trận quá nhỏ để phân rã SVD.")

        rng = np.random.default_rng(self.random_state)
        v0 = rng.standard_normal(min(n_users, n_movies)).astype(np.float32)
        u_mat, s_vec, vt_mat = svds(mat, k=k, v0=v0)

        order = np.argsort(s_vec)[::-1]
        self.U_ = u_mat[:, order].astype(np.float32)
        self.sigma_ = s_vec[order].astype(np.float32)
        self.Vt_ = vt_mat[order, :].astype(np.float32)
        self.user_factors_scaled_ = self.U_ * self.sigma_[np.newaxis, :]

        self.user_seen_movies_ = (
            ratings_df.groupby("user_id")["movie_id"].apply(lambda s: set(s.astype(int))).to_dict()
        )
        return self

    def _score_all_items_for_known_user(self, user_idx: int) -> np.ndarray:
        return (self.user_factors_scaled_[user_idx] @ self.Vt_).astype(np.float32)

    def _score_all_items_folding_in(self, user_ratings: Mapping[int, float]) -> np.ndarray | None:
        """
        Chiếu tức thời (SVD Folding-in) cho người dùng mới trên Web:
        Từ ma trận X ≈ U * Sigma * V^T, với vector người dùng mới x_new:
        x_new_hat = (x_new @ V) @ V^T (tốn < 1 ms, cập nhật ngay sau mỗi lượt chấm điểm!).
        """
        valid_pairs = [
            (self.movie_to_idx_[int(mid)], float(r))
            for mid, r in user_ratings.items()
            if int(mid) in self.movie_to_idx_
        ]
        if not valid_pairs:
            return None

        idxs = np.array([p[0] for p in valid_pairs], dtype=int)
        raw_r = np.array([p[1] for p in valid_pairs], dtype=np.float32)
        weights = _rating_to_preference_weight(raw_r) / np.sqrt(float(len(valid_pairs)))

        v_sub = self.Vt_[:, idxs]  # (k, n_rated)
        u_latent = v_sub @ weights  # (k,)
        return (u_latent @ self.Vt_).astype(np.float32)

    def predict_for_movies(
        self,
        user: UserInput,
        movie_ids: Sequence[int],
        cold_as_nan: bool = True,
    ) -> np.ndarray:
        """
        Dự đoán `collab_score` cho danh sách ứng viên `movie_ids`.
        - Nếu `user` là `int`: tra cứu user trong ma trận đã học.
        - Nếu `user` là `dict[movie_id, rating]`: dùng SVD folding-in tức thời.
        - Nếu user hoàn toàn mới (0 tương tác): trả về `np.nan` khi `cold_as_nan=True`
          để LightGBM tự xử lý giá trị thiếu theo đúng Mục 3.3 Kế hoạch v3.0.
        """
        all_scores: np.ndarray | None = None
        if isinstance(user, (int, np.integer)):
            uid = int(user)
            if uid in self.user_to_idx_:
                all_scores = self._score_all_items_for_known_user(self.user_to_idx_[uid])
        elif isinstance(user, Mapping):
            all_scores = self._score_all_items_folding_in(user)

        out = np.full(len(movie_ids), np.nan if cold_as_nan else 0.0, dtype=np.float32)
        if all_scores is None:
            return out

        for pos, mid in enumerate(movie_ids):
            m_idx = self.movie_to_idx_.get(int(mid))
            if m_idx is not None:
                out[pos] = all_scores[m_idx]
        return out

    def candidates(
        self,
        user: UserInput,
        k: int = CANDIDATES_FROM_SVD,
        exclude_movie_ids: set[int] | None = None,
    ) -> list[tuple[int, float]]:
        """
        Sinh Top-K ứng viên từ SVD (hàm chuẩn giao tiếp C -> A theo Mục 4 Bảng phân công).
        Trả về danh sách `(movie_id, collab_score)` giảm dần theo mức độ phù hợp cộng tác.
        """
        all_scores: np.ndarray | None = None
        excluded: set[int] = set(exclude_movie_ids or set())

        if isinstance(user, (int, np.integer)):
            uid = int(user)
            excluded.update(self.user_seen_movies_.get(uid, set()))
            if uid in self.user_to_idx_:
                all_scores = self._score_all_items_for_known_user(self.user_to_idx_[uid])
        elif isinstance(user, Mapping):
            excluded.update(int(m) for m in user.keys())
            all_scores = self._score_all_items_folding_in(user)

        if all_scores is None:
            return []

        scores_copy = all_scores.copy()
        if excluded:
            excl_idxs = [self.movie_to_idx_[m] for m in excluded if m in self.movie_to_idx_]
            if excl_idxs:
                scores_copy[excl_idxs] = -np.inf

        k_eff = min(k, int(np.isfinite(scores_copy).sum()))
        if k_eff <= 0:
            return []

        top_idxs = np.argpartition(scores_copy, -k_eff)[-k_eff:]
        top_idxs = top_idxs[np.argsort(scores_copy[top_idxs])[::-1]]
        return [(int(self.idx_to_movie_[idx]), float(scores_copy[idx])) for idx in top_idxs]

    def save(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "wb") as f:
            pickle.dump(self, f)
        return path

    @staticmethod
    def load(path: Path) -> "SVDRecommender":
        with open(path, "rb") as f:
            obj = pickle.load(f)
        if not isinstance(obj, SVDRecommender):
            raise TypeError(f"File {path} không phải đối tượng SVDRecommender hợp lệ.")
        return obj


_DEFAULT_SVD: SVDRecommender | None = None


def load_default_svd(model_path: Path | None = None) -> SVDRecommender:
    global _DEFAULT_SVD
    target = model_path or (MODELS_DIR / "svd_v1.pkl")
    _DEFAULT_SVD = SVDRecommender.load(target)
    return _DEFAULT_SVD


def candidates(
    user: UserInput,
    k: int = CANDIDATES_FROM_SVD,
    exclude_movie_ids: set[int] | None = None,
) -> list[tuple[int, float]]:
    """Giao diện hàm `collab.candidates(user, k)` theo đúng Bảng phân công Mục 4."""
    global _DEFAULT_SVD
    if _DEFAULT_SVD is None:
        load_default_svd()
    assert _DEFAULT_SVD is not None
    return _DEFAULT_SVD.candidates(user=user, k=k, exclude_movie_ids=exclude_movie_ids)


def train_and_save_svd_v1() -> Path:
    """Chạy độc lập để huấn luyện `svd_v1.pkl` trên T1 (Task C2)."""
    movies_df = pd.read_parquet(DATA_DIR / "movies.parquet")
    t1_df = pd.read_parquet(DATA_DIR / "ratings_T1.parquet")
    model = SVDRecommender(
        n_factors=SVD_CONFIG["n_factors"],
        random_state=SVD_CONFIG["random_state"],
    ).fit(t1_df, all_movie_ids=movies_df["movie_id"].tolist())
    out_path = MODELS_DIR / "svd_v1.pkl"
    model.save(out_path)
    print(
        f"[C2 - SVD] Đã huấn luyện và lưu {out_path} "
        f"(users={len(model.user_to_idx_)}, movies={len(model.movie_to_idx_)}, k={len(model.sigma_)})."
    )
    return out_path


if __name__ == "__main__":
    train_and_save_svd_v1()
