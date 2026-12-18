"""
Nhánh lọc theo nội dung (Task A3 - Trụ cột 3): TF-IDF + Cosine Similarity.

Phụ trách: Thành viên A.

Mô-đun này làm 4 việc:
1. Tiền xử lý các trường nội dung của phim: `genres`, `keywords`, `overview`,
   `director`, `cast` (và `title`), chịu được giá trị thiếu/rỗng.
2. Huấn luyện `TfidfVectorizer` + ma trận Cosine đã chuẩn hoá L2, lưu ra
   `models/tfidf.pkl` để nạp lại nhanh, không phải tính lại từ đầu.
3. Giao 2 hàm cho phần còn lại của hệ thống:
   - `similar(movie_id, k)`      -> phục vụ "Phim tương tự" và A8 (SQLAdmin).
   - `content_score(user, movies)` -> đặc trưng `content_score` cho LightGBM (Thành viên C).
4. Cập nhật chỉ mục khi A8 thêm/sửa/xoá phim: `add_or_update_movie()`, `remove_movie()`.

Cách dùng nhanh:
    from ml.content import similar, content_score

    similar(1, k=5)                       # 5 phim giống "Toy Story"
    content_score(1, [1, 2, 3, 10])       # điểm nội dung của user 1 với 4 phim

Dòng lệnh:
    python -m ml.content          # (tạo) dựng lại tfidf.pkl từ ml/data/movies.parquet
    python -m ml.verify_a3        # chạy bộ kiểm thử nhanh

Thang điểm:
- Cosine trên vector TF-IDF (không âm) nằm trong [0, 1]. Hồ sơ người dùng có thể
  mang trọng số âm (phim bị chấm thấp / "không quan tâm"), nên `content_score`
  trả về trong [-1, 1]. Giá trị 0.0 = không đủ dữ liệu, không bao giờ là NaN.
"""

from __future__ import annotations

import math
import pickle
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import numpy as np
import pandas as pd
from scipy import sparse
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize

from ml.config import DATA_DIR, MODELS_DIR

# ---------------------------------------------------------------------------
# Đường dẫn & tham số mặc định
# ---------------------------------------------------------------------------
MOVIES_PATH = DATA_DIR / "movies.parquet"
RATINGS_PATH = DATA_DIR / "ratings_clean.parquet"
DEFAULT_ARTIFACT_PATH = MODELS_DIR / "tfidf.pkl"

ARTIFACT_VERSION = "1.0"

# Trọng số từng trường: lặp nội dung trường đó N lần trong câu văn bản.
# `genres` quan trọng nhất với gợi ý phim; `overview` dài nên để 1 lần.
DEFAULT_FIELD_WEIGHTS: dict[str, int] = {
    "genres": 3,
    "keywords": 2,
    "director": 2,
    "cast": 1,
    "tags": 1,
    "title": 1,
    "overview": 1,
}

# Trọng số hồ sơ người dùng khi chỉ có điểm sao MovieLens (thang 0.5 - 5.0)
PROFILE_WEIGHT_BY_RATING: tuple[tuple[float, float], ...] = (
    (4.0, 1.0),    # rating >= 4.0  -> rất thích
    (3.0, 0.3),    # 3.0 - 3.5      -> thích nhẹ
    (2.5, -0.5),   # 2.5 trở xuống  -> không hợp gu (trọng số âm)
)

DEFAULT_VECTORIZER_PARAMS: dict[str, Any] = {
    "max_features": 20000,
    "ngram_range": (1, 2),
    "stop_words": "english",
    "sublinear_tf": True,
    "min_df": 1,
}

_PUNCT_RE = re.compile(r"[^0-9a-z_]+")
_YEAR_RE = re.compile(r"\((\d{4})\)")
_EMPTY_STRINGS = {"", "nan", "none", "null", "n/a", "na"}


