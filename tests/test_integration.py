"""Kiểm thử các điểm nối giữa phần A (tài khoản, CSDL), B (giao diện, chat) và C (mô hình)."""

import itertools

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from ml.chat import extract_intent_rules, find_reference_movie

_names = itertools.count(1)


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def account(client):
    """Tài khoản mới 23+ tuổi, đã đồng ý lưu lịch sử."""
    name = f"nguoi_dung_{next(_names)}"
    r = client.post("/api/auth/register", json={"username": name, "password": "matkhau123"})
    assert r.status_code == 201, r.text
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    client.put("/api/me/settings", json={"birth_year": 2000, "history_consent": True}, headers=headers)
    return {"name": name, "id": r.json()["user"]["user_id"], "headers": headers}


# ---------- Tài khoản ----------
def test_settings_survive_next_login(client, account):
    library = {"ratings": {"1": 5, "2571": 4}, "favorites": [1], "preferred_genres": ["Sci-Fi"]}
    client.put(
        "/api/me/settings",
        json={"onboarding_completed": True, "library": library},
        headers=account["headers"],
    )
    r = client.post("/api/auth/login", json={"username": account["name"], "password": "matkhau123"})
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    s = client.get("/api/me/settings", headers=headers).json()
    assert s["onboarding_completed"] is True and s["birth_year"] == 2000
    assert s["library"]["ratings"] == {"1": 5, "2571": 4} and s["library"]["favorites"] == [1]


def test_settings_need_login(client):
    assert client.get("/api/me/settings").status_code == 401
    assert client.delete("/api/me/history").status_code == 401


def test_missing_jwt_secret_does_not_create_account(client, monkeypatch):
    body = {"username": "khong_co_khoa", "password": "matkhau123"}
    with monkeypatch.context() as m:
        m.setenv("JWT_SECRET_KEY", "")
        assert client.post("/api/auth/register", json=body).status_code == 503
    assert client.post("/api/auth/register", json=body).status_code == 201


# ---------- Danh tính và đề xuất ----------
def test_web_account_is_not_mistaken_for_movielens_user(client, account):
    """Mã tài khoản web (1, 2, 3...) trùng số với người dùng MovieLens 1-610."""
    assert account["id"] <= 610
    r = client.post(
        "/api/recommend", json={"user_id": account["id"], "top_k": 10}, headers=account["headers"]
    ).json()
    assert r["fallback_used"] == "popular_cold_start"  # chưa chọn gì -> phim phổ biến


def test_recommend_uses_server_side_feedback(client, account):
    h = account["headers"]
    first = client.post("/api/recommend", json={"top_k": 10}, headers=h).json()["items"][0]["movie_id"]
    client.post("/api/feedback", json={"movie_id": first, "action": "not_interested"}, headers=h)
    client.post("/api/feedback", json={"movie_id": 2571, "action": "rating", "rating": 5}, headers=h)
    res = client.post("/api/recommend", json={"top_k": 10}, headers=h).json()
    ids = [m["movie_id"] for m in res["items"]]
    assert res["fallback_used"] is None and first not in ids and 2571 not in ids
    assert all(m["poster_url"] for m in res["items"][:3])


def test_chat_ignores_spoofed_user_id(client, account):
    body = {"message": "phim hài", "use_llm": False, "user_id": account["id"]}
    assert client.post("/chat/search", json=body).status_code == 200
    rows = client.get("/me/profile", headers=account["headers"]).json()["recent_interactions"]
    assert rows == []
    client.post("/chat/search", json=body, headers=account["headers"])
    rows = client.get("/me/profile", headers=account["headers"]).json()["recent_interactions"]
    assert rows[0]["action"] == "chat_query" and rows[0]["context"]["query"] == "phim hài"


# ---------- Quyền riêng tư ----------
def test_consent_off_blocks_recording(client, account):
    h = account["headers"]
    client.put("/api/me/settings", json={"history_consent": False}, headers=h)
    assert client.post("/api/feedback", json={"movie_id": 1, "action": "click"}, headers=h).status_code == 403
    assert client.post("/api/events", json={"items": [{"movie_id": 1}]}, headers=h).status_code == 403
    client.post("/chat/search", json={"message": "phim hài", "use_llm": False}, headers=h)
    assert client.get("/me/profile", headers=h).json()["recent_interactions"] == []


