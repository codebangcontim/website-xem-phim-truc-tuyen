"""
Kiểm thử hồ sơ sở thích A4 và cơ chế làm mới tức thời A5.

Cách chạy từ thư mục gốc dự án:
    ./.venv/Scripts/python.exe -m ml.verify_a4_a5

Dùng CSDL SQLite tạm, KHÔNG ghi vào CSDL thật trong `.env`.

Kiểm tra:
1. Người dùng mới (cold-start) -> `has_profile=False`, không có vector.
2. Lọc nhiễu: xem dưới 10 giây không vào vector/thể loại.
3. Suy giảm 30 ngày: tương tác cũ 30 ngày chỉ còn 0.5 trọng số.
4. Tín hiệu âm: vào `excluded_movie_ids`; quá hạn 168 giờ thì không loại trừ.
5. Thể loại ưa thích và phim ảnh hưởng mạnh nhất xếp đúng.
6. Gộp điểm sao nền từ `ratings_clean.parquet`.
7. A5: sau tương tác mới, hồ sơ đổi ngay (cache + refresh qua API).
"""

from __future__ import annotations

import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

_TMP_DIR = tempfile.mkdtemp(prefix="cinematch_a4_")
os.environ["DATABASE_URL"] = f"sqlite:///{(Path(_TMP_DIR) / 'profile_verify.db').as_posix()}"
os.environ.setdefault("JWT_SECRET_KEY", "jwt_verify_a4_secret_0123456789abcdef")
os.environ.setdefault("JWT_ALGORITHM", "HS256")

import numpy as np  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from backend.api.events import router as events_router  # noqa: E402
from backend.api.profile import router as profile_router  # noqa: E402
from backend.auth.security import create_access_token  # noqa: E402
from backend.db.database import Base, get_engine, get_session_factory  # noqa: E402
from backend.db.events import record_interaction  # noqa: E402
from backend.db.models import User  # noqa: E402
from ml.profile import (  # noqa: E402
    build_profile,
    cache_size,
    clear_cache,
    get_profile,
    invalidate_profile,
    refresh_profile,
)

CHECKS = 0
NOW = datetime.now(timezone.utc)


def check(condition: bool, message: str) -> None:
    global CHECKS
    CHECKS += 1
    if not condition:
        raise AssertionError(message)
    print(f"  [OK] {message}")


def seed(db, user_id: int, movie_id: int, action: str, **kwargs) -> None:
    """Ghi một tương tác mẫu vào CSDL tạm."""
    record_interaction(db, movie_id=movie_id, action=action, user_id=user_id, **kwargs)