# ---------------------------------------------------------------------------
# 1. Tiền xử lý văn bản
# ---------------------------------------------------------------------------
def _to_text(value: Any) -> str:
    """Đổi một ô dữ liệu về chuỗi sạch; `None`/`NaN`/chuỗi rỗng đều thành `""`."""
    if value is None:
        return ""
    if isinstance(value, float) and math.isnan(value):
        return ""
    text = str(value).strip()
    return "" if text.lower() in _EMPTY_STRINGS else text


def _normalize_text(value: Any) -> str:
    """Chữ thường, bỏ dấu câu, gộp khoảng trắng. Giữ `_` để nối cụm tên."""
    text = _to_text(value).lower().replace("|", " ")
    text = _PUNCT_RE.sub(" ", text)
    return " ".join(text.split())


def _join_phrases(value: Any, pattern: str = r"[|,;/]") -> str:
    """
    Nối cụm nhiều từ thành một token: "Sci-Fi" -> "sci_fi",
    "Tom Hanks, Tim Allen" -> "tom_hanks tim_allen".
    Giúp TF-IDF coi tên đạo diễn/diễn viên là một khái niệm, không tách rời.
    """
    tokens: list[str] = []
    for part in re.split(pattern, _to_text(value).lower()):
        clean = _PUNCT_RE.sub(" ", part).strip()
        if clean:
            tokens.append("_".join(clean.split()))
    return " ".join(tokens)


def build_document(row: Mapping[str, Any], field_weights: Mapping[str, int] | None = None) -> str:
    """
    Ghép một dòng phim thành câu văn bản cho TF-IDF.

    Mỗi trường được lặp theo trọng số trong `field_weights` để tăng ảnh hưởng.
    Trường rỗng bị bỏ qua, không tạo token rác.
    """
    weights = field_weights or DEFAULT_FIELD_WEIGHTS
    # `genres_all` = hợp thể loại MovieLens + TMDB (bộ dữ liệu sạch của A1 có cột này)
    genres = _join_phrases(row.get("genres_all")) or _join_phrases(row.get("genres"))
    parts: dict[str, str] = {
        "genres": genres,
        "keywords": _normalize_text(row.get("keywords") or row.get("keywords_text")),
        "director": _join_phrases(row.get("director")),
        "cast": _join_phrases(row.get("cast") or row.get("cast_text")),
        "tags": _normalize_text(row.get("tags_text")),
        "title": _normalize_text(_YEAR_RE.sub("", _to_text(row.get("title")))),
        "overview": _normalize_text(row.get("overview")),
    }

    # Thập niên phát hành từ tiêu đề "(1995)" -> "era_1990s" (tín hiệu nhẹ, không nhiễu tên phim)
    year_match = _YEAR_RE.search(_to_text(row.get("title")))
    if year_match:
        parts["era"] = f"era_{(int(year_match.group(1)) // 10) * 10}s"

    chunks: list[str] = []
    for field, text in parts.items():
        if not text:
            continue
        repeat = max(1, int(weights.get(field, 1)))
        chunks.extend([text] * repeat)
    return " ".join(chunks)


# ---------------------------------------------------------------------------
# 2. Chỉ mục nội dung (vectorizer + ma trận Cosine)
# ---------------------------------------------------------------------------
def _new_vectorizer(params: Mapping[str, Any] | None = None) -> TfidfVectorizer:
    merged = dict(DEFAULT_VECTORIZER_PARAMS)
    if params:
        merged.update(params)
    merged["ngram_range"] = tuple(merged["ngram_range"])
    return TfidfVectorizer(**merged)