def test_delete_history_only_touches_own_account(client, account):
    h = account["headers"]
    r = client.post("/api/auth/register", json={"username": "hang_xom", "password": "matkhau123"}).json()
    other = {"Authorization": f"Bearer {r['access_token']}"}
    for headers in (h, other):
        client.post("/api/feedback", json={"movie_id": 1, "action": "rating", "rating": 5}, headers=headers)
    client.put("/api/me/settings", json={"library": {"ratings": {"1": 5}}}, headers=h)
    s = client.delete("/api/me/history", headers=h).json()
    assert s["library"]["ratings"] == {} and s["birth_year"] == 2000
    mine = client.get("/me/profile", headers=h).json()
    assert mine["recent_interactions"] == [] and mine["has_profile"] is False
    assert len(client.get("/me/profile", headers=other).json()["recent_interactions"]) == 1


# ---------- Kho phim ----------
@pytest.mark.parametrize(
    "query,expected", [("the matrix", 2571), ("Matrix", 2571), ("amelie", 4973), ("toy story", 1)]
)
def test_search_finds_movie_by_natural_title(client, query, expected):
    items = client.get("/api/movies", params={"q": query}).json()["items"]
    assert items[0]["movie_id"] == expected


def test_search_by_vietnamese_genre_without_accents(client):
    r = client.get("/api/movies", params={"q": "vien tay"}).json()
    assert r["total"] > 50 and "Western" in r["items"][0]["genres"]


def test_movie_detail_hides_normalized_text(client):
    movie = client.get("/api/movies/1").json()
    assert movie["title"].startswith("Toy Story") and movie["overview"] is None
    assert client.get("/api/movies/99999999").status_code == 404


def test_similar_uses_tfidf(client):
    ids = [m["movie_id"] for m in client.get("/api/movies/2571/similar").json()["items"]]
    assert 6365 in ids and 2571 not in ids  # The Matrix Reloaded


def test_admin_changes_reach_the_site(client):
    """Admin thêm / gỡ phim trong CSDL thì web thấy ngay, không cần khởi động lại."""
    from backend.db.database import get_session_factory
    from backend.db.models import Movie

    assert client.get("/api/movies", params={"sort": "popular"}).json()["total"] > 9000
    with get_session_factory()() as db:
        db.add(Movie(movie_id=900001, title="Mai (2024)", genres="Drama|Romance", overview="Phim của Trấn Thành."))
        db.commit()
    found = client.get("/api/movies", params={"q": "mai"}).json()["items"][0]
    assert found["movie_id"] == 900001 and found["overview"] == "Phim của Trấn Thành."
    with get_session_factory()() as db:
        db.delete(db.get(Movie, 900001))
        db.commit()
    assert client.get("/api/movies/900001").status_code == 404


# ---------- Chat ----------
@pytest.mark.parametrize(
    "query,genres,mood",
    [
        ("phim hành động kịch tính cho đỡ buồn ngủ", {"Action", "Thriller"}, "kich_tinh"),
        ("phiêu lưu vũ trụ giống Star Wars không", {"Adventure", "Sci-Fi"}, None),
        ("tìm phim Avengers: Secret Wars 2027 bản mới nhất", set(), None),
        ("tối nay hơi buồn", set(), "buon_chua_lanh"),
    ],
)
def test_intent_matches_whole_words(query, genres, mood):
    intent = extract_intent_rules(query)
    assert set(intent["genres"]) == genres and intent["mood"] == mood


def test_explicit_genre_is_respected(client):
    body = {"message": "có phim chiến tranh sâu sắc giàu cảm xúc không", "use_llm": False}
    movies = client.post("/api/chat", json=body).json()["movies"]
    assert len(movies) == 5 and all("War" in m["genres"] for m in movies)


def test_under_two_hours_is_a_hard_limit(client):
    body = {"message": "phim tâm lý dưới 2 tiếng", "use_llm": False}
    assert all(m["runtime"] <= 120 for m in client.post("/api/chat", json=body).json()["movies"])


def test_chat_says_when_movie_is_not_in_catalog(client):
    body = {"message": "gợi ý phim Mai của Trấn Thành", "use_llm": False}
    res = client.post("/api/chat", json=body).json()
    assert "chưa có phim «Mai»" in res["reply"] and res["in_catalog_rate"] == 1.0


def test_reference_movie_prefers_exact_title():
    movies = [
        {"movie_id": 1, "title": "Animatrix, The (2003)", "popularity_score": 0.9},
        {"movie_id": 2, "title": "Matrix, The (1999)", "popularity_score": 0.5},
    ]
    assert find_reference_movie("The Matrix", movies)[0]["movie_id"] == 2
    assert find_reference_movie("Phim Không Có", movies) == (None, False)


