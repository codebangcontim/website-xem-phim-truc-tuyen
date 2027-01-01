"""
Script kiểm chứng Task A8: khu quản trị SQLAdmin CRUD phim & người dùng,
đồng bộ chỉ mục TF-IDF tức thời.

Cách chạy từ thư mục gốc dự án:
    python -m backend.db.verify_a8

Script dùng:
- một CSDL SQLite tạm (không ghi vào PostgreSQL thật trong `.env`);
- một bản sao tạm của `models/tfidf.pkl` (không sửa file thật).

Các nhóm kiểm tra:
1. Khởi động tự tạo admin (mật khẩu băm) khi CSDL tạm còn trống; chưa đăng nhập
   -> chuyển về `/admin/login`.
2. Sai mật khẩu bị từ chối, đúng mật khẩu đăng nhập được.
3. Tạo phim qua form `/admin/movie/create` -> lưu DB và hook cập nhật TF-IDF.
4. `similar(1, k=10)` có chứa phim vừa tạo.
5. Sửa phim qua form `/admin/movie/edit/{pk}` -> chỉ mục TF-IDF cập nhật theo.
6. Xoá phim qua `DELETE /admin/movie/delete?pks=...` -> mất khỏi DB và chỉ mục.
7. Tạo/xem người dùng -> không lộ `hashed_password` ở danh sách, chi tiết, form.
   Luật admin cuối cùng: chặn xoá, hạ vai trò, khoá; có admin thứ hai thì cho phép.
8. `models/tfidf.pkl` thật và các file trong `ml/data/` không đổi.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
from pathlib import Path

# ---------------------------------------------------------------------------
# Chuẩn bị môi trường tạm TRƯỚC khi import tầng CSDL / app
# ---------------------------------------------------------------------------
_ROOT = Path(__file__).resolve().parents[2]
_TMP_DIR = Path(tempfile.mkdtemp(prefix="cinematch_a8_"))
_REAL_TFIDF = _ROOT / "models" / "tfidf.pkl"
_TMP_TFIDF = _TMP_DIR / "tfidf.pkl"
_DATA_DIR = _ROOT / "ml" / "data"

# 1. CSDL SQLite tạm (không đụng PostgreSQL thật)
os.environ["DATABASE_URL"] = f"sqlite:///{(_TMP_DIR / 'verify_a8.db').as_posix()}"

# 2. Bản sao tạm của tfidf.pkl (mtime mới để load_index không tự dựng lại)
shutil.copyfile(_REAL_TFIDF, _TMP_TFIDF)
os.utime(_TMP_TFIDF, None)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _data_snapshot() -> dict[str, tuple[int, int]]:
    """(kích thước, mtime_ns) của từng file trong ml/data/ để kiểm tra không đổi."""
    if not _DATA_DIR.exists():
        return {}
    return {
        str(p.relative_to(_DATA_DIR)): (p.stat().st_size, p.stat().st_mtime_ns)
        for p in sorted(_DATA_DIR.rglob("*"))
        if p.is_file()
    }


_TFIDF_HASH_BEFORE = _sha256(_REAL_TFIDF)
_DATA_BEFORE = _data_snapshot()

# Nạp .env một lần, sau đó bỏ ADMIN_* để kiểm tra trường hợp thiếu cấu hình.
# (DATABASE_URL đã đặt ở trên nên load_dotenv không ghi đè.)
from backend.db import database  # noqa: E402

database._load_dotenv_once()
# Tài khoản admin đầu tiên được tự tạo lúc khởi động từ hai biến này (chỉ dùng một lần).
os.environ["ADMIN_USERNAME"] = "admin_verify_a8"
os.environ["ADMIN_PASSWORD"] = "mat_khau_verify_a8"
# Khoá ký cookie phiên tạm cho test.
os.environ["ADMIN_SECRET_KEY"] = "verify_a8_secret_key_tam_khong_dung_that"

# Chỉ mục TF-IDF dùng bản sao tạm, không bao giờ ghi ra models/tfidf.pkl thật.
import ml.content as content  # noqa: E402

content.DEFAULT_ARTIFACT_PATH = _TMP_TFIDF
content._INDEX = None

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import inspect, select  # noqa: E402

from backend.auth.security import hash_password  # noqa: E402
from backend.db.database import Base, get_engine, get_session_factory  # noqa: E402
from backend.db.models import Movie, User  # noqa: E402
from backend.main import app  # noqa: E402

CHECKS = 0
PASSED = 0


def check(condition: bool, message: str) -> None:
    """Đếm và báo kết quả từng phép kiểm tra; dừng ngay khi có lỗi."""
    global CHECKS, PASSED
    CHECKS += 1
    if not condition:
        raise AssertionError(message)
    PASSED += 1
    print(f"  [OK] {message}")


def _text(value: object) -> str:
    """Đổi giá trị (kể cả NaN) về chuỗi an toàn."""
    if value is None:
        return ""
    if isinstance(value, float) and value != value:
        return ""
    return str(value).strip()


def _cleanup() -> None:
    """Dọn thư mục tạm, khôi phục con trỏ file thật."""
    try:
        get_engine().dispose()
    except Exception:
        pass
    content._INDEX = None
    content.DEFAULT_ARTIFACT_PATH = _REAL_TFIDF
    shutil.rmtree(_TMP_DIR, ignore_errors=True)


def run() -> None:
    admin_user = "admin_verify_a8"
    admin_pass = "mat_khau_verify_a8"

    print("\n=== 1. Khởi động tự tạo admin & bảo vệ truy cập ===")
    with TestClient(app) as client:
        db = get_session_factory()()
        try:
            admins = db.scalars(
                select(User).where(User.role == "admin", User.is_active.is_(True))
            ).all()
            check(
                len(admins) == 1 and admins[0].username == admin_user,
                "CSDL trống -> khởi động tự tạo đúng 1 quản trị viên",
            )
            check(
                bool(admins[0].hashed_password)
                and admins[0].hashed_password.startswith("$2")
                and admins[0].hashed_password != admin_pass,
                "Mật khẩu admin lưu dạng băm bcrypt, không lưu chữ thường",
            )
            admin_id = int(admins[0].user_id)
        finally:
            db.close()

        r = client.get("/admin/movie/list", follow_redirects=False)
        check(r.status_code in (302, 303, 307) and "/admin/login" in r.headers.get("location", ""),
              f"Chưa đăng nhập: GET /admin/movie/list -> chuyển về /admin/login ({r.status_code})")
        r = client.get("/admin/user/list", follow_redirects=False)
        check(r.status_code in (302, 303, 307) and "/admin/login" in r.headers.get("location", ""),
              f"Chưa đăng nhập: GET /admin/user/list -> chuyển về /admin/login ({r.status_code})")

        tables = set(inspect(get_engine()).get_table_names())
        check(
            {"impressions", "interactions", "movies", "users"} <= tables,
            "CSDL SQLite tạm có đủ 4 bảng (impressions, interactions, movies, users)",
        )

        print("\n=== 2. Đăng nhập quản trị ===")
        r = client.post(
            "/admin/login",
            data={"username": admin_user, "password": "sai_mat_khau"},
            follow_redirects=False,
        )
        check(r.status_code == 400, f"Sai mật khẩu bị từ chối -> {r.status_code} (kỳ vọng 400)")

        r = client.post(
            "/admin/login",
            data={"username": admin_user, "password": admin_pass},
            follow_redirects=False,
        )
        check(r.status_code in (302, 303), f"Đúng mật khẩu đăng nhập thành công -> {r.status_code}")

        r = client.get("/admin/movie/list")
        check(r.status_code == 200, f"Đã đăng nhập: GET /admin/movie/list -> {r.status_code}")

        print("\n=== 3. Thêm phim mới qua form SQLAdmin ===")
        # Lấy nội dung phim 1 (Toy Story) để phim mới gần giống nhất, dễ kiểm tra "Phim tương tự"
        movies = content.load_movies()
        toy_row = movies.loc[movies["movie_id"] == 1].iloc[0].to_dict()
        toy_title = _text(toy_row.get("title"))
        toy_genres = _text(toy_row.get("genres"))
        toy_genres_all = _text(toy_row.get("genres_all")) or toy_genres
        toy_keywords = _text(toy_row.get("keywords"))
        toy_overview = _text(toy_row.get("overview"))
        toy_director = _text(toy_row.get("director"))
        toy_cast = _text(toy_row.get("cast"))

        movie_id = 999999
        index_before = content.get_index()
        check(not index_before.has_movie(movie_id), f"Phim test movie_id={movie_id} chưa có trong chỉ mục thật")
        check(index_before.has_movie(1), "Phim movie_id=1 (Toy Story) có trong chỉ mục")

        create_data = {
            "movie_id": str(movie_id),
            "title": toy_title,
            "genres": toy_genres,
            "genres_all": toy_genres_all,
            "keywords": toy_keywords,
            "overview": toy_overview,
            "director": toy_director,
            "cast": toy_cast,
            "year": "1995",
            "runtime": "81",
            "vote_average": "7.9",
            "popularity": "26.9",
        }
        r = client.post("/admin/movie/create", data=create_data, follow_redirects=False)
        check(r.status_code in (200, 302, 303), f"POST /admin/movie/create -> {r.status_code}")

        db = get_session_factory()()
        try:
            saved = db.get(Movie, movie_id)
            check(saved is not None, "Phim mới đã lưu vào bảng movies")
            assert saved is not None
            check(saved.title == toy_title, "Cột title lưu đúng")
            check(saved.genres == toy_genres, "Cột genres lưu đúng")
            check(saved.keywords == toy_keywords, "Cột keywords lưu đúng")
            check(saved.overview == toy_overview, "Cột overview lưu đúng")
            check(saved.director == toy_director, "Cột director lưu đúng")
            check(saved.cast == toy_cast, "Cột cast lưu đúng")
            check(saved.year == 1995, "Cột year lưu đúng")
        finally:
            db.close()

        index_after_create = content.get_index()
        check(index_after_create.has_movie(movie_id), "Hook after_model_change thêm phim mới vào chỉ mục TF-IDF")
        persisted = content.ContentIndex.load(_TMP_TFIDF)
        check(persisted.has_movie(movie_id), "Chỉ mục TF-IDF trên đĩa (bản sao tạm) đã lưu phim mới")

        print("\n=== 4. Phim mới xuất hiện trong 'Phim tương tự' ===")
        similar_items = content.similar(1, 10)
        similar_ids = [item["movie_id"] for item in similar_items]
        check(movie_id in similar_ids, f"similar(1, k=10) chứa phim mới {movie_id} (top: {similar_ids[:5]})")
        check(1 not in similar_ids, "Danh sách tương tự không gồm chính phim gốc")

        print("\n=== 5. Cập nhật phim qua giao diện sửa ===")
        new_title = "Phim Cập Nhật A8 (2026)"
        update_data = {
            "movie_id": str(movie_id),
            "title": new_title,
            "genres": "Horror|Thriller",
            "genres_all": "Horror|Thriller",
            "keywords": "haunted house ghost story",
            "overview": "a test movie updated through the admin panel",
            "director": "Test Director A8",
            "cast": "Test Actor A8",
            "year": "2026",
            "runtime": "95",
            "vote_average": "6.5",
            "popularity": "5.5",
        }
        r = client.post(f"/admin/movie/edit/{movie_id}", data=update_data, follow_redirects=False)
        check(r.status_code in (200, 302, 303), f"POST /admin/movie/edit/{movie_id} -> {r.status_code}")

        db = get_session_factory()()
        try:
            updated = db.get(Movie, movie_id)
            check(updated is not None and updated.title == new_title, "Tiêu đề mới đã lưu vào CSDL")
            assert updated is not None
            check(updated.genres == "Horror|Thriller", "Thể loại mới đã lưu vào CSDL")
            check(updated.year == 2026, "Năm mới đã lưu vào CSDL")
        finally:
            db.close()

        index_after_update = content.get_index()
        check(
            index_after_update.meta_.get(movie_id, {}).get("title") == new_title,
            "Chỉ mục TF-IDF (bộ nhớ) cập nhật tiêu đề mới",
        )
        check(
            "horror" in index_after_update.text_by_movie_.get(movie_id, "").lower(),
            "Văn bản TF-IDF của phim chứa thể loại mới 'horror'",
        )
        persisted_after_update = content.ContentIndex.load(_TMP_TFIDF)
        check(
            persisted_after_update.meta_.get(movie_id, {}).get("title") == new_title,
            "Chỉ mục TF-IDF trên đĩa (bản sao tạm) đã được cập nhật sau khi sửa",
        )
        check(
            "haunted house ghost story" in persisted_after_update.text_by_movie_.get(movie_id, ""),
            "Văn bản TF-IDF trên đĩa đã có từ khoá mới",
        )

        print("\n=== 6. Xóa phim qua SQLAdmin ===")
        r = client.request("DELETE", f"/admin/movie/delete?pks={movie_id}", follow_redirects=False)
        check(r.status_code in (200, 302, 303), f"DELETE /admin/movie/delete?pks={movie_id} -> {r.status_code}")

        db = get_session_factory()()
        try:
            check(db.get(Movie, movie_id) is None, "Phim đã bị xoá khỏi CSDL")
        finally:
            db.close()

        index_after_delete = content.get_index()
        check(not index_after_delete.has_movie(movie_id), "Hook after_model_delete xoá phim khỏi chỉ mục TF-IDF")
        persisted_after_delete = content.ContentIndex.load(_TMP_TFIDF)
        check(not persisted_after_delete.has_movie(movie_id), "Phim không còn trong tfidf.pkl tạm trên đĩa")
        similar_after_delete = [item["movie_id"] for item in content.similar(1, 10)]
        check(movie_id not in similar_after_delete, f"Phim đã xoá không còn trong similar(1, k=10)")

        print("\n=== 7. Người dùng: không lộ hashed_password ===")
        r = client.get("/admin/user/create")
        check(r.status_code == 200, f"GET /admin/user/create -> {r.status_code}")
        check("hashed_password" not in r.text, "Form tạo người dùng không có trường hashed_password")

        r = client.post(
            "/admin/user/create",
            data={
                "username": "user_verify_a8",
                "email": "user_verify_a8@example.com",
                "full_name": "User Verify A8",
                "role": "user",
                "is_active": "y",
                "password": "mat_khau_user_a8",
                "password_confirm": "mat_khau_user_a8",
            },
            follow_redirects=False,
        )
        check(r.status_code in (200, 302, 303), f"Tạo người dùng qua SQLAdmin -> {r.status_code}")

        secret_hash = "pbkdf2_sha256$verify_a8$hash_bi_mat_khong_duoc_lo"
        db = get_session_factory()()
        try:
            user = db.query(User).filter_by(username="user_verify_a8").first()
            check(user is not None, "Người dùng mới đã lưu vào bảng users")
            assert user is not None
            user_id = user.user_id
            user.hashed_password = secret_hash
            db.commit()
        finally:
            db.close()

        r = client.get("/admin/user/list")
        check(r.status_code == 200, f"GET /admin/user/list -> {r.status_code}")
        check("user_verify_a8" in r.text, "Danh sách người dùng hiện user vừa tạo")
        check("hashed_password" not in r.text, "Trang danh sách người dùng không có hashed_password")
        check(secret_hash not in r.text, "Trang danh sách người dùng không lộ giá trị hash mật khẩu")

        r = client.get(f"/admin/user/details/{user_id}")
        check(r.status_code == 200, f"GET /admin/user/details/{user_id} -> {r.status_code}")
        check("hashed_password" not in r.text, "Trang chi tiết người dùng không có hashed_password")
        check(secret_hash not in r.text, "Trang chi tiết người dùng không lộ giá trị hash mật khẩu")

        r = client.get(f"/admin/user/edit/{user_id}")
        check(r.status_code == 200, f"GET /admin/user/edit/{user_id} -> {r.status_code}")
        check("hashed_password" not in r.text, "Form sửa người dùng không có hashed_password")
        check(secret_hash not in r.text, "Form sửa người dùng không lộ giá trị hash mật khẩu")

        db = get_session_factory()()
        try:
            kept = db.get(User, user_id)
            check(kept is not None and kept.hashed_password == secret_hash, "Hash mật khẩu trong CSDL giữ nguyên")
        finally:
            db.close()

        print("\n=== 7b. Luật: luôn còn ít nhất 1 quản trị viên hoạt động ===")
        r = client.post(
            f"/admin/user/edit/{admin_id}",
            data={"username": admin_user, "email": "", "full_name": "", "role": "user",
                  "is_active": "y", "password": ""},
            follow_redirects=False,
        )
        db = get_session_factory()()
        try:
            current = db.get(User, admin_id)
            check(current is not None and current.role == "admin", "Chặn hạ vai trò admin cuối cùng")
        finally:
            db.close()
        check("quản trị viên cuối cùng" in r.text, "Hạ vai trò admin cuối cùng -> báo lỗi tiếng Việt trên form")

        r = client.post(
            f"/admin/user/edit/{admin_id}",
            data={"username": admin_user, "email": "", "full_name": "", "role": "admin",
                  "password": ""},
            follow_redirects=False,
        )
        db = get_session_factory()()
        try:
            current = db.get(User, admin_id)
            check(current is not None and bool(current.is_active), "Chặn khoá admin cuối cùng")
        finally:
            db.close()
        check("quản trị viên cuối cùng" in r.text, "Khoá admin cuối cùng -> báo lỗi tiếng Việt trên form")

        r = client.request("DELETE", f"/admin/user/delete?pks={admin_id}", follow_redirects=False)
        db = get_session_factory()()
        try:
            current = db.get(User, admin_id)
            check(current is not None, "Chặn xoá admin cuối cùng")
            second = User(
                username="admin_verify_a8_2",
                hashed_password=hash_password("mat_khau_admin_2"),
                role="admin",
                is_active=True,
            )
            db.add(second)
            db.commit()
        finally:
            db.close()

        r = client.post(
            f"/admin/user/edit/{admin_id}",
            data={"username": admin_user, "email": "", "full_name": "", "role": "user",
                  "is_active": "y", "password": ""},
            follow_redirects=False,
        )
        db = get_session_factory()()
        try:
            demoted = db.get(User, admin_id)
            remaining = db.scalars(
                select(User).where(User.role == "admin", User.is_active.is_(True))
            ).all()
            check(
                demoted is not None and demoted.role == "user" and len(remaining) == 1,
                "Có admin thứ hai -> được phép hạ vai trò, vẫn còn 1 admin hoạt động",
            )
        finally:
            db.close()

    print("\n=== 8. File thật không bị thay đổi ===")
    check(_sha256(_REAL_TFIDF) == _TFIDF_HASH_BEFORE, "models/tfidf.pkl thật giữ nguyên (sha256 không đổi)")
    check(_data_snapshot() == _DATA_BEFORE, "Các file trong ml/data/ giữ nguyên (kích thước, mtime không đổi)")

    print(f"\nKẾT QUẢ: {PASSED}/{CHECKS} phép kiểm tra đạt.")


if __name__ == "__main__":
    try:
        run()
    except AssertionError as exc:
        print(f"\nTHẤT BẠI: {exc}")
        print(f"KẾT QUẢ: {PASSED}/{CHECKS} phép kiểm tra đạt.")
        raise SystemExit(1)
    except Exception as exc:  # pragma: no cover - lỗi ngoài dự kiến
        print(f"\nLỖI KHÔNG MONG ĐỢI: {type(exc).__name__}: {exc}")
        print(f"KẾT QUẢ: {PASSED}/{CHECKS} phép kiểm tra đạt.")
        raise SystemExit(1)
    finally:
        _cleanup()
