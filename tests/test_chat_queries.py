"""Kiểm thử các loại câu hỏi của Chat AI: năm phát hành, đạo diễn / diễn viên, ngoài chủ đề, phim ngoài kho."""

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from ml import chat as chat_module
from ml.chat import ChatRateLimiter, CineMatchChatEngine, extract_intent_rules
from ml.chat_query import extract_years


def _movie(mid, title, director="", cast="", genres=("Drama",), **extra):
    return {"movie_id": mid, "title": title, "director": director, "cast": cast, "genres": list(genres),
            "runtime": 120.0, "adult": False, "popularity_score": 0.5, "bayesian_rating": 4.0, **extra}


MOVIES = [
    _movie(1, "Inception (2010)", "Christopher Nolan", "leonardo dicaprio tom hardy", ("Action", "Sci-Fi"), year=2010),
    _movie(2, "Dark Knight, The (2008)", "Christopher Nolan", "christian bale heath ledger", ("Action",), year=2008),
    _movie(3, "Parasite (1982)", "Charles Band", "robert glaudini", ("Horror",), year=1982),
    _movie(4, "Okja (2017)", "Bong Joon-ho", "tilda swinton", ("Adventure",), year=2017),
    _movie(5, "Toy Story (1995)", "John Lasseter", "tom hanks tim allen", ("Animation", "Comedy")),
    _movie(6, "Look of Silence, The (2014)", "Joshua Oppenheimer", "", ("Documentary",), year=2014),
    _movie(7, "Titanic (1997)", "James Cameron", "leonardo dicaprio kate winslet", ("Romance",), year=1997),
    _movie(8, "Titanic (1953)", "Jean Negulesco", "clifton webb", ("Drama",), year=1953, popularity_score=0.1),
]


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def _no_limit(monkeypatch):
    from backend.api import chat as chat_api

    monkeypatch.setattr(chat_api, "_rate_limiter", ChatRateLimiter(max_per_minute=1000))


def ask(client, message, **body):
    return client.post("/api/chat", json={"message": message, "use_llm": False, **body}).json()


def engine_ask(message, **kw):
    engine = CineMatchChatEngine(catalog_movies=MOVIES, rate_limiter=ChatRateLimiter(max_per_minute=1000))
    return engine.ask(message, user={"allow_adult": False}, use_llm=kw.pop("use_llm", False), **kw)


def ids(result):
    return [m["movie_id"] for m in result["movies"]]


# ---------- 1. Năm phát hành ----------
@pytest.mark.parametrize(
    "text,expected",
    [
        ("phim hành động sau năm 2010", (2011, None)),
        ("phim sau nam 2010", (2011, None)),
        ("phim trước 1960", (None, 1959)),
        ("phim từ năm 2000 đến 2005", (2000, 2005)),
        ("phim 2000-2005", (2000, 2005)),
        ("phim hài những năm 90", (1990, 1999)),
        ("phim thập niên 1980", (1980, 1989)),
        ("phim từ 2015 trở lại đây", (2015, None)),
        ("phim từ 1970 trở về trước", (None, 1970)),
        ("phim năm 2014", (2014, 2014)),
        ("phim dài 120 phút", (None, None)),
    ],
)
def test_years(text, expected):
    assert extract_years(text) == expected


def test_year_in_title_is_not_a_year_filter():
    intent = extract_intent_rules("giống 2001: A Space Odyssey", catalog_movies=MOVIES)
    assert (intent["year_from"], intent["year_to"]) == (None, None)


def test_year_is_a_hard_limit(client):
    movies = ask(client, "phim hành động sau năm 2010")["movies"]
    assert len(movies) == 5 and all(m["year"] > 2010 and "Action" in m["genres"] for m in movies)


def test_says_when_no_movie_from_that_year(client):
    assert "chưa có phim năm 2090" in ask(client, "phim năm 2090")["reply"]


# ---------- 2. Đạo diễn, diễn viên ----------
@pytest.mark.parametrize("text", ["phim của đạo diễn Christopher Nolan", "phim của Nolan", "đạo diễn nolan", "phim Christopher Nolan"])
def test_director(text):
    assert sorted(ids(engine_ask(text))) == [1, 2]


def test_director_on_real_catalog(client):
    for text in ("phim của đạo diễn Christopher Nolan", "phim Nolan", "phim của nolan"):
        movies = ask(client, text)["movies"]
        assert len(movies) == 5 and all("Nolan" in m["director"] for m in movies)
    assert all("cast" not in m and "requested" not in m for m in movies)


def test_actor_does_not_pad_with_other_movies():
    assert ids(engine_ask("phim tom hanks đóng")) == [5]
    assert sorted(ids(engine_ask("phim có Leonardo DiCaprio"))) == [1, 7]


def test_unmet_genre_is_said_out_loud():
    res = engine_ask("phim hoạt hình của Nolan")
    assert sorted(ids(res)) == [1, 2] and "chưa có phim thể loại hoạt hình" in res["reply"]


def test_unknown_person_is_not_cut_to_a_known_name(client):
    res = ask(client, "phim của đạo diễn Victor Vũ")
    assert res["intent"]["people"] == [] and "chưa có phim của «Victor Vũ»" in res["reply"]


def test_common_words_are_not_people(client):
    for text in ("phim của đạo diễn nổi tiếng", "phim có diễn viên đẹp", "phim hay của năm 2010"):
        intent = ask(client, text)["intent"]
        assert intent["people"] == [] and intent["unknown_person"] is None


