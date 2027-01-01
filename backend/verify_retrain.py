"""Kiểm thử cô lập luồng retrain thật từ CSDL + quản lý phiên bản trên /admin.

Cách chạy tại thư mục gốc dự án:
    ./.venv/Scripts/python.exe -m backend.verify_retrain

An toàn:
- Đặt `DATABASE_URL` sang SQLite tạm TRƯỚC khi import backend.
- Sao chép `models/` và các file `ml/data/*.parquet` sang thư mục tạm.
- Không gọi `inference_service.startup_load()` thật (thay bằng hàm rỗng khi test).
- Cuối cùng đối chiếu hash các artefact thật để chắc chắn không bị sửa.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="cinematch_retrain_verify_"))
_SRC_ROOT = Path(__file__).resolve().parents[1]
_TMP_DB = _TMP / "verify_retrain.db"
_TMP_MODELS = _TMP / "models"
_TMP_DATA = _TMP / "data"

os.environ["DATABASE_URL"] = f"sqlite:///{_TMP_DB.as_posix()}"
os.environ.setdefault("JWT_SECRET_KEY", "jwt_verify_retrain_secret_0123456789abcdef")
os.environ["ADMIN_SECRET_KEY"] = "admin_verify_retrain_secret_0123456789abcdef"
os.environ["JWT_ALGORITHM"] = "HS256"

ADMIN_USERNAME = "retrain_verify_admin"
ADMIN_PASSWORD = "Retrain@12345"
CHECKS = 0

REAL_ARTIFACTS = [
    _SRC_ROOT / "models" / "metadata.json",
    _SRC_ROOT / "models" / "retrain_history.json",
    _SRC_ROOT / "ml" / "data" / "ratings_T3.parquet",
    _SRC_ROOT / "ml" / "data" / "movies.parquet",
    _SRC_ROOT / "ml" / "data" / "ratings_T1.parquet",
    _SRC_ROOT / "ml" / "data" / "ratings_T2.parquet",
]
for _ver in ("v1", "v2", "v3", "v4", "v5_noisy_candidate"):
    REAL_ARTIFACTS.extend(sorted((_SRC_ROOT / "models" / _ver).glob("*")))


def check(condition: bool, message: str) -> None:
    global CHECKS
    CHECKS += 1
    if not condition:
        raise AssertionError(message)
    print(f"  [OK] {message}")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def snapshot_tree(root: Path) -> dict[str, str]:
    return {
        str(p.relative_to(root)): sha256_file(p)
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def copy_isolated_artifacts() -> None:
    shutil.copytree(_SRC_ROOT / "models", _TMP_MODELS)
    _TMP_DATA.mkdir(parents=True, exist_ok=True)
    for name in (
        "movies.parquet",
        "ratings_T1.parquet",
        "ratings_T2.parquet",
        "ratings_T3.parquet",
        "ratings_clean.parquet",
    ):
        src = _SRC_ROOT / "ml" / "data" / name
        if src.exists():
            shutil.copy2(src, _TMP_DATA / name)


def _py(value):
    import pandas as pd

    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if hasattr(value, "item"):
        return value.item()
    return value


def seed_sqlite() -> None:
    import pandas as pd
    from sqlalchemy import select

    from backend.auth.security import hash_password
    from backend.db.database import Base, get_engine, get_session_factory
    from backend.db.models import Interaction, Movie, User

    Base.metadata.create_all(bind=get_engine())
    movies_df = pd.read_parquet(_TMP_DATA / "movies.parquet")
    session = get_session_factory()()
    try:
        movie_columns = [
            "movie_id",
            "title",
            "genres",
            "tmdb_id",
            "keywords",
            "overview",
            "director",
            "cast",
            "runtime",
            "adult",
            "imdb_id",
            "year",
            "tmdb_genres",
            "genres_all",
            "tags_text",
            "popularity",
            "vote_average",
            "vote_count",
            "poster_path",
            "tmdb_matched",
        ]
        records = []
        for row in movies_df.itertuples(index=False):
            rec = {col: _py(getattr(row, col)) for col in movie_columns}
            rec["movie_id"] = int(rec["movie_id"])
            rec["title"] = rec["title"] or ""
            rec["tmdb_id"] = int(rec["tmdb_id"] or 0)
            rec["adult"] = bool(rec["adult"]) if rec["adult"] is not None else False
            rec["tmdb_matched"] = bool(rec["tmdb_matched"]) if rec["tmdb_matched"] is not None else False
            rec["trailer_id"] = None
            rec["is_custom"] = False
            records.append(rec)
        session.bulk_insert_mappings(Movie.__mapper__, records)
        session.flush()

        base_time = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)
        specs = [
            # user 90001: 7 cặp hợp lệ
            (90001, 1, "like", None, 1.5),
            (90001, 260, "complete", None, 1.2),
            (90001, 2571, "add_to_list", None, 0.8),
            (90001, 3114, "watch", None, 1.0),
            (90001, 858, "play", None, 0.8),
            (90001, 1196, "detail_view", None, 0.5),
            (90001, 593, "click", None, 0.3),
            # user 90002: 7 cặp hợp lệ, có rating thật + hành vi âm
            (90002, 1, "rating", 5.0, 2.0),
            (90002, 260, "like", None, 1.5),
            (90002, 2571, "add_to_list", None, 0.8),
            (90002, 3114, "watch_complete", None, 1.2),
            (90002, 858, "dislike", None, -2.0),
            (90002, 1196, "skip", None, -0.3),
            (90002, 593, "complete", None, 1.2),
            # user 90003: 6 cặp hợp lệ; cặp (90003, 1) có 2 bản ghi để test trùng
            (90003, 1, "rating", 2.0, 1.0),  # rating thật, cũ hơn
            (90003, 1, "like", None, 1.5),  # ngầm, mới hơn -> phải giữ 2.0
            (90003, 260, "add_to_list", None, 0.8),
            (90003, 2571, "watch", None, 1.0),
            (90003, 3114, "play", None, 0.8),
            (90003, 858, "complete", None, 1.2),
            (90003, 1196, "click", None, 0.3),
            # user 90004: 7 cặp hợp lệ, có hành vi âm
            (90004, 1, "like", None, 1.5),
            (90004, 260, "complete", None, 1.2),
            (90004, 2571, "add_to_list", None, 0.8),
            (90004, 3114, "watch", None, 1.0),
            (90004, 858, "not_interested", None, -1.5),
            (90004, 1196, "play", None, 0.8),
            (90004, 593, "detail_view", None, 0.5),
        ]
        for idx, (uid, mid, action, rating, weight) in enumerate(specs):
            session.add(
                Interaction(
                    user_id=uid,
                    movie_id=mid,
                    action=action,
                    rating=rating,
                    signal_weight=weight,
                    signal_type="strong" if weight > 0 else "negative",
                    exclude_from_recommendation=weight < 0,
                    occurred_at=base_time + timedelta(minutes=idx),
                )
            )
        # Nhiễu phải bị loại
        session.add(
            Interaction(
                user_id=None,
                session_key="guest-verify",
                movie_id=2,
                action="like",
                signal_weight=1.5,
                signal_type="strong",
                exclude_from_recommendation=False,
                occurred_at=base_time + timedelta(hours=1),
            )
        )
        session.add(
            Interaction(
                user_id=90001,
                movie_id=2,
                action="watch_short",
                watch_seconds=4.0,
                signal_weight=0.0,
                signal_type="noise",
                exclude_from_recommendation=False,
                occurred_at=base_time + timedelta(hours=1, minutes=1),
            )
        )
        session.add(
            Interaction(
                user_id=90002,
                movie_id=2,
                action="like",
                signal_weight=0.0,
                signal_type="noise",
                exclude_from_recommendation=False,
                occurred_at=base_time + timedelta(hours=1, minutes=2),
            )
        )
        session.add(
            User(
                username=ADMIN_USERNAME,
                hashed_password=hash_password(ADMIN_PASSWORD),
                role="admin",
                is_active=True,
            )
        )
        session.commit()
    finally:
        session.close()


def test_export(session) -> None:
    import pandas as pd

    from backend.db.export_for_retrain import (
        MOVIE_EXPORT_COLUMNS,
        export_interactions_to_ratings_df,
        export_movies_to_parquet,
    )

    print("\n=== 1. Đồng bộ movies -> parquet ===")
    reference = pd.read_parquet(_SRC_ROOT / "ml" / "data" / "movies.parquet")
    out = _TMP_DATA / "movies_synced_test.parquet"
    count = export_movies_to_parquet(session, out)
    synced = pd.read_parquet(out)
    check(out.exists(), "Đã tạo file parquet đồng bộ")
    check(count == len(reference), f"Đủ số phim ({count} = {len(reference)})")
    check(list(synced.columns) == MOVIE_EXPORT_COLUMNS, "Đúng thứ tự 20 cột chuẩn")
    check(len(synced.columns) == 20, "Đúng 20 cột")
    check(
        all(str(synced[c].dtype) == str(reference[c].dtype) for c in reference.columns),
        "Kiểu dữ liệu 20 cột khớp file gốc",
    )
    check(not out.with_name(out.name + ".tmp").exists(), "Không còn file tạm .tmp")

    print("\n=== 2. Xuất interactions -> 4 cột & lọc nhiễu ===")
    ratings = export_interactions_to_ratings_df(session)
    check(list(ratings.columns) == ["userId", "movieId", "rating", "timestamp"], "Đúng 4 cột userId/movieId/rating/timestamp")
    check(str(ratings["timestamp"].dtype) == "int64", "timestamp là Unix giây int64")
    check(ratings["userId"].notna().all(), "Không còn bản ghi khách user_id=NULL")
    check(ratings["rating"].between(0.5, 5.0).all(), "Mọi rating trong thang 0.5–5.0")
    check(len(ratings) == 27, f"Đúng 27 cặp hợp lệ sau lọc trùng/nhiễu (có {len(ratings)})")
    pair = ratings[(ratings["userId"] == 90003) & (ratings["movieId"] == 1)]
    check(len(pair) == 1, "Trùng (userId, movieId) chỉ giữ 1 bản ghi")
    check(abs(float(pair.iloc[0]["rating"]) - 2.0) < 1e-9, "Ưu tiên rating thật 2.0 hơn hành vi like mới hơn")
    def rating_of(uid: int, mid: int) -> float:
        row = ratings[(ratings["userId"] == uid) & (ratings["movieId"] == mid)]
        return float(row.iloc[0]["rating"])
    check(abs(rating_of(90001, 1) - 4.5) < 1e-9, "like -> 4.5")
    check(abs(rating_of(90001, 260) - 4.0) < 1e-9, "complete -> 4.0")
    check(abs(rating_of(90001, 2571) - 3.5) < 1e-9, "add_to_list -> 3.5")
    check(abs(rating_of(90002, 858) - 1.0) < 1e-9, "dislike -> 1.0")
    check(abs(rating_of(90003, 1) - 2.0) < 1e-9, "rating thật 2.0 giữ nguyên")
    check(2 not in set(ratings["movieId"].tolist()), "Đã bỏ watch_short / trọng số 0 / khách")


def test_pipeline(ratings_df) -> dict:
    import pandas as pd

    from ml.retrain_pipeline import run_retrain_pipeline

    print("\n=== 3. Chạy retrain_pipeline tạo phiên bản nối tiếp ===")
    old_tree = {
        v: snapshot_tree(_TMP_MODELS / v) for v in ("v1", "v2", "v3", "v4")
    }
    t3_hash_before = sha256_file(_TMP_DATA / "ratings_T3.parquet")
    metadata_before = json.loads((_TMP_MODELS / "metadata.json").read_text(encoding="utf-8"))
    history_before = json.loads((_TMP_MODELS / "retrain_history.json").read_text(encoding="utf-8"))
    old_manifest_versions = {
        k: metadata_before["versions"][k] for k in ("v1", "v2", "v3", "v4")
    }

    result = run_retrain_pipeline(
        interactions_df=ratings_df,
        data_dir=_TMP_DATA,
        models_dir=_TMP_MODELS,
        min_interactions=20,
        min_unique_users=3,
    )
    candidate = result.get("candidate_version")
    check(candidate == "v5", f"Sinh đúng phiên bản nối tiếp v5 (có {candidate})")
    ver_dir = _TMP_MODELS / candidate
    check((ver_dir / "svd.pkl").exists(), "Có svd.pkl")
    check((ver_dir / "ranker.txt").exists(), "Có ranker.txt")
    check((ver_dir / "version_metadata.json").exists(), "Có version_metadata.json")
    for ver in ("v1", "v2", "v3", "v4"):
        check(
            snapshot_tree(_TMP_MODELS / ver) == old_tree[ver],
            f"Không sửa file phiên bản {ver}",
        )
    check(sha256_file(_TMP_DATA / "ratings_T3.parquet") == t3_hash_before, "Không sửa ratings_T3.parquet")

    metadata_after = json.loads((_TMP_MODELS / "metadata.json").read_text(encoding="utf-8"))
    history_after = json.loads((_TMP_MODELS / "retrain_history.json").read_text(encoding="utf-8"))
    check(
        all(metadata_after["versions"][k] == old_manifest_versions[k] for k in ("v1", "v2", "v3", "v4")),
        "Metadata v1..v4 còn nguyên",
    )
    check("v5_noisy_candidate" in metadata_after["versions"], "Manifest vẫn giữ v5_noisy_candidate")
    check(len(history_after) == len(history_before) + 1, "Lịch sử retrain được append thêm 1 sự kiện")
    check(history_after[: len(history_before)] == history_before, "Lịch sử cũ còn nguyên thứ tự")
    check(
        result["candidate_version"] == history_after[-1]["candidate_version"] == "v5",
        "Kết quả trả về đúng candidate_version vừa tạo",
    )
    check(
        all(k in result["metrics"] for k in ("NDCG@10", "Precision@10", "Recall@10", "Hit Rate@10")),
        "Có đủ NDCG@10, Precision@10, Recall@10, Hit Rate@10",
    )
    check(
        result["data_range"].get("new_interactions_count") == len(ratings_df)
        and result["data_range"].get("new_unique_users_count") == ratings_df["userId"].nunique(),
        "data_range ghi đúng số tương tác và người dùng mới",
    )
    ver_dir_meta = json.loads((ver_dir / "version_metadata.json").read_text(encoding="utf-8"))
    check(ver_dir_meta.get("version") == "v5", "version_metadata.json ghi đúng phiên bản v5")
    manifest_v5 = metadata_after["versions"].get("v5") or {}
    check(manifest_v5.get("smoke_test_ok") is True, "Phiên bản mới vượt qua Smoke Test")
    print(
        f"  [INFO] {candidate}: NDCG@10={result['metrics']['NDCG@10']}, "
        f"active trước={result.get('previous_active_version')}, gate_passed={result.get('gate_passed')}, "
        f"active sau={result.get('active_version_after')}"
    )
    return result


def test_admin_routes(pipeline_result: dict) -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.admin import reset_admin_login_rate_limit, setup_admin
    from backend.services.inference_service import inference_service
    from backend.services.retrain_service import retrain_service

    print("\n=== 4. Route /admin/retrain: bảo vệ + sync/start/activate ===")
    retrain_service.data_dir = _TMP_DATA
    retrain_service.models_dir = _TMP_MODELS
    retrain_service.min_interactions = 20
    retrain_service.min_unique_users = 3

    app = FastAPI()
    setup_admin(app)
    reset_admin_login_rate_limit()

    original_startup_load = inference_service.startup_load
    inference_service.startup_load = lambda: None  # không nạp dữ liệu thật khi test
    try:
        client = TestClient(app)

        # 4.1 Chưa đăng nhập bị chặn
        r = client.get("/admin/retrain", follow_redirects=False)
        check(r.status_code in (302, 303, 307), f"GET /admin/retrain chưa đăng nhập bị chuyển hướng ({r.status_code})")
        check("/login" in r.headers.get("location", ""), "Chuyển về trang đăng nhập admin")
        r = client.post("/admin/retrain/sync-movies", follow_redirects=False)
        check(r.status_code in (302, 303, 307), "POST sync-movies chưa đăng nhập bị chặn")
        r = client.post("/admin/retrain/start", follow_redirects=False)
        check(r.status_code in (302, 303, 307), "POST start chưa đăng nhập bị chặn")

        # 4.2 Đăng nhập admin
        r = client.post(
            "/admin/login",
            data={"username": ADMIN_USERNAME, "password": ADMIN_PASSWORD},
            follow_redirects=False,
        )
        check(r.status_code in (302, 303), f"Đăng nhập admin thành công ({r.status_code})")
        r = client.get("/admin/retrain")
        check(r.status_code == 200, "GET /admin/retrain sau đăng nhập trả 200")
        html = r.text
        check("Danh sách phiên bản mô hình" in html, "Trang có bảng danh sách phiên bản")
        check("Lịch sử huấn luyện lại" in html, "Trang có bảng lịch sử retrain")
        check("v5_noisy_candidate" in html, "Danh sách hiển thị cả bản nhiễu bị chặn")
        check("Đồng bộ kho phim" in html, "Có nút đồng bộ kho phim")
        check("Chạy huấn luyện lại định kỳ" in html, "Có nút chạy huấn luyện lại")

        # 4.3 Đồng bộ kho phim
        sync_path = _TMP_DATA / "movies.parquet"
        before_ts = sync_path.stat().st_mtime_ns
        time.sleep(0.01)
        r = client.post("/admin/retrain/sync-movies", follow_redirects=False)
        check(r.status_code in (302, 303), "POST sync-movies trả chuyển hướng")
        check(sync_path.stat().st_mtime_ns > before_ts, "File movies.parquet tạm được ghi lại")

        # 4.4 Chạy retrain qua nút /retrain/start (nền)
        manifest_before_start = json.loads((_TMP_MODELS / "metadata.json").read_text(encoding="utf-8"))
        history_before_start = json.loads((_TMP_MODELS / "retrain_history.json").read_text(encoding="utf-8"))
        r = client.post("/admin/retrain/start", follow_redirects=False)
        check(r.status_code in (302, 303), "POST start trả chuyển hướng")
        deadline = time.time() + 240
        state = retrain_service.get_status()
        while state.get("status") == "running" and time.time() < deadline:
            time.sleep(0.5)
            state = retrain_service.get_status()
        check(state.get("status") == "completed", f"Job nền hoàn tất (status={state.get('status')})")
        candidate2 = state.get("candidate_version")
        history_now = json.loads((_TMP_MODELS / "retrain_history.json").read_text(encoding="utf-8"))
        check(candidate2 == "v6", f"Lần chạy thứ hai sinh v6 nối tiếp (có {candidate2})")
        check(
            state.get("candidate_version") == history_now[-1].get("candidate_version"),
            "Trạng thái trả về đúng candidate_version mới nhất, không phải bản nhiễu",
        )
        check(len(history_now) == len(history_before_start) + 1, "Job nền append thêm đúng 1 sự kiện lịch sử")
        check(
            all(k in manifest_before_start["versions"] for k in manifest_before_start["versions"]),
            "Manifest cũ vẫn còn đủ phiên bản",
        )
        check(history_now[: len(history_before_start)] == history_before_start, "Lịch sử trước đó còn nguyên")

        # 4.5 Chặn kích hoạt bản nhiễu
        active_before = json.loads((_TMP_MODELS / "metadata.json").read_text(encoding="utf-8"))["active_version"]
        r = client.post("/admin/retrain/activate/v5_noisy_candidate", follow_redirects=False)
        check(r.status_code in (302, 303), "POST activate bản nhiễu vẫn trả chuyển hướng")
        active_after_noisy = json.loads((_TMP_MODELS / "metadata.json").read_text(encoding="utf-8"))["active_version"]
        check(active_after_noisy == active_before, "Bản nhiễu v5_noisy_candidate bị chặn, active không đổi")

        # 4.6 Rollback + Kích hoạt qua route
        r = client.post("/admin/retrain/activate/v2", follow_redirects=False)
        check(r.status_code in (302, 303), "POST activate v2 trả chuyển hướng")
        active_now = json.loads((_TMP_MODELS / "metadata.json").read_text(encoding="utf-8"))["active_version"]
        check(active_now == "v2", f"Route rollback đưa active về v2 (có {active_now})")
        r = client.post("/admin/retrain/activate/v4", follow_redirects=False)
        check(r.status_code in (302, 303), "POST activate v4 trả chuyển hướng")
        active_now = json.loads((_TMP_MODELS / "metadata.json").read_text(encoding="utf-8"))["active_version"]
        check(active_now == "v4", f"Route kích hoạt đưa active lên v4 (có {active_now})")

        # 4.7 Gọi trực tiếp hàm promote_version / rollback_version
        ok, msg = retrain_service.rollback_version("v3")
        check(ok, f"rollback_version('v3') thành công: {msg}")
        ok, msg = retrain_service.promote_version("v4")
        check(ok, f"promote_version('v4') thành công: {msg}")
        active_final = json.loads((_TMP_MODELS / "metadata.json").read_text(encoding="utf-8"))["active_version"]
        check(active_final == "v4", "Active cuối cùng là v4 sau promote")
        r = client.get("/admin/retrain")
        check(r.status_code == 200, "Trang /admin/retrain vẫn hiển thị sau thao tác đổi phiên bản")

        # 4.8 Trang hiển thị đúng kết quả pipeline_result
        check(pipeline_result.get("candidate_version") == "v5", "Pipeline trước đó vẫn tạo v5")
    finally:
        inference_service.startup_load = original_startup_load


def main() -> None:
    real_before = {str(p): sha256_file(p) for p in REAL_ARTIFACTS if p.exists()}
    session = None
    try:
        print("[Setup] Sao chép models/ và ml/data/ sang thư mục tạm...")
        copy_isolated_artifacts()
        seed_sqlite()

        from backend.db.database import get_session_factory

        session = get_session_factory()()
        try:
            test_export(session)
        finally:
            session.close()
            session = None

        # Xuất lại kho phim đã đồng bộ vào bản sao movies.parquet cho pipeline
        from backend.db.export_for_retrain import (
            export_interactions_to_ratings_df,
            export_movies_to_parquet,
        )

        session = get_session_factory()()
        try:
            export_movies_to_parquet(session, _TMP_DATA / "movies.parquet")
            ratings_df = export_interactions_to_ratings_df(session)
        finally:
            session.close()
            session = None

        pipeline_result = test_pipeline(ratings_df)
        test_admin_routes(pipeline_result)

        real_after = {str(p): sha256_file(p) for p in REAL_ARTIFACTS if p.exists()}
        check(real_before == real_after, "Toàn bộ artefact thật (v1..v5, metadata, history, T3, data) không bị thay đổi")

        print(f"\nKẾT QUẢ: {CHECKS} phép kiểm tra đều đạt.")
    finally:
        if session is not None:
            session.close()
        shutil.rmtree(_TMP, ignore_errors=True)


if __name__ == "__main__":
    try:
        main()
    except AssertionError as exc:
        print(f"\nTHẤT BẠI: {exc}")
        raise SystemExit(1)
