"""
Kiểm tra Đợt 1: nối hồ sơ A4/A5 vào /api/recommend và thêm 2 alias A9.

Cách chạy từ thư mục gốc dự án:
    .venv/Scripts/python.exe -m backend.verify_wave1

Dùng CSDL SQLite tạm và bản sao tạm của `models/tfidf.pkl`; không ghi vào
PostgreSQL thật, không sửa `ml/data/`, `models/`.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_TMP_DIR = Path(tempfile.mkdtemp(prefix="cinematch_wave1_"))
_REAL_TFIDF = _ROOT / "models" / "tfidf.pkl"
_TMP_TFIDF = _TMP_DIR / "tfidf.pkl"

os.environ["DATABASE_URL"] = f"sqlite:///{(_TMP_DIR / 'verify_wave1.db').as_posix()}"
os.environ.setdefault("JWT_SECRET_KEY", "jwt_verify_wave1_secret_0123456789abcdef")
os.environ.setdefault("JWT_ALGORITHM", "HS256")
shutil.copyfile(_REAL_TFIDF, _TMP_TFIDF)
os.utime(_TMP_TFIDF, None)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


_TFIDF_BEFORE = _sha256(_REAL_TFIDF)

from backend.db import database  # noqa: E402

database._load_dotenv_once()
assert database.get_database_url().startswith("sqlite:///"), "Phải dùng SQLite tạm, không dùng DB thật!"

import ml.content as content  # noqa: E402

content.DEFAULT_ARTIFACT_PATH = _TMP_TFIDF
content._INDEX = None

from fastapi.testclient import TestClient  # noqa: E402

import backend.api.recommend as recommend_api  # noqa: E402
from backend.main import app  # noqa: E402
from backend.services.inference_service import inference_service  # noqa: E402

CHECKS = 0
PASSED = 0


def check(condition: bool, message: str) -> None:
    global CHECKS, PASSED
    CHECKS += 1
    if not condition:
        raise AssertionError(message)
    PASSED += 1
    print(f"  [OK] {message}")


def main() -> None:
    with TestClient(app) as client:
        print("=== 1. /me/profile (A9) ===")
        r = client.get("/me/profile")
        check(r.status_code == 400, "Thiếu cả user_id và session_key -> 400")
        r = client.get("/me/profile?session_key=sess_wave1")
        check(r.status_code == 200 and "genre_affinities" in r.json(),
              "session_key hợp lệ -> 200 kèm genre_affinities")
        check("recent_interactions" in r.json(), "Hồ sơ có trường recent_interactions")
        r = client.get("/me/profile?user_id=999999")
        check(r.status_code == 403,
              "Khách gửi user_id (không token) -> 403 đúng luật auth")
        r = client.post(
            "/api/auth/register",
            json={"username": "wave1_user", "password": "matkhau_wave1_123"},
        )
        check(r.status_code == 201, f"Đăng ký user kiểm tra token -> {r.status_code}")
        reg = r.json()
        r = client.get("/me/profile", headers={"Authorization": f"Bearer {reg['access_token']}"})
        check(r.status_code == 200 and r.json()["user_id"] == reg["user"]["user_id"],
              "Có token hợp lệ gọi /me/profile -> 200 hồ sơ của chính mình")

        print("=== 2. /api/recommend gộp loại trừ từ hồ sơ A ===")
        mid = int(inference_service.ctx.popular_ranking[0])
        r = client.post(
            "/api/feedback",
            json={"session_key": "sess_wave1", "movie_id": mid, "action": "not_interested"},
        )
        check(r.status_code == 201 and r.json()["exclude_from_recommendation"] is True,
              f"Ghi not_interested cho phim phổ biến #{mid} -> bật cờ loại trừ")
        prof = client.get("/me/profile?session_key=sess_wave1").json()
        check(mid in prof["excluded_movie_ids"], "Hồ sơ A5 đã có phim trong excluded_movie_ids")
        r = client.post("/api/recommend", json={"session_key": "sess_wave1", "top_k": 10})
        check(r.status_code == 200, "POST /api/recommend kèm session_key -> 200")
        ids = [item["movie_id"] for item in r.json()["items"]]
        check(mid not in ids, f"Phim bị loại trừ #{mid} không xuất hiện trong Top 10")

        print("=== 3. Dự phòng an toàn ===")
        r = client.post("/api/recommend", json={"top_k": 5})
        check(r.status_code == 200 and len(r.json()["items"]) == 5,
              "Không có user_id/session_key -> vẫn 200 (cold-start)")
        original = recommend_api.get_profile
        recommend_api.get_profile = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("lỗi giả lập"))
        try:
            r = client.post("/api/recommend", json={"session_key": "sess_wave1", "top_k": 5})
            check(r.status_code == 200 and len(r.json()["items"]) > 0,
                  "get_profile lỗi -> /api/recommend vẫn 200 nhờ bắt lỗi + ghi log")
        finally:
            recommend_api.get_profile = original

        print("=== 4. /chat/search (A9) ===")
        body = {"message": "action movie", "use_llm": False, "session_key": "sess_wave1", "top_n": 5}
        r_search = client.post("/chat/search", json=body)
        check(r_search.status_code == 200, "POST /chat/search -> 200")
        search_ids = [m["movie_id"] for m in r_search.json().get("movies", [])]
        check(len(search_ids) > 0, "POST /chat/search trả danh sách phim từ kho")
        r_chat = client.post("/api/chat", json={"message": "action movie", "use_llm": False, "top_n": 5})
        chat_ids = [m["movie_id"] for m in r_chat.json().get("movies", [])]
        check(r_chat.status_code == 200 and search_ids == chat_ids,
              "Kết quả /chat/search giống /api/chat (dùng chung engine)")

        print("=== 5. OpenAPI & file thật ===")
        spec = client.get("/openapi.json").json()
        paths = spec.get("paths", {})
        check("/me/profile" in paths and "/chat/search" in paths,
              "/openapi.json có /me/profile và /chat/search")
        check("/api/recommend" in paths, "Route /api/recommend không đổi")
        check(_sha256(_REAL_TFIDF) == _TFIDF_BEFORE, "models/tfidf.pkl không bị thay đổi")

    print(f"\nKẾT QUẢ: {PASSED}/{CHECKS} phép kiểm tra đạt.")


if __name__ == "__main__":
    main()