class ContentIndex:
    """
    Chỉ mục TF-IDF của toàn bộ kho phim.

    Thuộc tính chính:
        movie_ids_      : mảng `movie_id` theo đúng thứ tự dòng của `matrix_`
        movie_to_idx_   : ánh xạ `movie_id -> dòng`
        matrix_         : ma trận thưa TF-IDF đã chuẩn hoá L2 (n_movies, n_features)
        vectorizer_     : `TfidfVectorizer` đã huấn luyện
        meta_           : thông tin hiển thị của từng phim (title, genres, year)
        text_by_movie_  : câu văn bản gốc của từng phim (để dựng lại chỉ mục)
    """

    def __init__(
        self,
        *,
        movie_ids: np.ndarray,
        matrix: sparse.csr_matrix,
        vectorizer: TfidfVectorizer,
        meta: dict[int, dict[str, Any]],
        text_by_movie: dict[int, str],
        field_weights: Mapping[str, int] | None = None,
        vectorizer_params: Mapping[str, Any] | None = None,
        built_at: str | None = None,
    ) -> None:
        self.movie_ids_ = np.asarray(movie_ids, dtype=np.int64)
        self.matrix_ = matrix.tocsr()
        self.vectorizer_ = vectorizer
        self.meta_ = meta
        self.text_by_movie_ = text_by_movie
        self.field_weights = dict(field_weights or DEFAULT_FIELD_WEIGHTS)
        self.vectorizer_params = dict(vectorizer_params or DEFAULT_VECTORIZER_PARAMS)
        self.built_at = built_at or datetime.now(timezone.utc).isoformat(timespec="seconds")
        self.movie_to_idx_ = {int(m): i for i, m in enumerate(self.movie_ids_)}

    # -- Khởi tạo -----------------------------------------------------------
    @classmethod
    def build(
        cls,
        movies: pd.DataFrame | None = None,
        *,
        field_weights: Mapping[str, int] | None = None,
        vectorizer_params: Mapping[str, Any] | None = None,
    ) -> "ContentIndex":
        """Huấn luyện chỉ mục từ bảng phim (mặc định đọc `ml/data/movies.parquet`)."""
        # Nhận bảng phim có sẵn hoặc đường dẫn tới file parquet
        df = movies if isinstance(movies, pd.DataFrame) else load_movies(movies)
        if "movie_id" not in df.columns:
            raise ValueError("Bảng phim đầu vào cần cột `movie_id`.")
        df = df.copy()
        df["movie_id"] = df["movie_id"].astype(int)
        weights = dict(field_weights or DEFAULT_FIELD_WEIGHTS)
        params = dict(vectorizer_params or DEFAULT_VECTORIZER_PARAMS)

        movie_ids = df["movie_id"].astype(int).to_numpy()
        texts: list[str] = []
        meta: dict[int, dict[str, Any]] = {}
        text_by_movie: dict[int, str] = {}
        for row in df.to_dict("records"):
            mid = int(row["movie_id"])
            text = build_document(row, weights)
            texts.append(text)
            text_by_movie[mid] = text
            meta[mid] = _build_meta(row)

        vectorizer = _new_vectorizer(params)
        matrix = normalize(vectorizer.fit_transform(texts), norm="l2", axis=1).tocsr()
        return cls(
            movie_ids=movie_ids,
            matrix=matrix,
            vectorizer=vectorizer,
            meta=meta,
            text_by_movie=text_by_movie,
            field_weights=weights,
            vectorizer_params=params,
        )

    # -- Lưu / nạp ----------------------------------------------------------
    def to_payload(self) -> dict[str, Any]:
        """Dữ liệu cần lưu vào `tfidf.pkl`."""
        return {
            "version": ARTIFACT_VERSION,
            "built_at": self.built_at,
            "movie_ids": self.movie_ids_,
            "matrix": self.matrix_,
            "vectorizer": self.vectorizer_,
            "meta": self.meta_,
            "text_by_movie": self.text_by_movie_,
            "field_weights": self.field_weights,
            "vectorizer_params": self.vectorizer_params,
        }

    def save(self, path: str | Path | None = None) -> Path:
        """Ghi chỉ mục ra file pickle (mặc định `models/tfidf.pkl`)."""
        target = Path(path) if path is not None else DEFAULT_ARTIFACT_PATH
        target.parent.mkdir(parents=True, exist_ok=True)
        # Ghi ra file tạm rồi đổi tên: tránh làm hỏng tfidf.pkl nếu tiến trình bị ngắt
        temporary = target.with_suffix(".pkl.tmp")
        with temporary.open("wb") as f:
            pickle.dump(self.to_payload(), f, protocol=pickle.HIGHEST_PROTOCOL)
        temporary.replace(target)
        return target

    @classmethod
    def load(cls, path: str | Path | None = None) -> "ContentIndex":
        """Nạp chỉ mục đã lưu; báo lỗi rõ nếu file thiếu hoặc sai phiên bản."""
        target = Path(path) if path is not None else DEFAULT_ARTIFACT_PATH
        if not target.exists():
            raise FileNotFoundError(
                f"Chưa có {target}. Dựng lại bằng: python -m ml.content"
            )
        with target.open("rb") as f:
            payload = pickle.load(f)
        if payload.get("version") != ARTIFACT_VERSION:
            raise ValueError(
                f"tfidf.pkl sai phiên bản ({payload.get('version')} != {ARTIFACT_VERSION}). "
                "Dựng lại bằng: python -m ml.content"
            )
        return cls(
            movie_ids=payload["movie_ids"],
            matrix=payload["matrix"],
            vectorizer=payload["vectorizer"],
            meta=payload["meta"],
            text_by_movie=payload["text_by_movie"],
            field_weights=payload.get("field_weights"),
            vectorizer_params=payload.get("vectorizer_params"),
            built_at=payload.get("built_at"),
        )

    # -- Truy vấn ------------------------------------------------------------
    def has_movie(self, movie_id: int) -> bool:
        return int(movie_id) in self.movie_to_idx_

    def similar(self, movie_id: int, k: int = 10) -> list[dict[str, Any]]:
        """
        `k` phim giống nhất với `movie_id` theo Cosine.

        Trả về danh sách dict `{movie_id, title, genres, year, score}` xếp giảm dần,
        KHÔNG gồm chính phim gốc. Phim không tồn tại hoặc không có chữ nào -> `[]`.
        """
        if k <= 0:
            return []
        idx = self.movie_to_idx_.get(int(movie_id))
        if idx is None:
            return []

        sims = np.asarray((self.matrix_[idx] @ self.matrix_.T).todense()).ravel()
        sims[idx] = -np.inf  # loại chính nó
        # Chỉ lấy phim có chia sẻ ít nhất một token
        candidates = np.where(sims > 0)[0]
        if candidates.size == 0:
            return []
        order = candidates[np.argsort(sims[candidates])[::-1][:k]]

        results: list[dict[str, Any]] = []
        for j in order:
            meta = self.meta_.get(int(self.movie_ids_[j]), {})
            results.append(
                {
                    "movie_id": int(self.movie_ids_[j]),
                    "title": meta.get("title", ""),
                    "genres": meta.get("genres", []),
                    "year": meta.get("year"),
                    "score": round(float(sims[j]), 6),
                }
            )
        return results

    def user_vector(
        self,
        interactions: Sequence[tuple[int, float]],
    ) -> np.ndarray | None:
        """
        Vector sở thích nội dung của người dùng = tổng có trọng số các phim đã tương tác,
        sau đó chuẩn hoá L2. Trả `None` khi không có phim nào dùng được.
        """
        rows: list[int] = []
        weights: list[float] = []
        for movie_id, weight in interactions:
            idx = self.movie_to_idx_.get(int(movie_id))
            if idx is None or not math.isfinite(float(weight)) or abs(float(weight)) < 1e-6:
                continue
            rows.append(idx)
            weights.append(float(weight))
        if not rows:
            return None

        profile = np.asarray(np.asarray(weights, dtype=np.float64) @ self.matrix_[rows]).ravel()
        norm = float(np.linalg.norm(profile))
        if norm <= 1e-9:
            return None
        return (profile / norm).astype(np.float32)

    def score(self, user_vec: np.ndarray | None, movie_ids: Sequence[int]) -> np.ndarray:
        """
        Cosine giữa vector người dùng và từng phim trong `movie_ids`.
        Phim lạ hoặc người dùng chưa có hồ sơ -> 0.0. Kết quả luôn trong [-1, 1].
        """
        out = np.zeros(len(movie_ids), dtype=np.float64)
        if user_vec is None or len(movie_ids) == 0:
            return out

        positions: list[int] = []
        rows: list[int] = []
        for pos, movie_id in enumerate(movie_ids):
            idx = self.movie_to_idx_.get(int(movie_id))
            if idx is not None:
                positions.append(pos)
                rows.append(idx)
        if rows:
            out[positions] = np.asarray(self.matrix_[rows] @ user_vec).ravel()
        return np.clip(np.nan_to_num(out, nan=0.0, posinf=1.0, neginf=-1.0), -1.0, 1.0)

    # -- Cập nhật cho A8 (SQLAdmin) -----------------------------------------
    def upsert_movie(
        self,
        movie: Mapping[str, Any],
        *,
        refit_if_unknown_words: bool = True,
    ) -> dict[str, Any]:
        """
        Thêm mới hoặc cập nhật một phim trong chỉ mục (dùng khi A8 lưu phim).

        - Nếu từ trong phim mới có trong từ vựng: chỉ thay một dòng ma trận (nhanh).
        - Nếu phim toàn từ mới (ví dụ tên riêng lạ): huấn luyện lại vectorizer trên
          toàn bộ văn bản đã lưu (`refit_if_unknown_words=True`).
        Trả về `{"movie_id", "action": "added"|"updated", "vectorizer_refit": bool}`.
        """
        movie_id = int(movie["movie_id"])
        text = build_document(movie, self.field_weights)
        action = "updated" if movie_id in self.movie_to_idx_ else "added"

        self.text_by_movie_[movie_id] = text
        self.meta_[movie_id] = _build_meta(movie)

        vector = self.vectorizer_.transform([text])
        refit = False
        if vector.nnz == 0 and refit_if_unknown_words:
            self._refit()
            vector = self.vectorizer_.transform([text])
            refit = True

        vector = normalize(vector, norm="l2", axis=1).tocsr()
        if action == "updated":
            idx = self.movie_to_idx_[movie_id]
            lil = self.matrix_.tolil()
            lil[idx, :] = 0.0
            lil[idx, :] = vector
            self.matrix_ = lil.tocsr()
        else:
            self.matrix_ = sparse.vstack([self.matrix_, vector], format="csr")
            self.movie_ids_ = np.append(self.movie_ids_, np.int64(movie_id))
            self.movie_to_idx_[movie_id] = len(self.movie_ids_) - 1

        self.built_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        return {"movie_id": movie_id, "action": action, "vectorizer_refit": refit}

    def remove_movie(self, movie_id: int) -> bool:
        """Xoá một phim khỏi chỉ mục. Trả `False` nếu phim không có trong chỉ mục."""
        idx = self.movie_to_idx_.get(int(movie_id))
        if idx is None:
            return False
        keep = np.ones(self.matrix_.shape[0], dtype=bool)
        keep[idx] = False
        self.matrix_ = self.matrix_[keep]
        self.movie_ids_ = self.movie_ids_[keep]
        self.movie_to_idx_ = {int(m): i for i, m in enumerate(self.movie_ids_)}
        self.text_by_movie_.pop(int(movie_id), None)
        self.meta_.pop(int(movie_id), None)
        self.built_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        return True

    def _refit(self) -> None:
        """Huấn luyện lại vectorizer + ma trận từ toàn bộ văn bản đã lưu."""
        texts = [self.text_by_movie_.get(int(m), "") for m in self.movie_ids_]
        self.vectorizer_ = _new_vectorizer(self.vectorizer_params)
        self.matrix_ = normalize(self.vectorizer_.fit_transform(texts), norm="l2", axis=1).tocsr()


