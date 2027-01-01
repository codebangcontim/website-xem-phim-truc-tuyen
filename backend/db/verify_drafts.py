"""
Kiểm thử chức năng Lưu nháp phim trong khu quản trị (/admin).

Cách chạy từ thư mục gốc dự án:
    .venv/Scripts/python.exe -m backend.db.verify_drafts

Dùng CSDL SQLite tạm và bản sao tạm của `models/tfidf.pkl`; không sửa dữ liệu thật.

Các nhóm kiểm tra:
1. Khởi động tự tạo admin (mật khẩu băm) khi CSDL chưa có; chưa đăng nhập -> chuyển
   về /admin/login; tài khoản thường/không hoạt động không đăng nhập được /admin.
2. Lưu nháp phim mới -> tạo dòng trong `movie_drafts`, không ghi vào `movies`,
   không đổi `tfidf.pkl`.
3. Mở lại trang tạo phim kèm `?draft_id=...` -> điền sẵn dữ liệu, hiện bảng nháp.
4. Lưu lại cùng mã phim -> cập nhật bản nháp cũ, không tạo trùng.
5. Trang `/admin/drafts` liệt kê bản nháp; xoá nháp hoạt động.
6. Lưu nháp khi sửa phim -> tạo nháp loại edit; Lưu thật -> nháp tự xoá;
   `tfidf.pkl` thật và `ml/data/` không đổi.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_TMP_DIR = Path(tempfile.mkdtemp(prefix="cinematch_drafts_"))
_DATA_DIR = _ROOT / "ml" / "data"
_REAL_TFIDF = _ROOT / "models" / "tfidf.pkl"
_TMP_TFIDF = _TMP_DIR / "tfidf.pkl"

os.environ["DATABASE_URL"] = f"sqlite:///{(_TMP_DIR / 'verify_drafts.db').as_posix()}"
os.environ["AUTO_SEED_MOVIES"] = "0"  # các bước dưới kiểm tra trường hợp kho trống
shutil.copyfile(_REAL_TFIDF, _TMP_TFIDF)
os.utime(_TMP_TFIDF, None)

ADMIN_USER = "admin_verify_drafts"
ADMIN_PASS = "mat_khau_verify_drafts"
ADMIN_SECRET = "secret_verify_drafts_0123456789"
# Chỉ dùng để tự tạo admin lần đầu khi CSDL tạm còn trống (không cần sửa .env)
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

from backend.db import database  # noqa: E402

database._load_dotenv_once()
os.environ["ADMIN_USERNAME"] = ADMIN_USER
os.environ["ADMIN_PASSWORD"] = ADMIN_PASS
os.environ["ADMIN_SECRET_KEY"] = ADMIN_SECRET

import ml.content as content  # noqa: E402

content.DEFAULT_ARTIFACT_PATH = _TMP_TFIDF
content._INDEX = None

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import inspect, select  # noqa: E402

from backend.db.database import get_engine, get_session_factory  # noqa: E402
from backend.auth.security import hash_password  # noqa: E402
from backend.db.models import Movie, MovieDraft, User  # noqa: E402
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
    content._INDEX = None
    content.DEFAULT_ARTIFACT_PATH = _REAL_TFIDF
    shutil.rmtree(_TMP_DIR, ignore_errors=True)


def _latest_other_draft_id(keep_id: int) -> int:
    session = get_session_factory()()
    try:
        rows = session.scalars(select(MovieDraft)).all()
        for row in rows:
            if int(row.draft_id) != keep_id:
                return int(row.draft_id)
        raise AssertionError("Không tìm thấy bản nháp thứ 2")
    finally:
        session.close()


def _count(model) -> int:
    session = get_session_factory()()
    try:
        return len(session.scalars(select(model)).all())
    finally:
        session.close()


def run() -> None:
    with TestClient(app) as client:
        check("movie_drafts" in inspect(get_engine()).get_table_names(), "Có bảng movie_drafts")

        print("\n=== 1. Tự tạo admin & bảo vệ xác thực ===")
        db_admin = get_session_factory()()
        try:
            created_admins = db_admin.scalars(
                select(User).where(User.role == "admin", User.is_active.is_(True))
            ).all()
            check(
                len(created_admins) == 1 and created_admins[0].username == ADMIN_USER,
                "CSDL trống -> khởi động tự tạo đúng 1 quản trị viên từ ADMIN_USERNAME",
            )
            check(
                bool(created_admins[0].hashed_password)
                and created_admins[0].hashed_password.startswith("$2")
                and created_admins[0].hashed_password != ADMIN_PASS,
                "Mật khẩu admin lưu dạng băm bcrypt, không lưu chữ thường",
            )
            db_admin.add(
                User(
                    username="user_verify_drafts",
                    hashed_password=hash_password("mat_khau_user_drafts"),
                    role="user",
                    is_active=True,
                )
            )
            db_admin.add(
                User(
                    username="admin_locked_drafts",
                    hashed_password=hash_password(ADMIN_PASS),
                    role="admin",
                    is_active=False,
                )
            )
            db_admin.commit()
        finally:
            db_admin.close()

        r = client.post("/admin/login", data={"username": ADMIN_USER, "password": "sai_mat_khau"},
                        follow_redirects=False)
        check(r.status_code == 400, f"Sai mật khẩu admin bị từ chối -> 400 (nhận {r.status_code})")
        r = client.post("/admin/login", data={"username": "user_verify_drafts", "password": "mat_khau_user_drafts"},
                        follow_redirects=False)
        check(r.status_code == 400, f"Tài khoản role=user không đăng nhập được /admin (nhận {r.status_code})")
        r = client.post("/admin/login", data={"username": "admin_locked_drafts", "password": ADMIN_PASS},
                        follow_redirects=False)
        check(r.status_code == 400, f"Tài khoản admin bị khoá không đăng nhập được (nhận {r.status_code})")

        r = client.post("/admin/movie/draft/save", data={"title": "x"}, follow_redirects=False)
        check(r.status_code in (302, 303, 307) and "/admin/login" in r.headers.get("location", ""),
              "Chưa đăng nhập -> chuyển về /admin/login")

        r = client.get("/", follow_redirects=False)
        check(r.status_code == 404, "Đường dẫn gốc / giữ như ban đầu (không còn chuyển hướng)")

        r = client.post("/admin/login", data={"username": ADMIN_USER, "password": ADMIN_PASS},
                        follow_redirects=False)
        check(r.status_code in (302, 303), "Đăng nhập quản trị thành công")

        r = client.get("/admin/")
        check(r.status_code == 200 and "/admin/stats" in r.text,
              "Trang /admin/ tự chuyển tới trang Thống kê /admin/stats")

        print("\n=== 2. Lưu nháp phim mới ===")
        draft_form = {
            "draft_source": "create",
            "draft_next": "/admin/movie/create?genres_all_op=contains&genres_all=Horror",
            "draft_id": "",
            "movie_id": "888777",
            "title": "Phim Nháp Thử Nghiệm",
            "genres": "Horror|Comedy",
            "genres_all": "Horror|Comedy",
            "keywords": "test draft",
            "overview": "Tóm tắt nháp",
            "director": "Đạo diễn nháp",
            "year": "2026",
            "runtime": "95",
            "adult": "y",
        }
        r = client.post("/admin/movie/draft/save", data=draft_form, follow_redirects=False)
        check(r.status_code == 303, f"POST lưu nháp -> 303 (nhận {r.status_code})")
        loc = r.headers.get("location", "")
        check("draft_id=" in loc and "genres_all=Horror" in loc and "draft_source" not in loc,
              "Chuyển hướng về form, giữ bộ lọc và thêm draft_id")
        check(_count(MovieDraft) == 1, "Bảng movie_drafts có 1 bản nháp")
        check(_count(Movie) == 0, "Bảng movies vẫn 0 dòng (không ghi phim thật)")
        session = get_session_factory()()
        try:
            draft = session.scalars(select(MovieDraft)).first()
            payload = draft.payload
            check(payload["title"] == "Phim Nháp Thử Nghiệm" and payload["adult"] == "true",
                  "Nội dung nháp lưu đúng (kể cả checkbox)")
            check(draft.movie_id == 888777 and draft.source == "create", "Nháp lưu đúng mã phim và loại")
            draft_id = int(draft.draft_id)
        finally:
            session.close()

        print("\n=== 3. Mở lại biểu mẫu kèm draft_id ===")
        r = client.get("/admin/movie/create")
        check(r.status_code == 200 and 'input.value = "888778"' in r.text,
              "Mở Thêm phim mới khi đang có nháp 888777 -> mã mới 888778 (không trùng nháp cũ)")
        check("input.readOnly = true" in r.text,
              "Ô mã phim ở trang thêm mới bị khoá, không cho sửa")

        # Lưu nháp mới từ form trống -> tạo nháp thứ 2, không ghi đè nháp cũ
        new_draft = dict(draft_form)
        new_draft.update({"draft_id": "", "movie_id": "888778", "title": "Phim Nháp Thứ Hai"})
        r = client.post("/admin/movie/draft/save", data=new_draft, follow_redirects=False)
        check(r.status_code == 303 and _count(MovieDraft) == 2,
              "Lưu nháp mới tạo bản nháp thứ 2, không ghi đè nháp cũ")
        r = client.post("/admin/movie/draft/delete",
                        data={"draft_id": str(_latest_other_draft_id(draft_id)), "draft_next": "/admin/movie/list"},
                        follow_redirects=False)
        check(_count(MovieDraft) == 1, "Xoá nháp thứ 2, giữ lại nháp cũ")
        r = client.get("/admin/movie/create?genres_all_op=contains&genres_all=Horror")
        check(r.status_code == 200 and "Quay lại danh sách phim" in r.text and 'id="leaveDraftModal"' in r.text,
              "Trang thêm phim có nút Quay lại danh sách phim và hộp thoại hỏi lưu nháp")
        check("Lưu nháp rồi quay lại" in r.text and "/admin/movie/list?genres_all_op=contains&amp;genres_all=Horror" in r.text,
              "Nút quay lại giữ nguyên bộ lọc (kể cả khi không lưu hoặc lưu nháp rồi quay lại)")
        r = client.post("/admin/movie/draft/save",
                        data={**draft_form, "draft_id": "", "movie_id": "777777",
                              "draft_next": "/admin/movie/list?genres_all_op=contains&genres_all=Horror"},
                        follow_redirects=False)
        check(r.status_code == 303 and r.headers.get("location", "").startswith(
            "/admin/movie/list?genres_all_op=contains&genres_all=Horror&draft_id="),
              "Lưu nháp rồi quay lại -> về danh sách phim kèm bộ lọc và draft_id")
        r = client.post("/admin/movie/draft/delete",
                        data={"draft_id": str(_latest_other_draft_id(draft_id)), "draft_next": "/admin/movie/list"},
                        follow_redirects=False)
        check(r.status_code == 303 and _count(MovieDraft) == 1, "Dọn nháp thử nghiệm, còn lại 1 nháp")
        r = client.get(f"/admin/movie/create?draft_id={draft_id}&genres_all_op=contains&genres_all=Horror")
        check(r.status_code == 200, f"GET create?draft_id -> {r.status_code}")
        check("/admin/movie/list?genres_all_op=contains&amp;genres_all=Horror" in r.text,
              "Khi đang tiếp tục nháp, nút quay lại vẫn giữ bộ lọc nhưng bỏ draft_id")
        html = r.text
        check("Phim Nháp Thử Nghiệm" in html and 'id="draft-data"' in html,
              "Biểu mẫu có dữ liệu bản nháp để điền sẵn")
        check("Đang nhập tiếp bản nháp" in html, "Hiện thông báo đang nhập tiếp bản nháp")
        check('name="draft_id" value="%d"' % draft_id in html, "Form mang theo draft_id")
        r = client.get(f"/admin/movie/create?draft_id={draft_id}&genres_all_op=contains&genres_all=Horror")
        check('href="/admin/movie/list?draft_id=' not in r.text, "Nút Huỷ không tạo vòng lặp draft")

        print("\n=== 4. Lưu lại cùng mã phim -> cập nhật, không trùng ===")
        draft_form["draft_id"] = str(draft_id)
        draft_form["title"] = "Phim Nháp Đã Sửa"
        r = client.post("/admin/movie/draft/save", data=draft_form, follow_redirects=False)
        check(r.status_code == 303, "Lưu lại nháp -> 303")
        check(_count(MovieDraft) == 1, "Vẫn chỉ 1 bản nháp (cập nhật bản cũ)")
        session = get_session_factory()()
        try:
            draft = session.get(MovieDraft, draft_id)
            check(draft.payload["title"] == "Phim Nháp Đã Sửa", "Tiêu đề nháp đã cập nhật")
        finally:
            session.close()

        print("\n=== 5. Bản nháp hiện trong trang danh sách phim & xoá nháp ===")
        r = client.get("/admin/movie/list")
        check(r.status_code == 200 and 'id="draftDropdown"' in r.text and "Phim Nháp Đã Sửa" in r.text,
              "GET /admin/movie/list -> có nút Bản nháp kèm danh sách trong dropdown")
        check('class="badge bg-yellow text-dark ms-1">1</span>' in r.text,
              "Nút Bản nháp hiển thị đúng số lượng (1)")
        check('<span class="fw-semibold text-muted">1</span>' in r.text,
              "Bản nháp đánh số thứ tự từ 1, không hiện mã nháp")
        check("#%d" % draft_id not in r.text.split('id="draftDropdown"')[1].split("</button>")[0],
              "Nút Bản nháp không hiện mã nháp dạng #id")
        check("/admin/movie/create?draft_id=" in r.text and "Tiếp tục" in r.text,
              "Có nút Tiếp tục cho bản nháp")
        check("Nháp phim" not in r.text, "Menu không còn mục trang Nháp phim riêng")
        r = client.get("/admin/drafts")
        check(r.status_code == 404, "Đường dẫn /admin/drafts đã bỏ (404)")
        r = client.post("/admin/movie/draft/delete", data={"draft_id": str(draft_id), "draft_next": "/admin/movie/list"},
                        follow_redirects=False)
        check(r.status_code == 303, "POST xoá nháp -> 303")
        check(_count(MovieDraft) == 0, "Bản nháp đã bị xoá")
        r = client.get("/admin/movie/list")
        check('id="draftDropdown"' not in r.text, "Hết nháp thì nút Bản nháp ẩn đi")

        print("\n=== 6. Lưu thật thì nháp tự xoá ===")
        draft_form["draft_id"] = ""
        draft_form["movie_id"] = "888778"
        draft_form["title"] = "Phim Thật Từ Nháp"
        client.post("/admin/movie/draft/save", data=draft_form, follow_redirects=False)
        check(_count(MovieDraft) == 1, "Tạo nháp cho phim sắp lưu thật")
        real_form = dict(draft_form)
        real_form.pop("draft_id", None)
        real_form.pop("draft_source", None)
        real_form.pop("draft_next", None)
        real_form["save"] = "Lưu"
        r = client.post("/admin/movie/create", data=real_form, follow_redirects=False)
        check(r.status_code in (302, 303), f"POST lưu phim thật -> {r.status_code}")
        check(_count(Movie) == 1, "Phim thật đã vào bảng movies")
        check(_count(MovieDraft) == 0, "Bản nháp tương ứng tự động bị xoá sau khi lưu thật")

    print("\n=== 7. File thật không đổi ===")
    check(_sha256(_REAL_TFIDF) == _TFIDF_HASH_BEFORE, "models/tfidf.pkl không đổi")
    check(_data_snapshot() == _DATA_BEFORE, "Các file trong ml/data/ không đổi")

    print(f"\nKẾT QUẢ: {PASSED}/{CHECKS} phép kiểm tra đạt.")


if __name__ == "__main__":
    try:
        run()
    finally:
        _cleanup()
