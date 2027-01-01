"""
Kiểm thử nhanh trang Thống kê tổng quan `/admin/stats` (Task A8 - Trụ cột 3).

Cách chạy từ thư mục gốc dự án:
    .venv/Scripts/python.exe -m backend.db.verify_stats

Script dùng CSDL SQLite tạm (không ghi vào PostgreSQL thật) và không sửa
`models/tfidf.pkl` hay `ml/data/`.

Các nhóm kiểm tra:
1. Khởi động tự tạo admin (mật khẩu băm) khi CSDL tạm còn trống.
2. Chưa đăng nhập -> chuyển hướng về `/admin/login`.
3. Đã đăng nhập, bảng rỗng -> 200, hiện "Chưa có dữ liệu tương tác".
4. Có dữ liệu mẫu -> 200, hiện đúng KPI, Top phim, phân bố hành vi/tín hiệu,
   Top thể loại (đã dịch sang tiếng Việt).
5. `models/tfidf.pkl` và `ml/data/` không đổi.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_TMP_DIR = Path(tempfile.mkdtemp(prefix="cinematch_stats_"))
_DATA_DIR = _ROOT / "ml" / "data"
_REAL_TFIDF = _ROOT / "models" / "tfidf.pkl"

# CSDL SQLite tạm
os.environ["DATABASE_URL"] = f"sqlite:///{(_TMP_DIR / 'verify_stats.db').as_posix()}"
os.environ["AUTO_SEED_MOVIES"] = "0"  # các bước dưới kiểm tra trường hợp kho trống

ADMIN_USER = "admin_verify_stats"
ADMIN_PASS = "mat_khau_verify_stats"
ADMIN_SECRET = "secret_verify_stats_0123456789"
os.environ["ADMIN_USERNAME"] = ADMIN_USER
os.environ["ADMIN_PASSWORD"] = ADMIN_PASS
os.environ["ADMIN_SECRET_KEY"] = ADMIN_SECRET


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _data_snapshot() -> dict[str, tuple[int, int]]:
    if not _DATA_DIR.exists():
        return {}
    return {
        str(p.relative_to(_DATA_DIR)): (p.stat().st_size, p.stat().st_mtime_ns)
        for p in sorted(_DATA_DIR.rglob("*"))
        if p.is_file()
    }


_TFIDF_HASH_BEFORE = _sha256(_REAL_TFIDF)
_DATA_BEFORE = _data_snapshot()

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import inspect, select  # noqa: E402

from backend.db.database import get_engine, get_session_factory  # noqa: E402
from backend.db.models import Impression, Interaction, Movie, User, utc_now  # noqa: E402
from backend.main import app  # noqa: E402

CHECKS = 0
PASSED = 0


def check(condition: bool, message: str) -> None:
    global CHECKS, PASSED
    CHECKS += 1
    if not condition:
        raise AssertionError(message)
    PASSED += 1
    print(f"  [OK] {message}")


def _cleanup() -> None:
    try:
        get_engine().dispose()
    except Exception:
        pass
    shutil.rmtree(_TMP_DIR, ignore_errors=True)


def _seed_sample() -> None:
    now = utc_now()
    session = get_session_factory()()
    try:
        session.add_all(
            [
                Movie(movie_id=1001, title="Phim Hành Động Mẫu", genres="Action|Comedy",
                      genres_all="Action|Comedy|Family", adult=False, tmdb_matched=True,
                      created_at=now, updated_at=now),
                Movie(movie_id=1002, title="Phim Hài Mẫu", genres="Comedy",
                      genres_all=None, adult=False, tmdb_matched=False,
                      created_at=now, updated_at=now),
                Movie(movie_id=1003, title="Phim Kinh Dị Mẫu", genres="Horror",
                      genres_all="Horror", adult=False, tmdb_matched=True,
                      created_at=now, updated_at=now),
            ]
        )
        session.add(User(username="stats_user", email="s@example.com", role="user",
                         is_active=True, created_at=now, updated_at=now))
        session.flush()

        imp = Impression(surface="home", context={}, items=[], item_count=0, created_at=now)
        session.add(imp)
        session.flush()

        common = dict(impression_id=imp.id, context={}, occurred_at=now, created_at=now)
        session.add_all(
            [
                Interaction(movie_id=1001, action="watch", result="engaged",
                            signal_type="strong", signal_weight=1.0, rating=4.5, **common),
                Interaction(movie_id=1001, action="complete", result="completed",
                            signal_type="strong", signal_weight=1.2, rating=3.0, **common),
                Interaction(movie_id=1001, action="like", result="engaged",
                            signal_type="strong", signal_weight=1.5, **common),
                Interaction(movie_id=1002, action="watch_short", result="ignored_short_watch",
                            signal_type="noise", signal_weight=0.0, watch_seconds=4.0, **common),
                Interaction(movie_id=1003, action="dislike", result="rejected",
                            signal_type="negative", signal_weight=-2.0,
                            exclude_from_recommendation=True, **common),
            ]
        )
        session.commit()
    finally:
        session.close()


def run() -> None:
    with TestClient(app) as client:
        tables = set(inspect(get_engine()).get_table_names())
        check(
            {"movies", "users", "impressions", "interactions"}.issubset(tables),
            "CSDL SQLite tạm có đủ 4 bảng cần thiết",
        )

        print("\n=== 1. Khởi động tự tạo admin trong CSDL ===")
        db_admin = get_session_factory()()
        try:
            admins = db_admin.scalars(
                select(User).where(User.role == "admin", User.is_active.is_(True))
            ).all()
            check(
                len(admins) == 1 and admins[0].username == ADMIN_USER,
                "CSDL trống -> tự tạo đúng 1 quản trị viên",
            )
            check(
                bool(admins[0].hashed_password) and admins[0].hashed_password.startswith("$2"),
                "Mật khẩu admin mới lưu dạng băm bcrypt",
            )
        finally:
            db_admin.close()

        print("\n=== 2. Chưa đăng nhập -> chuyển về trang đăng nhập ===")
        r = client.get("/admin/stats", follow_redirects=False)
        check(r.status_code in (302, 303, 307), f"Chưa đăng nhập -> {r.status_code} chuyển hướng")
        check("/admin/login" in r.headers.get("location", ""), "Chuyển hướng về /admin/login")

        print("\n=== 3. Đăng nhập, bảng rỗng -> 200, thông báo lịch sự ===")
        r = client.post("/admin/login", data={"username": ADMIN_USER, "password": ADMIN_PASS},
                        follow_redirects=False)
        check(r.status_code in (302, 303), f"Đăng nhập đúng -> {r.status_code}")
        r = client.get("/admin/stats")
        check(r.status_code == 200, f"GET /admin/stats (rỗng) -> {r.status_code}")
        html = r.text
        check("Thống kê tổng quan" in html, "Tiêu đề trang Thống kê hiển thị")
        check("Chưa có dữ liệu tương tác" in html, "Bảng rỗng hiện 'Chưa có dữ liệu tương tác'")
        check("Chưa có dữ liệu phim trong kho" in html, "Chưa có phim -> hiện thông báo thể loại")
        check("Tổng số phim trong kho" in html and "Phiên bản mô hình" in html,
              "Có đủ thẻ KPI")
        check('href="/admin/stats"' in html or "admin/stats" in html, "Menu có liên kết tới /admin/stats")

        print("\n=== 4. Có dữ liệu mẫu -> KPI, Top phim, hành vi, thể loại ===")
        _seed_sample()
        r = client.get("/admin/stats")
        check(r.status_code == 200, f"GET /admin/stats (có dữ liệu) -> {r.status_code}")
        html = r.text
        check("Chưa có dữ liệu tương tác" not in html, "Không còn thông báo rỗng")
        check("Phim Hành Động Mẫu" in html, "Top phim hiện tên phim mẫu")
        check("Phim Hài Mẫu" in html and "Phim Kinh Dị Mẫu" in html, "Top phim có đủ 3 phim mẫu")
        check("Xem ngắn (&lt;10 giây)" in html or "Xem ngắn (<10 giây)" in html,
              "Phân bố hành vi có nhãn 'Xem ngắn (<10 giây)'")
        check("Nhiễu (xem ngắn &lt; 10 giây)" in html or "Nhiễu (xem ngắn < 10 giây)" in html,
              "Phân bố tín hiệu có nhãn nhiễu (watch_short)")
        check("Tín hiệu âm" in html, "Phân bố tín hiệu có nhãn tín hiệu âm")
        check("Hài" in html and "Hành động" in html and "Kinh dị" in html,
              "Top thể loại đã dịch sang tiếng Việt")
        check("3.75" in html, "Điểm đánh giá TB của phim 1001 = 3.75")
        check("20.0%" in html, "Tỷ lệ % hiển thị đúng (1/5 tương tác = 20.0%)")

    print("\n=== 5. File thật không đổi ===")
    check(_sha256(_REAL_TFIDF) == _TFIDF_HASH_BEFORE, "models/tfidf.pkl không đổi")
    check(_data_snapshot() == _DATA_BEFORE, "Các file trong ml/data/ không đổi")

    print(f"\nKẾT QUẢ: {PASSED}/{CHECKS} phép kiểm tra đạt.")


if __name__ == "__main__":
    try:
        run()
    finally:
        _cleanup()