def _build_meta(row: Mapping[str, Any]) -> dict[str, Any]:
    """Thông tin ngắn để hiển thị kết quả `similar()`."""
    title = _to_text(row.get("title"))
    year_match = _YEAR_RE.search(title)
    genres_raw = _to_text(row.get("genres"))
    year = row.get("year")
    return {
        "title": title,
        "genres": [g for g in genres_raw.split("|") if g],
        "year": int(year) if year is not None and not pd.isna(year) else (
            int(year_match.group(1)) if year_match else None
        ),
    }


# ---------------------------------------------------------------------------
# 3. Nạp dữ liệu phim
# ---------------------------------------------------------------------------
_MOVIES_CACHE: tuple[float, pd.DataFrame] | None = None
_RATINGS_CACHE: tuple[float, pd.DataFrame] | None = None


def load_movies(path: str | Path | None = None, *, reload: bool = False) -> pd.DataFrame:
    """
    Đọc bảng phim. Có cache theo thời điểm sửa file để A8 ghi xong là đọc lại được.
    Không bao giờ sửa file gốc `ml/data/movies.parquet`.
    """
    global _MOVIES_CACHE
    source = Path(path) if path is not None else MOVIES_PATH
    if not source.exists():
        raise FileNotFoundError(f"Không thấy dữ liệu phim: {source}")
    mtime = source.stat().st_mtime
    if not reload and _MOVIES_CACHE is not None and _MOVIES_CACHE[0] == mtime:
        return _MOVIES_CACHE[1]

    df = pd.read_parquet(source)
    if "movie_id" not in df.columns:
        raise ValueError(f"{source} thiếu cột `movie_id`.")
    df["movie_id"] = df["movie_id"].astype(int)
    _MOVIES_CACHE = (mtime, df)
    return df


