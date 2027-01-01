"""Mỗi test giữ một lỗi luồng đã sửa không quay lại (rà soát toàn dự án)."""

import itertools

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from backend.db.database import get_session_factory
from backend.db.models import Impression, Interaction, Movie, User
from backend.db.user_settings import UserSettings
from backend.main import app

_names = itertools.count(1)
ADMIN = {"username": "quan_tri", "password": "mat_khau_quan_tri"}
MATRIX = 2571


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _register(client):
    name = f"sua_loi_{next(_names)}"
    r = client.post("/api/auth/register", json={"username": name, "password": "matkhau123"}).json()
    headers = {"Authorization": f"Bearer {r['access_token']}"}
    client.put("/api/me/settings", json={"birth_year": 2000, "history_consent": True}, headers=headers)
    return r["user"]["user_id"], headers


@pytest.fixture
def account(client):
    return _register(client)


@pytest.fixture
def admin(client):
    client.cookies.clear()
    client.post("/admin/login", data=ADMIN, follow_redirects=False)
    yield client
    client.cookies.clear()


def _send(client, headers, action, movie_id=MATRIX, **extra):
    body = {"movie_id": movie_id, "action": action, **extra}
    assert client.post("/api/feedback", json=body, headers=headers).status_code == 201


def _weights(client, headers):
    profile = client.get("/me/profile", headers=headers).json()
    return {m["movie_id"]: m["weight"] for m in profile["top_influential_movies"]}


def _rating_map(user_id):
    from backend.api.recommend import _db_rating_map

    return _db_rating_map(user_id, None)


# ---------- 1. Xoá tài khoản ----------
def test_new_account_gets_nothing_from_a_deleted_one(admin):
    old_id, old_headers = _register(admin)
    _send(admin, old_headers, "like")
    admin.post("/api/events", json={"items": [{"movie_id": 1}]}, headers=old_headers)

    r = admin.delete("/admin/user/delete", params={"pks": str(old_id)})
    assert r.status_code == 200, r.text
    with get_session_factory()() as db:
        assert db.get(User, old_id) is None
        for column in (Interaction.user_id, Impression.user_id, UserSettings.user_id):
            assert db.scalar(select(func.count()).where(column == old_id)) == 0


def test_token_of_deleted_account_does_not_open_account_with_same_id(client, account):
    from backend.auth.security import create_access_token

    user_id, headers = account
    assert client.get("/api/auth/me", headers=headers).status_code == 200
    with get_session_factory()() as db:
        created = int(db.get(User, user_id).created_at.timestamp())
    old = create_access_token({"user_id": user_id, "iat": created - 86400})
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {old}"}).status_code == 401


def test_new_account_skips_ids_with_leftover_data(client):
    """CSDL dùng từ trước khi sửa lỗi có thể còn dữ liệu của tài khoản đã xoá."""
    with get_session_factory()() as db:
        leftover = (db.scalar(select(func.max(User.user_id))) or 0) + 1
        row = Interaction(user_id=leftover, movie_id=1, action="like", signal_weight=1.5, signal_type="strong")
        db.add(row)
        db.commit()
        new_id, _ = _register(client)
        db.delete(row)
        db.commit()
    assert new_id == leftover + 1


# ---------- 2, 9. Huấn luyện lại ----------
def test_web_users_are_kept_apart_from_movielens_users(tmp_path, monkeypatch):
    import ml.retrain_pipeline as rp

    base = pd.DataFrame({"user_id": [1, 2], "movie_id": [10, 10], "rating": [5.0, 5.0], "timestamp": [1, 1]})
    for name in ("T1", "T2", "T3"):
        base.to_parquet(tmp_path / f"ratings_{name}.parquet")
    pd.DataFrame({"movie_id": [10, 11]}).to_parquet(tmp_path / "movies.parquet")

    class Stop(Exception):
        pass

    def capture(train_df):
        raise Stop(train_df)

    monkeypatch.setattr(rp, "_split_internal_train_for_ranker", capture)
    web = pd.DataFrame({"userId": [1], "movieId": [10], "rating": [1.0], "timestamp": [2]})
    with pytest.raises(Stop) as stop:
        rp.run_retrain_pipeline(
            interactions_df=web, data_dir=tmp_path, models_dir=tmp_path, min_interactions=1, min_unique_users=1
        )
    train = stop.value.args[0]
    assert train[train.user_id == 1].rating.tolist() == [5.0]  # điểm MovieLens còn nguyên
    assert train[train.rating == 1.0].user_id.tolist() == [rp.WEB_USER_ID_OFFSET + 1]


