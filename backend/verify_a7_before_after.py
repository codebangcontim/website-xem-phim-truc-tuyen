"""
A7 - Kịch bản trước / sau trên tài khoản web mới (Thành viên A, Trụ cột 3).

Chạy hoàn toàn trên SQLite tạm + bản sao `tfidf.pkl` tạm; không ghi PostgreSQL thật,
không sửa `models/tfidf.pkl`, `ml/data/`.

Cách chạy (thư mục gốc dự án):
    .venv/Scripts/python.exe -m backend.verify_a7_before_after

Xuất tóm tắt JSON: `ml/reports/a7_before_after.json`.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_TMP_DIR = Path(tempfile.mkdtemp(prefix="cinematch_a7_"))
_REAL_TFIDF = _ROOT / "models" / "tfidf.pkl"
_TMP_TFIDF = _TMP_DIR / "tfidf.pkl"
_REPORT_PATH = _ROOT / "ml" / "reports" / "a7_before_after.json"

os.environ["DATABASE_URL"] = f"sqlite:///{(_TMP_DIR / 'verify_a7.db').as_posix()}"
shutil.copyfile(_REAL_TFIDF, _TMP_TFIDF)
os.utime(_TMP_TFIDF, None)

from backend.db import database  # noqa: E402

database._load_dotenv_once()
assert database.get_database_url().startswith("sqlite:///"), "Phải dùng SQLite tạm, không dùng DB thật!"

os.environ.setdefault("JWT_SECRET_KEY", "jwt_verify_a7_secret_0123456789abcdef")
os.environ["JWT_ALGORITHM"] = "HS256"
os.environ["JWT_ACCESS_TOKEN_EXPIRE_MINUTES"] = "60"

import ml.content as content  # noqa: E402

content.DEFAULT_ARTIFACT_PATH = _TMP_TFIDF
content._INDEX = None

from fastapi.testclient import TestClient  # noqa: E402

from backend.db.database import get_session_factory  # noqa: E402
from backend.db.models import User  # noqa: E402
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


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _pick_genre_movies(limit: int = 4) -> list[int]:
    """Chọn phim Sci-Fi/Action phổ biến, không adult, để người dùng mới chấm 5.0."""
    ctx = inference_service.ctx
    meta = inference_service.movie_meta
    assert ctx is not None
    picked: list[int] = []
    for mid in ctx.popular_ranking:
        m = meta.get(int(mid))
        if not m or m.get("adult"):
            continue
        genres = set(m.get("genres") or [])
        if genres & {"Sci-Fi", "Action"} and int(mid) not in picked:
            picked.append(int(mid))
        if len(picked) >= limit:
            break
    return picked


def _item_row(item: dict) -> dict:
    return {
        "movie_id": int(item["movie_id"]),
        "title": item.get("title", ""),
        "genres": item.get("genres", []),
        "score": item.get("score"),
        "is_exploration": bool(item.get("is_exploration", False)),
        "reason": item.get("reason", ""),
    }


def _profile_summary(profile: dict) -> dict:
    return {
        "has_profile": profile.get("has_profile"),
        "interaction_count": profile.get("interaction_count"),
        "noise_count": profile.get("noise_count"),
        "genre_affinities": profile.get("genre_affinities", []),
        "excluded_movie_ids": profile.get("excluded_movie_ids", []),
        "top_influential_movies": profile.get("top_influential_movies", []),
    }


def main() -> None:
    _TFIDF_BEFORE = _sha256(_REAL_TFIDF)
    with TestClient(app) as client:
        # Tạo trước 610 user "seed" để user mới đăng ký có user_id = 611 (> 610),
        # tránh trùng user_id MovieLens 1..610 trong `inference_service.ctx.user_seen`.
        session = get_session_factory()()
        try:
            session.add_all(
                [
                    User(username=f"seed_user_{i}", hashed_password=None, role="user", is_active=True)
                    for i in range(1, 611)
                ]
            )
            session.commit()
        finally:
            session.close()

        # Bước 1: đăng ký tài khoản web mới
        r = client.post(
            "/api/auth/register",
            json={"username": "a7_demo_user", "password": "matkhau_a7_demo_123", "full_name": "A7 Demo"},
        )
        check(r.status_code == 201, f"Bước 1: đăng ký tài khoản mới -> {r.status_code}")
        auth = r.json()
        token = auth["access_token"]
        user_id = int(auth["user"]["user_id"])
        check(user_id > 610, f"user_id mới = {user_id} (> 610, không trùng MovieLens)")
        headers = {"Authorization": f"Bearer {token}"}

        # Bước 2: Top 10 TRƯỚC tương tác + hồ sơ
        r_before_profile = client.get("/me/profile", headers=headers)
        check(r_before_profile.status_code == 200, "Bước 2: GET /me/profile trước tương tác -> 200")
        before_profile = r_before_profile.json()
        r_before_rec = client.post(
            "/api/recommend", json={"user_id": user_id, "top_k": 10}, headers=headers
        )
        check(r_before_rec.status_code == 200, "Bước 2: POST /api/recommend trước tương tác -> 200")
        before_body = r_before_rec.json()
        before_items = [_item_row(i) for i in before_body["items"]]
        before_ids = [i["movie_id"] for i in before_items]
        check(len(before_ids) == 10, "Top 10 TRƯỚC có đủ 10 phim")
        check(before_body.get("fallback_used") == "popular_cold_start",
              f"TRƯỚC dùng cold-start (fallback_used={before_body.get('fallback_used')})")

        # Bước 3: ghi tương tác thật qua /api/events + /api/feedback
        r_imp = client.post(
            "/api/events",
            json={
                "items": [{"movie_id": i["movie_id"], "position": pos} for pos, i in enumerate(before_items, 1)],
                "surface": "home",
                "model_version": before_body.get("model_version"),
            },
            headers=headers,
        )
        check(r_imp.status_code == 201, f"Bước 3: POST /api/events -> {r_imp.status_code}")
        impression_id = r_imp.json()["impression_id"]

        liked_movie_ids = _pick_genre_movies(4)
        check(len(liked_movie_ids) == 4, f"Chọn 4 phim Sci-Fi/Action: {liked_movie_ids}")
        rating_responses = []
        for mid in liked_movie_ids:
            rf = client.post(
                "/api/feedback",
                json={"movie_id": mid, "action": "rating", "rating": 5.0, "context": {"surface": "home"}},
                headers=headers,
            )
            check(rf.status_code == 201, f"Bước 3: chấm 5.0 cho phim #{mid} -> {rf.status_code}")
            rating_responses.append(rf.json())

        excluded_movie_id = before_ids[0]
        r_not = client.post(
            "/api/feedback",
            json={
                "movie_id": excluded_movie_id,
                "action": "not_interested",
                "impression_id": impression_id,
                "context": {"surface": "home"},
            },
            headers=headers,
        )
        check(r_not.status_code == 201 and r_not.json()["exclude_from_recommendation"] is True,
              f"Bước 3: not_interested cho phim #{excluded_movie_id} (đang ở Top 10 ban đầu)")
        not_interested_resp = r_not.json()

        short_watch_movie_id = before_ids[1] if len(before_ids) > 1 else before_ids[0]
        r_short = client.post(
            "/api/feedback",
            json={
                "movie_id": short_watch_movie_id,
                "action": "watch",
                "watch_seconds": 5,
                "impression_id": impression_id,
            },
            headers=headers,
        )
        check(r_short.status_code == 201, f"Bước 3: watch_seconds=5 cho phim #{short_watch_movie_id} -> {r_short.status_code}")
        short_resp = r_short.json()
        check(short_resp["signal_weight"] == 0.0 and short_resp["signal_type"] == "noise",
              f"Lượt xem 5 giây bị lọc thành watch_short, signal_weight={short_resp['signal_weight']}")

        # Bước 4: Top 10 SAU tương tác + hồ sơ
        r_after_profile = client.get("/me/profile", headers=headers)
        check(r_after_profile.status_code == 200, "Bước 4: GET /me/profile sau tương tác -> 200")
        after_profile = r_after_profile.json()
        r_after_rec = client.post(
            "/api/recommend", json={"user_id": user_id, "top_k": 10}, headers=headers
        )
        check(r_after_rec.status_code == 200, "Bước 4: POST /api/recommend sau tương tác -> 200")
        after_body = r_after_rec.json()
        after_items = [_item_row(i) for i in after_body["items"]]
        after_ids = [i["movie_id"] for i in after_items]
        check(len(after_ids) == 10, "Top 10 SAU có đủ 10 phim")
        check(excluded_movie_id not in after_ids,
              f"Phim bị not_interested #{excluded_movie_id} không còn trong Top 10 SAU")
        check(excluded_movie_id in after_profile["excluded_movie_ids"],
              "Hồ sơ SAU có phim bị loại trừ trong excluded_movie_ids")
        check(after_profile["has_profile"] is True and len(after_profile["genre_affinities"]) > 0,
              "Hồ sơ SAU đã có sở thích thể loại")
        check(short_resp["result"] == "ignored_short_watch" or short_resp["signal_type"] == "noise",
              "Lượt xem ngắn được đánh dấu nhiễu")

        before_genres = {g["genre"]: g["score"] for g in before_profile.get("genre_affinities", [])}
        after_genres = {g["genre"]: g["score"] for g in after_profile.get("genre_affinities", [])}
        genre_changes = []
        for genre in sorted(set(before_genres) | set(after_genres)):
            b = before_genres.get(genre)
            a = after_genres.get(genre)
            if a != b:
                genre_changes.append({"genre": genre, "before": b, "after": a})

        newly_entered = [
            {"movie_id": mid, "title": next((i["title"] for i in after_items if i["movie_id"] == mid), "")}
            for mid in after_ids
            if mid not in before_ids
        ]
        dropped_out = [
            {"movie_id": mid, "title": next((i["title"] for i in before_items if i["movie_id"] == mid), "")}
            for mid in before_ids
            if mid not in after_ids
        ]

        summary = {
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "note": "Chạy trên SQLite tạm; không ghi PostgreSQL thật, không sửa tfidf.pkl/ml/data.",
            "user": {"user_id": user_id, "username": "a7_demo_user"},
            "interactions": {
                "impression_id": impression_id,
                "ratings_5_0": [
                    {"movie_id": r["movie_id"], "action": r["action"], "signal_weight": r["signal_weight"]}
                    for r in rating_responses
                ],
                "not_interested": {
                    "movie_id": not_interested_resp["movie_id"],
                    "signal_weight": not_interested_resp["signal_weight"],
                    "exclude_from_recommendation": not_interested_resp["exclude_from_recommendation"],
                },
                "short_watch": {
                    "movie_id": short_resp["movie_id"],
                    "watch_seconds": 5,
                    "action_after": short_resp["action"],
                    "signal_type": short_resp["signal_type"],
                    "signal_weight": short_resp["signal_weight"],
                    "result": short_resp["result"],
                },
            },
            "before": {
                "profile": _profile_summary(before_profile),
                "recommendation": {
                    "model_version": before_body.get("model_version"),
                    "fallback_used": before_body.get("fallback_used"),
                    "items": before_items,
                },
            },
            "after": {
                "profile": _profile_summary(after_profile),
                "recommendation": {
                    "model_version": after_body.get("model_version"),
                    "fallback_used": after_body.get("fallback_used"),
                    "items": after_items,
                },
            },
            "comparison": {
                "excluded_movie_id": excluded_movie_id,
                "excluded_absent_after": excluded_movie_id not in after_ids,
                "newly_entered": newly_entered,
                "dropped_out": dropped_out,
                "genre_affinity_changes": genre_changes,
                "watch_short_weight_zero": short_resp["signal_weight"] == 0.0,
            },
        }
        _REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
        with _REPORT_PATH.open("w", encoding="utf-8") as f:
            json.dump(summary, f, ensure_ascii=False, indent=2)

        print("\n=== BẢNG ĐỐI CHIẾU A7 — TRƯỚC vs SAU TƯƠNG TÁC ===")
        print(f"Hồ sơ TRƯỚC: has_profile={before_profile['has_profile']}, "
              f"số thể loại={len(before_profile.get('genre_affinities', []))}, "
              f"excluded={before_profile.get('excluded_movie_ids', [])}")
        print(f"Hồ sơ SAU  : has_profile={after_profile['has_profile']}, "
              f"số thể loại={len(after_profile.get('genre_affinities', []))}, "
              f"excluded={after_profile.get('excluded_movie_ids', [])}")
        print(f"Top 10 TRƯỚC fallback={before_body.get('fallback_used')} | "
              f"Top 10 SAU fallback={after_body.get('fallback_used')}")
        print(f"{'#':>2}  {'TRƯỚC':<44} | {'SAU':<44}")
        for idx in range(10):
            b = before_items[idx]
            a = after_items[idx]
            mark = " (loại trừ)" if b["movie_id"] == excluded_movie_id else ""
            new_mark = " ★MỚI" if a["movie_id"] not in before_ids else ""
            left = f"#{b['movie_id']} {b['title'][:34]}{mark}"
            right = f"#{a['movie_id']} {a['title'][:34]}{new_mark}"
            print(f"{idx + 1:>2}  {left:<44} | {right:<44}")
        print("Thể loại thay đổi (điểm ưa thích):")
        if genre_changes:
            for change in genre_changes:
                print(f"  - {change['genre']}: {change['before']} -> {change['after']}")
        else:
            print("  (không đổi)")
        print(f"Phim mới vào Top 10: {[x['movie_id'] for x in newly_entered]}")
        print(f"Phim rời Top 10    : {[x['movie_id'] for x in dropped_out]}")
        print(f"Xem 5 giây: signal_type={short_resp['signal_type']}, "
              f"signal_weight={short_resp['signal_weight']}, result={short_resp['result']}")
        print(f"Đã ghi: {_REPORT_PATH}")

        check(_sha256(_REAL_TFIDF) == _TFIDF_BEFORE, "models/tfidf.pkl thật không đổi")

    print(f"\nKẾT QUẢ: {PASSED}/{CHECKS} phép kiểm tra đạt.")


if __name__ == "__main__":
    main()