def _load_ratings() -> pd.DataFrame | None:
    """Đọc điểm sao MovieLens (dùng khi người dùng chỉ có dữ liệu trong parquet)."""
    global _RATINGS_CACHE
    if not RATINGS_PATH.exists():
        return None
    mtime = RATINGS_PATH.stat().st_mtime
    if _RATINGS_CACHE is not None and _RATINGS_CACHE[0] == mtime:
        return _RATINGS_CACHE[1]
    ratings = pd.read_parquet(RATINGS_PATH, columns=["user_id", "movie_id", "rating"])
    _RATINGS_CACHE = (mtime, ratings)
    return ratings


# ---------------------------------------------------------------------------
# 4. Hàm công khai
# ---------------------------------------------------------------------------
def build_index(
    movies: pd.DataFrame | None = None,
    *,
    path: str | Path | None = None,
    save: bool = True,
) -> ContentIndex:
    """Dựng chỉ mục TF-IDF mới từ bảng phim và (mặc định) lưu ra `tfidf.pkl`."""
    index = ContentIndex.build(movies)
    if save:
        index.save(path)
    return index


def load_index(
    path: str | Path | None = None,
    *,
    rebuild_if_missing: bool = True,
) -> ContentIndex:
    """
    Nạp `tfidf.pkl`. Nếu chưa có thì dựng mới (tuỳ `rebuild_if_missing`).
    Tự dựng lại khi `movies.parquet` mới hơn file pickle.
    """
    target = Path(path) if path is not None else DEFAULT_ARTIFACT_PATH
    if not target.exists():
        if not rebuild_if_missing:
            raise FileNotFoundError(f"Chưa có {target}.")
        return build_index(path=target)

    if path is None and MOVIES_PATH.exists() and MOVIES_PATH.stat().st_mtime > target.stat().st_mtime:
        # Dữ liệu phim mới hơn chỉ mục -> dựng lại để không gợi ý theo dữ liệu cũ
        return build_index(path=target)
    return ContentIndex.load(target)