def test_retrain_button_counts_what_the_pipeline_uses(client, account):
    from backend.services.retrain_service import _read_interaction_rows

    _, headers = account
    before = _read_interaction_rows()["trainable_interactions"]
    for action in ("click", "detail_view", "like"):  # ba hành vi, một phim
        _send(client, headers, action)
    client.post("/api/feedback", json={"movie_id": 1, "action": "like", "session_key": "khach"})
    assert _read_interaction_rows()["trainable_interactions"] == before + 1


# ---------- 3, 4, 5. Đổi ý ----------
def test_removing_from_list_cancels_the_add(client, account):
    user_id, headers = account
    _send(client, headers, "add_to_list")
    assert MATRIX in _weights(client, headers) and _rating_map(user_id) == {MATRIX: 4.0}
    _send(client, headers, "remove_from_list")
    assert MATRIX not in _weights(client, headers) and _rating_map(user_id) == {}
    _send(client, headers, "add_to_list")
    assert _weights(client, headers)[MATRIX] == pytest.approx(0.8, abs=0.01)


def test_hiding_a_liked_movie_drops_the_implied_score(client, account):
    user_id, headers = account
    _send(client, headers, "add_to_list")
    _send(client, headers, "complete")
    _send(client, headers, "not_interested")
    assert _rating_map(user_id) == {}


def test_only_the_latest_stars_count(client, account):
    user_id, headers = account
    _send(client, headers, "rating", rating=5)
    _send(client, headers, "rating", rating=1)
    assert _weights(client, headers)[MATRIX] == pytest.approx(-1.0, abs=0.01)
    _send(client, headers, "play")
    assert _rating_map(user_id) == {MATRIX: 1.0}


# ---------- 6. Giới hạn câu hỏi ----------
def test_each_guest_has_their_own_chat_limit():
    from starlette.requests import Request

    from backend.api.chat import ChatRequest, _rate_key

    def key(ip, **body):
        request = Request({"type": "http", "client": (ip, 1), "headers": []})
        return _rate_key(ChatRequest(message="phim hài", **body), request)

    assert key("10.0.0.1") != key("10.0.0.2")
    assert key("10.0.0.1", session_key="a") == key("10.0.0.1", session_key="b")  # đổi khoá không thêm lượt
    assert key("10.0.0.1", user_id=5) == key("10.0.0.2", user_id=5)


# ---------- 7, 10. Phim quản trị viên thêm ----------
def test_admin_movie_reaches_every_part_of_the_site(client, account):
    from backend.services.inference_service import inference_service

    _, headers = account
    assert client.get("/api/movies/new").json() == {"total": 0, "items": []}
    movie = dict(
        genres="Comedy", poster_path="https://anh.vn/p.jpg", trailer_id="dQw4w9WgXcQ", is_custom=True
    )
    with get_session_factory()() as db:
        db.add(Movie(movie_id=900002, title="Phim Mới (2026)", **movie))
        db.add(Movie(movie_id=900003, title="Phim 18 (2026)", adult=True, **movie))
        db.commit()
    try:
        item = client.get("/api/movies/new").json()["items"]
        assert [m["movie_id"] for m in item] == [900002]  # khách không thấy phim người lớn
        assert item[0]["trailer_id"] == "dQw4w9WgXcQ"
        assert client.get("/api/movies/new", headers=headers).json()["total"] == 2

        inference_service.reload_movie_catalog()
        assert inference_service.movie_meta[900002]["poster_url"] == "https://anh.vn/p.jpg"

        _send(client, headers, "like", movie_id=900002)
        profile = client.get("/me/profile", headers=headers).json()
        assert profile["top_influential_movies"][0]["title"] == "Phim Mới (2026)"
        assert [g["genre"] for g in profile["genre_affinities"]] == ["Comedy"]
    finally:
        with get_session_factory()() as db:
            for movie_id in (900002, 900003):
                db.delete(db.get(Movie, movie_id))
            db.commit()
        inference_service.reload_movie_catalog()


def test_catalog_without_database_has_empty_web_only_fields():
    from backend.services.catalog_service import _parquet_rows, _record

    record = _record(next(iter(_parquet_rows())))
    assert record["trailer_id"] is None and record["added_at"] is None


# ---------- 8. Tài khoản quản trị trong .env ----------
def test_env_admin_opens_account_page(admin):
    assert admin.get("/admin/account", follow_redirects=False).status_code == 200


def test_env_admin_without_database_row_can_still_enter(client, monkeypatch):
    client.cookies.clear()
    monkeypatch.setenv("ADMIN_USERNAME", "goc_khac")
    form = {**ADMIN, "username": "goc_khac"}
    assert client.post("/admin/login", data=form, follow_redirects=False).status_code == 302
    assert client.get("/admin/movie/list", follow_redirects=False).status_code == 200
    client.cookies.clear()