# ---------- Khu quản trị ----------
ADMIN = {"username": "quan_tri", "password": "mat_khau_quan_tri"}
SYSTEM_APIS = [
    ("GET", "/api/system/models"),
    ("GET", "/api/system/models/report"),
    ("GET", "/api/system/models/verify/v4"),
    ("POST", "/api/system/models/reload"),
    ("GET", "/api/admin/session"),
]


@pytest.fixture
def visitor(client):
    """Trình duyệt sạch cookie."""
    client.cookies.clear()
    yield client
    client.cookies.clear()


def _login(client, next_url=None, **form):
    return client.post(
        "/admin/login", params={"next": next_url} if next_url else {}, data=form, follow_redirects=False
    )


@pytest.mark.parametrize("method,path", SYSTEM_APIS)
def test_system_api_needs_admin_login(visitor, account, method, path):
    assert visitor.request(method, path).status_code == 401
    # Đăng nhập tài khoản xem phim thường cũng không vào được
    assert visitor.request(method, path, headers=account["headers"]).status_code == 401
    visitor.cookies.set("session", "gia.mao.chu-ky")
    assert visitor.request(method, path).status_code == 401


def test_one_login_opens_both_admin_parts(visitor):
    assert _login(visitor, **{**ADMIN, "password": "sai"}).status_code == 400
    back = "http://localhost:5173/admin/system"
    r = _login(visitor, back, **ADMIN)
    assert r.status_code == 302 and r.headers["location"] == back
    assert visitor.get("/api/admin/session").json() == {"username": "quan_tri"}
    assert visitor.get("/api/system/models/report").status_code == 200
    page = visitor.get("/admin/movie/list")
    assert page.status_code == 200 and page.headers["cache-control"] == "no-store"
    visitor.get("/admin/logout")
    assert visitor.get("/api/admin/session").status_code == 401


@pytest.mark.parametrize(
    "url", ["https://web-la.com/admin", "http://localhost:5173.web-la.com/admin/", "//web-la.com", "javascript:1"]
)
def test_login_never_redirects_to_other_sites(visitor, url):
    assert "web-la" not in _login(visitor, url, **ADMIN).headers["location"]
    assert "javascript" not in visitor.get("/admin/login", params={"next": url}).headers.get("location", "")


def test_web_account_with_admin_role(visitor, account):
    from backend.db.database import get_session_factory
    from backend.db.models import User

    def update(**fields):
        with get_session_factory()() as db:
            user = db.get(User, account["id"])
            for key, value in fields.items():
                setattr(user, key, value)
            db.commit()

    form = {"username": account["name"], "password": "matkhau123"}
    assert _login(visitor, **form).status_code == 400  # người dùng thường
    update(role="admin")
    assert _login(visitor, **form).status_code == 302
    assert visitor.get("/api/admin/session").json()["username"] == account["name"]
    update(role="user")  # hạ quyền có hiệu lực ngay, không chờ hết phiên
    assert visitor.get("/api/admin/session").status_code == 401
    assert visitor.get("/admin/movie/list", follow_redirects=False).status_code == 302


# ---------- Lọc kho phim ----------
def _find(client, **params):
    return client.get("/api/movies", params={"limit": 100, **params}).json()


def test_filters_combine(client):
    r = _find(client, genre=["Sci-Fi", "Comedy"], from_year=1990, to_year=1999, max_runtime=100)
    assert 5 < r["total"] < 200
    for m in r["items"]:
        assert {"Sci-Fi", "Comedy"} <= set(m["genres"]) and 1990 <= m["year"] <= 1999 and m["runtime"] <= 100


def test_search_can_be_filtered(client):
    everything, horror = _find(client, q="night"), _find(client, q="night", genre="Horror")
    assert 0 < horror["total"] < everything["total"]


def test_pages_do_not_overlap_and_cover_everything(client):
    first = _find(client, genre="Western", limit=100)
    rest, seen = first["total"], []
    for offset in range(0, rest, 100):
        seen += [m["movie_id"] for m in _find(client, genre="Western", offset=offset)["items"]]
    assert len(seen) == len(set(seen)) == first["total"]


def test_sort_orders(client):
    years = [m["year"] for m in _find(client, sort="newest")["items"]]
    assert years == sorted(years, reverse=True)
    assert client.get("/api/movies", params={"sort": "bay_ba"}).status_code == 422