_INDEX: ContentIndex | None = None


def get_index(path: str | Path | None = None, *, reload: bool = False) -> ContentIndex:
    """Chỉ mục dùng chung (nạp một lần, giữ trong bộ nhớ)."""
    global _INDEX
    if _INDEX is None or reload:
        _INDEX = load_index(path)
    return _INDEX


def similar(movie_id: int, k: int = 10, *, index: ContentIndex | None = None) -> list[dict[str, Any]]:
    """
    `k` phim tương đồng nhất với `movie_id` (Cosine trên TF-IDF).

    Ví dụ:
        similar(1, 5)
        # [{"movie_id": 3114, "title": "Toy Story 2 (1999)", "genres": [...], "score": 0.62}, ...]
    Phim không tồn tại -> danh sách rỗng (không ném lỗi).
    """
    return (index or get_index()).similar(movie_id, k)


def _rating_weight(rating: float) -> float:
    """Quy đổi điểm sao 0.5 - 5.0 thành trọng số hồ sơ (âm nếu không hợp gu)."""
    for threshold, weight in PROFILE_WEIGHT_BY_RATING:
        if rating >= threshold:
            return weight
    return 0.0


def _db_interactions(user_id: int) -> list[tuple[int, float]]:
    """
    Lấy tương tác của người dùng từ hai bảng A2 nếu CSDL đang chạy.
    Lỗi kết nối không làm hỏng tính năng: trả danh sách rỗng.
    """
    try:
        from backend.db.database import get_session_factory
        from backend.db.events import load_signal_rows

        db = get_session_factory()()
        try:
            rows = load_signal_rows(db, user_id)
        finally:
            db.close()
        return [(int(r["movie_id"]), float(r["signal_weight"])) for r in rows]
    except Exception:  # pragma: no cover - CSDL là tuỳ chọn
        return []