# ---------- 3. Câu ngoài chủ đề ----------
@pytest.mark.parametrize("text", ["thời tiết hôm nay thế nào", "xem thời tiết", "thoi tiet hom nay", "xin chào", "viết code python"])
def test_off_topic_returns_no_movies(client, text):
    res = ask(client, text)
    assert res["ok"] and res["movies"] == [] and "tìm phim" in res["reply"]


@pytest.mark.parametrize("text", ["gợi ý cho mình đi", "buồn quá", "mình rảnh 90 phút", "phim về bóng đá", "inception"])
def test_movie_requests_are_not_off_topic(client, text):
    assert len(ask(client, text)["movies"]) == 5


# ---------- 4. Phim ngoài kho ----------
@pytest.mark.parametrize(
    "text,title",
    [
        ("Mai của Trấn Thành", "Mai"),
        ("phim giống Mai của Trấn Thành", "Mai"),
        ("muốn xem Oppenheimer", "Oppenheimer"),
        ("Oppenheimer", "Oppenheimer"),
        ("có Squid Game không", "Squid Game"),
        ("Lật Mặt 7", "Lật Mặt 7"),
    ],
)
def test_says_when_title_is_missing(client, text, title):
    assert f"chưa có phim «{title}»" in ask(client, text)["reply"]


def test_same_title_by_someone_else_is_not_accepted():
    res = engine_ask("phim Parasite của Bong Joon-ho")
    assert "chưa có phim «Parasite»" in res["reply"] and 3 not in ids(res)


def test_requested_movie_comes_first():
    assert ids(engine_ask("muốn xem Inception"))[0] == 1
    assert 1 not in ids(engine_ask("phim giống Inception"))
    assert ids(engine_ask("phim Titanic 1953"))[0] == 8
    assert ids(engine_ask("phim Titanic"))[0] == 7


def test_capitalized_genre_is_not_a_title(client):
    res = ask(client, "Phim Hành Động Mỹ")
    assert res["intent"]["reference_movie"] is None and res["intent"]["genres"] == ["Action"]


# ---------- Nhánh LLM (giả lập, không gọi ra ngoài) ----------
def test_llm_adds_year_and_people_but_cannot_invent_them(monkeypatch):
    answers = iter([
        ({"genres": [], "year_from": 2009, "year_to": "x", "people": ["Christopher Nolan", "Người Bịa"]}, None),
        ({"reply": "Mời bạn xem.", "items": []}, None),
    ])
    monkeypatch.setattr(chat_module, "_call_external_llm_json", lambda *a, **k: next(answers))
    res = engine_ask("phim của người làm ra Tenet", use_llm=True)
    assert [p["name"] for p in res["intent"]["people"]] == ["Christopher Nolan"]
    assert res["intent"]["year_from"] == 2009 and ids(res) == [1]


def test_off_topic_does_not_call_llm(monkeypatch):
    monkeypatch.setattr(chat_module, "_call_external_llm_json", lambda *a, **k: pytest.fail("không được gọi LLM"))
    assert engine_ask("thời tiết hôm nay", use_llm=True)["movies"] == []


def test_llm_reply_still_says_movie_is_missing(monkeypatch):
    monkeypatch.setattr(chat_module, "_call_external_llm_json", lambda *a, **k: ({"reply": "Mời bạn xem."}, None))
    assert engine_ask("phim Mai của Trấn Thành", use_llm=True)["reply"] == "Kho CineMatch chưa có phim «Mai». Mời bạn xem."


@pytest.mark.parametrize("provider,name", [("gemini", "GEMINI_API_KEY"), ("openai", "OPENAI_API_KEY")])
@pytest.mark.parametrize("failure", ["http", "connection"])
def test_api_key_never_leaks_into_the_answer(monkeypatch, provider, name, failure):
    import requests

    secret, urls = "khoa-gia-de-kiem-thu", []
    monkeypatch.setenv("LLM_PROVIDER", provider)
    for key in ("GEMINI_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.setenv(key, secret if key == name else "")

    def fake_post(url, headers=None, **_):
        urls.append(url)
        assert secret in str(headers)
        if failure == "connection":
            raise requests.ConnectionError(f"không nối được {url} {headers}")
        response = requests.Response()
        response.status_code, response.url, response.reason = 429, url, f"Too Many {secret}"
        return response

    monkeypatch.setattr(chat_module.requests, "post", fake_post)
    res = engine_ask("phim hành động", use_llm=True)
    assert urls and all(secret not in u for u in urls)
    assert secret not in str(res) and res["fallback_used"].startswith("Lỗi gọi API LLM") and res["movies"]


def test_slow_llm_is_not_called_twice(monkeypatch):
    calls = []

    def slow(*_, **__):
        calls.append(1)
        raise chat_module.requests.ReadTimeout("chậm")

    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "khoa-gia")
    monkeypatch.setattr(chat_module.requests, "post", slow)
    res = engine_ask("phim hành động", use_llm=True)
    assert len(calls) == 1 and res["movies"] and res["fallback_used"] == chat_module.LLM_TIMEOUT_VI


def test_llm_is_told_it_only_sees_a_few_movies(monkeypatch):
    prompts = []

    def fake(prompt, **_):
        prompts.append(prompt)
        return ({} if len(prompts) == 1 else {"reply": "Mời bạn xem."}), None

    monkeypatch.setattr(chat_module, "_call_external_llm_json", fake)
    engine_ask("phim Mai của Trấn Thành", use_llm=True)
    assert "TUYỆT ĐỐI không nói kho có hay không có" in prompts[1]
    assert "đừng nhắc lại: Kho CineMatch chưa có phim «Mai»" in prompts[1]
    assert '"year": 2010' in prompts[1] and '"director": "Christopher Nolan"' in prompts[1]
