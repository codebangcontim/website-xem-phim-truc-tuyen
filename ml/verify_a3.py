"""
Kiểm thử nhanh nhánh lọc theo nội dung (Task A3).

Cách chạy từ thư mục gốc dự án:
    ./.venv/Scripts/python.exe -m ml.verify_a3

Kiểm tra:
1. Dựng và lưu `models/tfidf.pkl`, nạp lại từ file.
2. `similar(movie_id, k)`: đúng số lượng, giảm dần, không gồm chính nó, phim lạ an toàn.
3. `content_score(user, movies)`: đúng kích thước, trong [-1, 1], không NaN.
4. Cập nhật cho A8: thêm / sửa / xoá phim rồi lưu lại file.
"""

from __future__ import annotations

import atexit
import hashlib
import os
import shutil
import tempfile
from pathlib import Path

# Cô lập hoàn toàn: CSDL SQLite tạm + bản sao tfidf.pkl tạm, không đụng PostgreSQL/tfidf thật.
_ROOT = Path(__file__).resolve().parents[1]
_TMP_DIR = Path(tempfile.mkdtemp(prefix="cinematch_a3_"))
_REAL_TFIDF = _ROOT / "models" / "tfidf.pkl"
_TMP_TFIDF = _TMP_DIR / "tfidf.pkl"
os.environ["DATABASE_URL"] = f"sqlite:///{(_TMP_DIR / 'verify_a3.db').as_posix()}"
atexit.register(lambda: shutil.rmtree(_TMP_DIR, ignore_errors=True))


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


_TFIDF_BEFORE = _sha256(_REAL_TFIDF)
shutil.copyfile(_REAL_TFIDF, _TMP_TFIDF)
os.utime(_TMP_TFIDF, None)

import ml.content as _content_module  # noqa: E402

_content_module.DEFAULT_ARTIFACT_PATH = _TMP_TFIDF
_content_module._INDEX = None

from backend.db import database  # noqa: E402

database._load_dotenv_once()
assert database.get_database_url().startswith("sqlite:///"), "Phải dùng SQLite tạm, không dùng DB thật!"

from backend.db.database import Base, get_engine  # noqa: E402

Base.metadata.create_all(bind=get_engine())

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from ml.content import (  # noqa: E402
    ContentIndex,
    add_or_update_movie,
    build_index,
    content_score,
    load_index,
    load_movies,
    remove_movie,
    similar,
)

DEFAULT_ARTIFACT_PATH = _TMP_TFIDF
CHECKS = 0


def check(condition: bool, message: str) -> None:
    global CHECKS
    CHECKS += 1
    if not condition:
        raise AssertionError(message)
    print(f"  [OK] {message}")


