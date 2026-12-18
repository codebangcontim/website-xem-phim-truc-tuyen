"""
Kiểm tra Đợt 2: xác thực `backend/auth/`, bảo vệ API lõi (Lỗi 3) và bảo mật admin (Lỗi 6).

Cách chạy từ thư mục gốc dự án:
    .venv/Scripts/python.exe -m backend.auth.verify_auth

Dùng CSDL SQLite tạm và bản sao tạm `tfidf.pkl`; không ghi vào PostgreSQL thật,
không sửa `ml/data/`, `models/`.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_TMP_DIR = Path(tempfile.mkdtemp(prefix="cinematch_auth_"))
_REAL_TFIDF = _ROOT / "models" / "tfidf.pkl"
_TMP_TFIDF = _TMP_DIR / "tfidf.pkl"

os.environ["DATABASE_URL"] = f"sqlite:///{(_TMP_DIR / 'verify_auth.db').as_posix()}"
shutil.copyfile(_REAL_TFIDF, _TMP_TFIDF)
os.utime(_TMP_TFIDF, None)

from backend.db import database  # noqa: E402

database._load_dotenv_once()
assert database.get_database_url().startswith("sqlite:///"), "Phải dùng SQLite tạm, không dùng DB thật!"

ADMIN_USER = "admin_verify_auth"
ADMIN_PASS = "mat_khau_admin_verify_auth"
ADMIN_SECRET = "secret_verify_auth_0123456789abcdef"
os.environ["ADMIN_USERNAME"] = ADMIN_USER
os.environ["ADMIN_PASSWORD"] = ADMIN_PASS
os.environ["ADMIN_SECRET_KEY"] = ADMIN_SECRET
os.environ["JWT_SECRET_KEY"] = "jwt_verify_auth_secret_0123456789abcdef"
os.environ["JWT_ALGORITHM"] = "HS256"
os.environ["JWT_ACCESS_TOKEN_EXPIRE_MINUTES"] = "60"

import ml.content as content  # noqa: E402

content.DEFAULT_ARTIFACT_PATH = _TMP_TFIDF
content._INDEX = None

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402

from backend.admin import UserAdmin, reset_admin_login_rate_limit  # noqa: E402
from backend.auth.router import reset_login_rate_limit  # noqa: E402
from backend.auth.security import hash_password, verify_password  # noqa: E402
from backend.db.database import get_session_factory  # noqa: E402
from backend.db.models import User  # noqa: E402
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


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


_TFIDF_BEFORE = _sha256(_REAL_TFIDF)


def _db_user(username: str) -> User | None:
    session = get_session_factory()()
    try:
        return session.scalars(select(User).where(User.username == username)).first()
    finally:
        session.close()


def main() -> None:
    with TestClient(app) as client:
        print("=== 1. Đăng ký ===")
        r = client.post(
            "/api/auth/register",
            json={
                "username": "alice",
                "password": "matkhau_alice_123",
                "email": "alice@example.com",
                "full_name": "Alice",
                "session_key": "guest_alice",
            },
        )
        check(r.status_code == 201, f"Đăng ký alice thành công (status {r.status_code})")
        body = r.json()
        check(body.get("token_type") == "bearer" and body.get("access_token"), "Trả access_token hợp lệ")
        check("hashed_password" not in body.get("user", {}), "Không trả hashed_password trong response")
        alice_id = int(body["user"]["user_id"])
        stored = _db_user("alice")
        check(stored is not None and stored.hashed_password and stored.hashed_password.startswith("$2"),
              "Mật khẩu lưu DB là chuỗi băm bcrypt")
        check(verify_password("matkhau_alice_123", stored.hashed_password) is True,
              "verify_password đúng với mật khẩu đã đăng ký")
        check(stored.role == "user" and stored.is_active is True, "Mặc định role=user, is_active=True")

        r_dup = client.post("/api/auth/register", json={"username": "alice", "password": "matkhau_khac_123"})
        check(r_dup.status_code in (400, 409), f"Trùng username bị chặn ({r_dup.status_code})")
        r_dup_email = client.post(
            "/api/auth/register",
            json={"username": "alice2", "password": "matkhau_khac_123", "email": "alice@example.com"},
        )
        check(r_dup_email.status_code in (400, 409), f"Trùng email bị chặn ({r_dup_email.status_code})")

        r_bob = client.post("/api/auth/register", json={"username": "bob", "password": "matkhau_bob_123"})
        check(r_bob.status_code == 201, "Đăng ký bob thành công")
        bob_id = int(r_bob.json()["user"]["user_id"])

        print("=== 2. Đăng nhập & /api/auth/me ===")
        r_bad = client.post("/api/auth/login", json={"username": "alice", "password": "sai_mat_khau"})
        check(r_bad.status_code == 401, "Đăng nhập sai mật khẩu -> 401")
        r_login = client.post("/api/auth/login", json={"username": "alice", "password": "matkhau_alice_123"})
        check(r_login.status_code == 200 and r_login.json().get("access_token"), "Đăng nhập đúng -> 200 + JWT")
        alice_token = r_login.json()["access_token"]
        alice_headers = {"Authorization": f"Bearer {alice_token}"}
        r_me = client.get("/api/auth/me", headers=alice_headers)
        check(r_me.status_code == 200 and r_me.json()["username"] == "alice", "GET /api/auth/me có token -> 200")
        check("hashed_password" not in r_me.json(), "GET /api/auth/me không lộ hashed_password")
        check(client.get("/api/auth/me").status_code == 401, "GET /api/auth/me không token -> 401")
        check(client.get("/api/auth/me", headers={"Authorization": "Bearer token.sai.xyz"}).status_code == 401,
              "GET /api/auth/me token sai -> 401")

        print("=== 2b. Rate-limit /api/auth/login ===")
        reset_login_rate_limit()
        wrong_statuses = []
        for _ in range(5):
            rr = client.post(
                "/api/auth/login",
                json={"username": "bob", "password": "sai_mat_khau_lien_tuc"},
            )
            wrong_statuses.append(rr.status_code)
        check(wrong_statuses == [401] * 5, f"5 lần sai liên tiếp đều trả 401 ({wrong_statuses})")
        rr = client.post(
            "/api/auth/login",
            json={"username": "bob", "password": "matkhau_bob_123"},
        )
        check(rr.status_code == 429, f"Lần thứ 6 bị khoá tạm -> 429 ({rr.status_code})")
        check("Retry-After" in rr.headers, "429 có header Retry-After")
        reset_login_rate_limit()
        for _ in range(4):
            client.post("/api/auth/login", json={"username": "bob", "password": "sai_mat_khau"})
        rr = client.post("/api/auth/login", json={"username": "bob", "password": "matkhau_bob_123"})
        check(rr.status_code == 200, "Đăng nhập đúng sau 4 lần sai -> 200 và reset bộ đếm")
        rr_again = client.post("/api/auth/login", json={"username": "bob", "password": "sai_mat_khau"})
        check(rr_again.status_code == 401, "Sau khi reset bộ đếm, sai lại vẫn 401 (chưa bị khoá)")
        reset_login_rate_limit()

        print("=== 3. Bảo vệ API lõi (Lỗi 3) ===")
        r = client.post("/api/events", json={"user_id": bob_id, "items": [{"movie_id": 1}]}, headers=alice_headers)
        check(r.status_code == 403, "alice gọi /api/events với user_id của bob -> 403")
        r = client.post(
            "/api/feedback",
            json={"user_id": bob_id, "movie_id": 1, "action": "click"},
            headers=alice_headers,
        )
        check(r.status_code == 403, "alice gọi /api/feedback với user_id của bob -> 403")
        r = client.get(f"/me/profile?user_id={bob_id}", headers=alice_headers)
        check(r.status_code == 403, "alice gọi /me/profile với user_id của bob -> 403")
        r = client.get(f"/api/profile/{bob_id}", headers=alice_headers)
        check(r.status_code == 403, "alice gọi /api/profile/<bob> -> 403")
        r = client.get("/api/profile/1")
        check(r.status_code == 403, "Khách gọi /api/profile/<user_id> -> 403")
        r = client.post("/api/events", json={"user_id": bob_id, "items": [{"movie_id": 1}]})
        check(r.status_code == 403, "Khách gọi /api/events với user_id -> 403")
        r = client.get("/me/profile?include_vector=true&session_key=guest_x")
        check(r.status_code == 403, "Khách xin include_vector=true -> 403")
        r = client.get("/me/profile?include_vector=true", headers=alice_headers)
        check(r.status_code == 403, "User thường xin include_vector=true -> 403")
        r = client.get("/me/profile", headers=alice_headers)
        check(r.status_code == 200 and r.json()["user_id"] == alice_id,
              "alice gọi /me/profile bằng token -> 200 hồ sơ của chính mình")
        r = client.post(
            "/api/feedback",
            json={"movie_id": 1, "action": "not_interested"},
            headers=alice_headers,
        )
        check(r.status_code == 201, "alice ghi feedback không cần user_id -> tự gắn user_id từ token")
        r = client.post(
            "/api/events",
            json={"items": [{"movie_id": 1}]},
            headers=alice_headers,
        )
        check(r.status_code == 201, "alice ghi /api/events không cần user_id -> tự gắn từ token")
        r = client.get("/me/profile?session_key=guest_x")
        check(r.status_code == 200, "Khách dùng session_key gọi /me/profile -> 200")

        print("=== 4. UserAdmin băm mật khẩu ===")
        import asyncio

        view = UserAdmin()
        model = User(username="admin_created", email=None, full_name="Admin Created", role="user", is_active=True)
        data = {"username": "admin_created", "role": "user", "is_active": True, "password": "matkhau_admin_123"}
        asyncio.run(view.on_model_change(data, model, True, None))
        check("password" not in data, "Trường password không lọt vào dữ liệu cột DB")
        check(bool(model.hashed_password) and model.hashed_password.startswith("$2"),
              "Tạo mới có password -> băm bcrypt vào hashed_password")
        check(verify_password("matkhau_admin_123", model.hashed_password) is True, "Hash mới kiểm tra đúng")
        old_hash = model.hashed_password
        data_edit_blank = {"username": "admin_created", "role": "user", "password": ""}
        asyncio.run(view.on_model_change(data_edit_blank, model, False, None))
        check(model.hashed_password == old_hash, "Sửa để trống mật khẩu -> giữ nguyên hash cũ")
        data_edit_new = {"username": "admin_created", "role": "user", "password": "matkhau_moi_456"}
        asyncio.run(view.on_model_change(data_edit_new, model, False, None))
        check(model.hashed_password != old_hash and verify_password("matkhau_moi_456", model.hashed_password),
              "Sửa có mật khẩu mới -> cập nhật hash mới")

        client.post("/admin/login", data={"username": ADMIN_USER, "password": ADMIN_PASS}, follow_redirects=False)
        r_create = client.get("/admin/user/create")
        check(r_create.status_code == 200 and 'name="password"' in r_create.text
              and 'name="hashed_password"' not in r_create.text,
              "Form tạo người dùng có ô password, không có ô hashed_password")
        r_detail = client.get(f"/admin/user/details/{alice_id}")
        check(r_detail.status_code == 200 and (stored.hashed_password or "x") not in r_detail.text,
              "Trang chi tiết người dùng không lộ hashed_password")

        print("=== 5. Rate-limit /admin/login ===")
        reset_admin_login_rate_limit()
        statuses = []
        for _ in range(5):
            rr = client.post(
                "/admin/login",
                data={"username": "ke_tan_cong", "password": "sai_lien_tuc"},
                follow_redirects=False,
            )
            statuses.append(rr.status_code)
        check(all(s != 429 for s in statuses), f"5 lần sai đầu chưa bị khóa ({statuses})")
        rr = client.post(
            "/admin/login",
            data={"username": "ke_tan_cong", "password": ADMIN_PASS},
            follow_redirects=False,
        )
        check(rr.status_code == 429, f"Lần thứ 6 bị tạm khóa rate-limit ({rr.status_code})")
        reset_admin_login_rate_limit()

        check(_sha256(_REAL_TFIDF) == _TFIDF_BEFORE, "models/tfidf.pkl không bị thay đổi")

    print(f"\nKẾT QUẢ: {PASSED}/{CHECKS} phép kiểm tra đạt.")


if __name__ == "__main__":
    main()