def _ratings_interactions(user_id: int) -> list[tuple[int, float]]:
    """Lấy điểm sao MovieLens của người dùng (dùng khi CSDL chưa có tương tác)."""
    ratings = _load_ratings()
    if ratings is None:
        return []
    mine = ratings[ratings["user_id"] == int(user_id)]
    return [(int(m), _rating_weight(float(r))) for m, r in zip(mine["movie_id"], mine["rating"])]


def user_interactions(user: Any) -> list[tuple[int, float]]:
    """
    Chuẩn hoá nhiều kiểu `user` về danh sách `(movie_id, trọng số)`:

    - `int` / `numpy.int64`: `user_id` -> đọc bảng `interactions` (A2), nếu trống thì
      đọc điểm sao trong `ml/data/ratings_clean.parquet`.
    - `Mapping` có `"history"` hoặc cặp `"movie_ids"` + `"weights"`.
    - `Sequence[int]`: danh sách phim đã thích, mỗi phim trọng số 1.0.
    - `Sequence[(movie_id, weight)]`: danh sách cặp có trọng số.
    """
    if isinstance(user, (int, np.integer)):
        uid = int(user)
        rows = _db_interactions(uid)
        return rows if rows else _ratings_interactions(uid)

    if isinstance(user, Mapping):
        if "history" in user:
            return [(int(m), float(w)) for m, w in user["history"]]
        movie_ids = user.get("movie_ids") or user.get("liked_movie_ids") or user.get("movie_id") or []
        weights = user.get("weights")
        if weights is None:
            return [(int(m), 1.0) for m in movie_ids]
        return [(int(m), float(w)) for m, w in zip(movie_ids, weights)]

    if isinstance(user, np.ndarray):
        raise TypeError("Vector đã tính sẵn: truyền trực tiếp vào content_score, không qua user_interactions.")

    pairs: list[tuple[int, float]] = []
    for item in user or []:
        if isinstance(item, Mapping):
            pairs.append((int(item["movie_id"]), float(item.get("weight", 1.0))))
        elif isinstance(item, (tuple, list)) and len(item) == 2:
            pairs.append((int(item[0]), float(item[1])))
        else:
            pairs.append((int(item), 1.0))
    return pairs