def run() -> None:
    print("\n=== 1. Dựng và lưu tfidf.pkl ===")
    movies = load_movies(reload=True)
    index = build_index(movies)
    check(DEFAULT_ARTIFACT_PATH.exists(), f"Đã tạo {DEFAULT_ARTIFACT_PATH}")
    size_mb = DEFAULT_ARTIFACT_PATH.stat().st_size / 1024 / 1024
    check(size_mb > 0.1, f"File có dữ liệu ({size_mb:.1f} MB)")
    check(len(index.movie_ids_) == len(movies), f"Chỉ mục có đủ {len(index.movie_ids_)} phim")
    check(index.matrix_.shape[0] == len(movies), f"Ma trận TF-IDF: {index.matrix_.shape}")

    reloaded = load_index()
    check(reloaded.matrix_.shape == index.matrix_.shape, "Nạp lại từ tfidf.pkl cho cùng kích thước ma trận")
    check(len(reloaded.movie_to_idx_) == len(index.movie_to_idx_), "Ánh xạ movie_id được giữ nguyên")
    again = reloaded.vectorizer_.transform(
        [index.text_by_movie_[int(index.movie_ids_[0])]]
    )
    # Ma trận lưu đã chuẩn hoá L2, còn transform() trả vector thô -> so bằng Cosine
    cos = float((again @ reloaded.matrix_[0].T).toarray().ravel()[0] / np.linalg.norm(again.toarray()))
    check(abs(cos - 1.0) < 1e-6, f"Vector của phim đầu tiên trùng khớp sau khi nạp lại (cos={cos:.6f})")

    print("\n=== 2. similar(movie_id, k) ===")
    toy_story_id = 1
    results = similar(toy_story_id, 5)
    check(len(results) == 5, f"similar({toy_story_id}, 5) trả đủ 5 phim")
    check(all(r["movie_id"] != toy_story_id for r in results), "Không trả lại chính phim gốc")
    scores = [r["score"] for r in results]
    check(all(0.0 < s <= 1.0 for s in scores), f"Điểm Cosine trong (0, 1]: {[round(s, 3) for s in scores]}")
    check(scores == sorted(scores, reverse=True), "Danh sách xếp giảm dần theo điểm")
    check(all(r["title"] for r in results), "Mỗi kết quả có tiêu đề phim")
    toy_genres = set(index.meta_[toy_story_id]["genres"])
    check(
        any(toy_genres & set(r["genres"]) for r in results),
        f"Phim tương tự chia sẻ thể loại với Toy Story {sorted(toy_genres)}",
    )
    for r in results:
        print(f"       {r['score']:.3f}  {r['title']}  {r['genres']}")

    check(similar(999999, 5) == [], "movie_id không tồn tại -> danh sách rỗng, không lỗi")
    check(similar(toy_story_id, 0) == [], "k = 0 -> danh sách rỗng")

    print("\n=== 3. content_score(user, movies) ===")
    candidates = [1, 2, 3, 10, 50, 260, 999999]
    scores = content_score(1, candidates)
    check(scores.shape == (len(candidates),), f"Trả về đúng {len(candidates)} điểm")
    check(not np.isnan(scores).any(), "Không có NaN")
    check(bool(np.all(np.abs(scores) <= 1.0)), f"Điểm trong [-1, 1]: {[round(float(s), 3) for s in scores]}")
    check(float(np.abs(scores).max()) > 0.0, "Người dùng có lịch sử -> có điểm khác 0")
    check(scores[-1] == 0.0, "Phim không có trong kho -> điểm 0.0")

    profile_scores = content_score({"movie_ids": [1, 3114, 784]}, candidates)
    check(profile_scores.shape == (len(candidates),), "Nhận hồ sơ dạng dict `movie_ids`")
    pair_scores = content_score([(1, 1.0), (3114, 0.8)], candidates)
    check(pair_scores.shape == (len(candidates),), "Nhận hồ sơ dạng [(movie_id, weight)]")
    df_scores = content_score(1, pd.DataFrame({"movie_id": candidates}))
    check(np.allclose(df_scores, scores), "Nhận DataFrame ứng viên, cho cùng kết quả với list")

    cold_scores = content_score(999999, candidates)
    check(bool(np.all(cold_scores == 0.0)), "Người dùng mới, không có lịch sử -> toàn 0.0")

    liked = content_score(1, [3114])
    disliked = content_score([(3114, -1.0)], [3114])
    check(float(liked[0]) >= 0.0, f"Phim hợp gu -> điểm dương ({float(liked[0]):.3f})")
    check(float(disliked[0]) <= 0.0, f"Hồ sơ trọng số âm -> điểm âm ({float(disliked[0]):.3f})")

    user_vec = index.user_vector([(1, 1.0), (3114, 1.0)])
    check(user_vec is not None and user_vec.shape[0] == index.matrix_.shape[1], "Tạo được vector người dùng")
    vec_scores = content_score(user_vec, candidates)
    check(vec_scores.shape == (len(candidates),), "Nhận thẳng vector người dùng đã tính sẵn")

    print("\n=== 4. Cập nhật chỉ mục cho A8 ===")
    temp_dir = Path(tempfile.mkdtemp(prefix="cinematch_a3_"))
    temp_path = temp_dir / "tfidf_copy.pkl"
    copy_index = ContentIndex.load(DEFAULT_ARTIFACT_PATH)

    new_id = 999001
    info = add_or_update_movie(
        {
            "movie_id": new_id,
            "title": "Zebra Adventure (2026)",
            "genres": "Adventure|Animation|Children",
            "keywords": "zebra adventure animation children",
            "overview": "A zebra goes on an adventure with children.",
        },
        index=copy_index,
        path=temp_path,
    )
    check(info["action"] == "added", f"Thêm phim mới -> action={info['action']}")
    check(copy_index.has_movie(new_id), "Phim mới có trong chỉ mục ngay")
    check(temp_path.exists(), "Đã lưu lại file pickle")
    new_similar = similar(new_id, 5, index=copy_index)
    check(len(new_similar) > 0, "similar() của phim mới trả kết quả ngay")
    check(
        all("Animation" in r["genres"] for r in new_similar),
        "Phim mới (hoạt hình/phiêu lưu) được gợi ý cùng nhóm phim hoạt hình",
    )
    for r in new_similar:
        print(f"       {r['score']:.3f}  {r['title']}")

    updated = add_or_update_movie(
        {"movie_id": new_id, "title": "Zebra Adventure (2026)", "genres": "Horror|Mystery"},
        index=copy_index,
        path=temp_path,
    )
    check(updated["action"] == "updated", "Sửa phim -> action=updated")
    changed = similar(toy_story_id, 10, index=copy_index)
    check(all(r["movie_id"] != new_id for r in changed), "Sửa sang thể loại khác -> không còn giống Toy Story")

    reloaded_copy = ContentIndex.load(temp_path)
    check(reloaded_copy.has_movie(new_id), "Nạp lại file sau khi cập nhật vẫn có phim mới")

    check(remove_movie(new_id, index=copy_index, path=temp_path) is True, "Xoá phim khỏi chỉ mục")
    check(copy_index.has_movie(new_id) is False, "Phim đã bị xoá")
    check(similar(new_id, 3, index=copy_index) == [], "similar() phim đã xoá -> rỗng")
    check(reload_missing_words_ok(temp_dir), "Phim toàn từ mới -> tự huấn luyện lại vectorizer")

    print("\n=== 5. Quét toàn kho (kiểm tra độ phủ và độ ổn định) ===")
    rng = np.random.default_rng(42)
    sample_ids = rng.choice(index.movie_ids_, size=200, replace=False)
    hits = 0
    for mid in sample_ids:
        if similar(int(mid), 10, index=index):
            hits += 1
    coverage = hits / len(sample_ids)
    check(coverage >= 0.95, f"{coverage:.1%} phim mẫu có ít nhất 1 phim tương tự")

    all_ids = [int(m) for m in index.movie_ids_]
    user_sample = [int(u) for u in rng.choice(np.arange(1, 611), size=100, replace=False)]
    bad = 0
    spans: list[float] = []
    for uid in user_sample:
        score = content_score(uid, all_ids)
        if np.isnan(score).any() or float(np.abs(score).max()) > 1.0:
            bad += 1
        spans.append(float(np.abs(score).max()))
    check(bad == 0, f"100 người dùng x 9734 phim: không NaN, không vượt [-1, 1]")
    check(min(spans) > 0.0, f"Mọi người dùng mẫu có điểm khác 0 (thấp nhất {min(spans):.3f})")

    check(_sha256(_REAL_TFIDF) == _TFIDF_BEFORE, "models/tfidf.pkl thật không bị thay đổi")

    print(f"\nKẾT QUẢ: {CHECKS} phép kiểm tra đều đạt.")


def reload_missing_words_ok(temp_dir: Path) -> bool:
    """Phim có từ lạ hoàn toàn vẫn phải vào chỉ mục nhờ bước huấn luyện lại."""
    idx = ContentIndex.load(DEFAULT_ARTIFACT_PATH)
    info = add_or_update_movie(
        {"movie_id": 999002, "title": "Qwertyuiop (2026)", "genres": "Zzzqx|Wvvv"},
        index=idx,
        path=temp_dir / "tfidf_oov.pkl",
    )
    return bool(info["vectorizer_refit"]) and idx.has_movie(999002)


if __name__ == "__main__":
    try:
        run()
    except AssertionError as exc:
        print(f"\nTHẤT BẠI: {exc}")
        raise SystemExit(1)