def run() -> None:
    Base.metadata.create_all(bind=get_engine())
    session_factory = get_session_factory()

    print("\n=== 1. Người dùng mới (cold-start) ===")
    cold = build_profile(777, include_base_ratings=False)
    check(cold.has_profile is False, "Người dùng chưa có tương tác -> has_profile=False")
    check(cold.preference_vector is None, "Không có preference_vector")
    check(cold.interaction_count == 0 and cold.genre_affinities == [], "Các danh sách rỗng")
    check(cold.excluded_movie_ids == [], "Không loại trừ phim nào")

    print("\n=== 2. Ghi tương tác mẫu ===")
    db = session_factory()
    try:
        seed(db, 90001, 1, "like")  # Toy Story
        seed(db, 90001, 3114, "watch", watch_seconds=600)  # Toy Story 2
        seed(db, 90001, 2, "watch", watch_seconds=5)  # Jumanji: bấm nhầm
        seed(db, 90001, 260, "not_interested")  # Star Wars IV: phản hồi âm
        seed(db, 90001, 858, "watch", watch_seconds=600, occurred_at=NOW - timedelta(days=30))
        seed(db, 90001, 597, "dislike", occurred_at=NOW - timedelta(hours=200))  # quá hạn loại trừ
        db.commit()
    finally:
        db.close()

    profile = build_profile(90001, include_base_ratings=False, as_of=NOW)
    check(profile.interaction_count == 6, f"Đếm đủ 6 tương tác (có {profile.interaction_count})")
    check(profile.noise_count == 1, f"Đếm được 1 tương tác nhiễu (xem 5 giây)")
    check(profile.has_profile is True, "Có hồ sơ vì có tín hiệu dương")
    check(profile.preference_vector is not None, "Đã dựng preference_vector")
    check(
        abs(float(np.linalg.norm(profile.preference_vector)) - 1.0) < 1e-5,
        f"Vector đã chuẩn hoá L2 (norm={float(np.linalg.norm(profile.preference_vector)):.6f})",
    )

    print("\n=== 3. Lọc nhiễu và suy giảm thời gian ===")
    ids = {m["movie_id"] for m in profile.top_influential_movies}
    check(2 not in ids, "Phim xem 5 giây không lọt vào danh sách ảnh hưởng")
    weights = {m["movie_id"]: m["weight"] for m in profile.top_influential_movies}
    check(abs(weights[1] - 1.5) < 0.01, f"'like' hôm nay giữ trọng số 1.5 ({weights[1]:.3f})")
    check(
        abs(weights[858] - 0.5) < 0.05,
        f"Xem 30 ngày trước còn 1.0 x 0.5 = 0.5 ({weights[858]:.3f})",
    )
    check(weights[260] < 0, f"Phim 'không quan tâm' có trọng số âm ({weights[260]:.3f})")
    abs_weights = [abs(m["weight"]) for m in profile.top_influential_movies]
    check(abs_weights == sorted(abs_weights, reverse=True), "Danh sách xếp theo |trọng số| giảm dần")
    check(abs_weights[0] > abs_weights[-1], f"Mạnh nhất {abs_weights[0]:.3f} > yếu nhất {abs_weights[-1]:.3f}")
    check(
        {m["movie_id"] for m in profile.top_influential_movies[:3]} >= {1, 260},
        "Cả phim thích (1) và phim từ chối (260) đều nằm trong nhóm mạnh nhất",
    )
    directions = {m["direction"] for m in profile.top_influential_movies}
    check(directions == {"positive", "negative"}, f"Có đủ nhãn hướng: {sorted(directions)}")

    print("\n=== 4. Loại trừ theo hạn 168 giờ ===")
    check(260 in profile.excluded_movie_ids, "not_interested mới -> có trong tập loại trừ")
    check(597 not in profile.excluded_movie_ids, "dislike cách đây 200 giờ -> hết hạn, không loại trừ")

    print("\n=== 5. Thể loại ưa thích ===")
    genres = [g["genre"] for g in profile.genre_affinities]
    scores = [g["score"] for g in profile.genre_affinities]
    check(len(genres) > 0, f"Có {len(genres)} thể loại: {genres[:4]}")
    check(scores == sorted(scores, reverse=True), "Điểm thể loại xếp giảm dần")
    check("Animation" in genres or "Adventure" in genres, "Phim hoạt hình/phiêu lưu có mặt")
    check(all(isinstance(g["score"], float) for g in profile.genre_affinities), "Điểm thể loại là số thực")

    print("\n=== 6. Gộp điểm sao nền của người dùng có sẵn ===")
    base = build_profile(1, include_base_ratings=True)
    check(base.source_counts["base_ratings"] > 0, f"Đọc {base.source_counts['base_ratings']} điểm sao nền của user 1")
    check(base.has_profile is True, "Hồ sơ dựng được từ dữ liệu nền")
    check(base.preference_vector is not None, "Có vector từ dữ liệu nền")
    check(len(base.top_influential_movies) <= 10, "Giới hạn 10 phim ảnh hưởng (mặc định)")
    limited = build_profile(1, top_movies_limit=3)
    check(len(limited.top_influential_movies) == 3, f"top_movies_limit=3 -> {len(limited.top_influential_movies)} phim")

    print("\n=== 7. A5: cache và làm mới tức thời ===")
    clear_cache()
    refresh_profile(90001)
    check(cache_size() == 1, "Hồ sơ được giữ trong cache")
    cached = get_profile(90001)
    check(cached.interaction_count == 6, "Đọc lại từ cache trả đúng hồ sơ")

    db = session_factory()
    try:
        seed(db, 90001, 1196, "like")  # Star Wars V
        db.commit()
    finally:
        db.close()

    check(get_profile(90001).interaction_count == 6, "Cache vẫn là bản cũ trước khi làm mới")
    refresh_profile(90001)
    updated = get_profile(90001)
    check(updated.interaction_count == 7, "Sau refresh_profile -> thấy ngay tương tác mới")
    check(1196 in {m["movie_id"] for m in updated.top_influential_movies}, "Phim vừa thích vào danh sách ảnh hưởng")
    check(invalidate_profile(90001) is True, "invalidate_profile xoá được cache")
    check(cache_size() == 0, "Cache rỗng sau khi xoá")

    print("\n=== 8. Hồ sơ phiên khách (chưa đăng nhập) ===")
    db = session_factory()
    try:
        record_interaction(db, movie_id=1, action="like", session_key="guest-abc")
        record_interaction(db, movie_id=3114, action="watch", watch_seconds=300, session_key="guest-abc")
        db.commit()
    finally:
        db.close()
    guest = build_profile(session_key="guest-abc", include_base_ratings=False)
    check(guest.user_id is None, "Hồ sơ phiên không có user_id")
    check(guest.has_profile is True, "Khách có tương tác -> có hồ sơ")
    check(len(guest.top_influential_movies) == 2, "Gom đủ 2 tương tác theo session_key")

    print("\n=== 9. API: /api/profile ===")
    app = FastAPI()
    app.include_router(events_router)
    app.include_router(profile_router)
    client = TestClient(app)

    # Gắn JWT admin hợp lệ (lưu trong SQLite tạm) để gọi API theo luật auth mới:
    # admin được xem hồ sơ user khác, bật include_vector và refresh hộ.
    admin_session = session_factory()
    try:
        admin = User(username="a4_verify_admin", hashed_password=None, role="admin", is_active=True)
        admin_session.add(admin)
        admin_session.commit()
        admin_session.refresh(admin)
        admin_id = int(admin.user_id)
    finally:
        admin_session.close()
    admin_token = create_access_token(
        {"sub": str(admin_id), "user_id": admin_id, "username": "a4_verify_admin", "role": "admin"}
    )
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    res = client.get("/api/profile/888", headers=admin_headers)
    check(res.status_code == 200, f"GET /api/profile/888 (token admin) -> {res.status_code}")
    check(res.json()["has_profile"] is False, "Người dùng mới: has_profile=false")

    before = client.get("/api/profile/90001", headers=admin_headers).json()
    check(before["interaction_count"] == 7, f"Hồ sơ qua API có 7 tương tác (có {before['interaction_count']})")

    res = client.post(
        "/api/feedback",
        json={"movie_id": 2, "action": "dislike", "user_id": 90001},
        headers=admin_headers,
    )
    check(res.status_code == 201, f"POST /api/feedback (token admin, user_id=90001) -> {res.status_code}")
    after = client.get("/api/profile/90001", headers=admin_headers).json()
    check(after["interaction_count"] == 8, "API thấy ngay tương tác mới (A5, không cần refresh tay)")
    check(2 in after["excluded_movie_ids"], "Phim vừa dislike nằm trong excluded_movie_ids")
    check(
        after["genre_affinities"] != before["genre_affinities"],
        "Điểm thể loại đổi ngay sau tương tác",
    )

    detail = client.get("/api/profile/90001", params={"include_vector": True}, headers=admin_headers).json()
    check(len(detail["preference_vector"]) == detail["preference_vector_size"], "include_vector trả đúng số chiều")
    check(abs(detail["preference_vector_norm"] - 1.0) < 1e-5, "Vector trả về đã chuẩn hoá L2")

    forced = client.post("/api/profile/90001/refresh", headers=admin_headers).json()
    check(forced["user_id"] == 90001, "POST /api/profile/{user_id}/refresh chạy được")

    guest_api = client.get("/api/profile/session/guest-abc").json()
    check(guest_api["has_profile"] is True, "GET /api/profile/session/{key} trả hồ sơ khách")

    print(f"\nKẾT QUẢ: {CHECKS} phép kiểm tra đều đạt.")


if __name__ == "__main__":
    try:
        run()
    except AssertionError as exc:
        print(f"\nTHẤT BẠI: {exc}")
        raise SystemExit(1)