def content_score(
    user: Any,
    movies: Sequence[int] | pd.DataFrame | pd.Series,
    *,
    index: ContentIndex | None = None,
) -> np.ndarray:
    """
    Điểm nội dung cho đặc trưng `content_score` của LightGBM (Thành viên C).

    Tham số:
        user   : `user_id` (int), hồ sơ dạng dict/`(movie_id, weight)`, danh sách
                 `movie_id`, hoặc `np.ndarray` vector nội dung đã tính sẵn.
        movies : danh sách `movie_id`, hoặc DataFrame/Series có cột `movie_id`.
        index  : chỉ mục TF-IDF (mặc định dùng chỉ mục dùng chung).

    Trả về: `numpy.ndarray` cùng độ dài với `movies`, giá trị trong [-1, 1],
            0.0 khi phim lạ hoặc người dùng chưa có lịch sử. Không trả NaN.

    Ví dụ:
        content_score(1, [1, 2, 3])           # -> array([...])
        content_score({"movie_ids": [1, 3]}, df_candidates)
    """
    idx = index or get_index()
    movie_ids = _coerce_movie_ids(movies)

    if isinstance(user, np.ndarray):
        if user.shape[0] != idx.matrix_.shape[1]:
            raise ValueError(
                f"Vector người dùng có {user.shape[0]} chiều, từ vựng TF-IDF có "
                f"{idx.matrix_.shape[1]} chiều."
            )
        user_vec = user
    else:
        user_vec = idx.user_vector(user_interactions(user))

    return idx.score(user_vec, movie_ids)


def _coerce_movie_ids(movies: Sequence[int] | pd.DataFrame | pd.Series) -> list[int]:
    """Nhận danh sách id hoặc DataFrame/Series và trả về list `movie_id`."""
    if isinstance(movies, pd.DataFrame):
        if "movie_id" not in movies.columns:
            raise ValueError("DataFrame đầu vào cần cột `movie_id`.")
        return [int(m) for m in movies["movie_id"].tolist()]
    if isinstance(movies, pd.Series):
        return [int(m) for m in movies.tolist()]
    return [int(m) for m in movies]


def add_or_update_movie(
    movie: Mapping[str, Any],
    *,
    index: ContentIndex | None = None,
    path: str | Path | None = None,
    save: bool = True,
) -> dict[str, Any]:
    """
    Cập nhật chỉ mục khi A8 (SQLAdmin) thêm mới hoặc sửa phim, rồi lưu lại `tfidf.pkl`.

    `movie` cần `movie_id`, nên có `title`, `genres`, `keywords`, `overview`,
    `director`, `cast`. Ví dụ:
        add_or_update_movie({"movie_id": 999, "title": "Phim Mới (2026)",
                             "genres": "Adventure|Animation", "keywords": "robot"})

    Trả về `{"movie_id": 999, "action": "added", "vectorizer_refit": False}`.
    """
    idx = index or get_index()
    info = idx.upsert_movie(movie)
    if save:
        idx.save(path)
    return info


def remove_movie(
    movie_id: int,
    *,
    index: ContentIndex | None = None,
    path: str | Path | None = None,
    save: bool = True,
) -> bool:
    """Xoá phim khỏi chỉ mục (gọi khi A8 xoá phim) và lưu lại `tfidf.pkl`."""
    idx = index or get_index()
    removed = idx.remove_movie(movie_id)
    if removed and save:
        idx.save(path)
    return removed


def _main() -> None:
    """Dựng lại `models/tfidf.pkl` từ `ml/data/movies.parquet`."""
    movies = load_movies(reload=True)
    index = build_index(movies)
    path = DEFAULT_ARTIFACT_PATH
    print(f"[A3] Đã dựng chỉ mục: {len(index.movie_ids_)} phim")
    print(f"[A3] Từ vựng TF-IDF: {index.matrix_.shape[1]} token")
    print(f"[A3] Đã lưu: {path} ({path.stat().st_size / 1024 / 1024:.1f} MB)")
    print(f"[A3] Thời điểm: {index.built_at}")
    sample = index.similar(int(index.movie_ids_[0]), 3)
    print(f"[A3] Thử similar({int(index.movie_ids_[0])}, 3): {[s['title'] for s in sample]}")


if __name__ == "__main__":
    _main()
