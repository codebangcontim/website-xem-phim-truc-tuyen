"""
Bộ kiểm thử đơn vị & tích hợp cho toàn bộ công việc Thành viên B (B3, B4, B5, B6, B8).
Chạy: .venv\\Scripts\\python.exe -m pytest tests/test_member_b.py -v
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend.main import app
from ml.chat import (
    ChatRateLimiter,
    CineMatchChatEngine,
    extract_intent_rules,
    validate_and_merge_chat_items,
)
from ml.context_rules import (
    cold_start_recommend,
    filter as context_filter,
    is_adult_allowed,
)
from ml.explain import explain
from ml.exploration import select_with_exploration


SAMPLE_MOVIES = [
    {"movie_id": 1, "title": "Toy Story (1995)", "genres": ["Animation", "Children", "Comedy"], "runtime": 81, "adult": False, "bayesian_rating": 4.1, "popularity_score": 0.8},
    {"movie_id": 2, "title": "The Matrix (1999)", "genres": ["Action", "Sci-Fi", "Thriller"], "runtime": 136, "adult": False, "bayesian_rating": 4.3, "popularity_score": 0.9},
    {"movie_id": 3, "title": "Adult Only Film (2001)", "genres": ["Drama", "Comedy"], "runtime": 95, "adult": True, "bayesian_rating": 4.5, "popularity_score": 0.5},
    {"movie_id": 4, "title": "Amélie (2001)", "genres": ["Comedy", "Romance"], "runtime": 122, "adult": False, "bayesian_rating": 4.2, "popularity_score": 0.6},
    {"movie_id": 5, "title": "The Conjuring (2013)", "genres": ["Horror", "Mystery", "Thriller"], "runtime": 112, "adult": False, "bayesian_rating": 3.8, "popularity_score": 0.55},
    {"movie_id": 6, "title": "Short Comedy (2018)", "genres": ["Comedy"], "runtime": 88, "adult": False, "bayesian_rating": 3.9, "popularity_score": 0.3},
    {"movie_id": 7, "title": "Planet Earth Doc (2016)", "genres": ["Documentary"], "runtime": 90, "adult": False, "bayesian_rating": 4.4, "popularity_score": 0.2},
    {"movie_id": 8, "title": "Inception (2010)", "genres": ["Action", "Sci-Fi", "Mystery"], "runtime": 148, "adult": False, "bayesian_rating": 4.3, "popularity_score": 0.85},
]


def test_b4_hard_safety_filter_never_relaxed():
    minor_user = {"birth_year": 2012, "seen_movie_ids": [1], "disliked_movie_ids": [2]}
    assert is_adult_allowed(minor_user, current_year=2026) is False

    res = context_filter(
        user=minor_user,
        movies=SAMPLE_MOVIES,
        context={"mood": "vui", "free_minutes": 95},
        min_results=5,
    )
    res_ids = {m["movie_id"] for m in res}
    assert 1 not in res_ids  # seen
    assert 2 not in res_ids  # disliked
    assert 3 not in res_ids  # adult blocked for minor


def test_b4_context_mood_duration_and_excluded_genre():
    adult_user = {"birth_year": 1998, "seen_movie_ids": [], "disliked_movie_ids": []}
    assert is_adult_allowed(adult_user, current_year=2026) is True

    res = context_filter(
        user=adult_user,
        movies=SAMPLE_MOVIES,
        context={"preferred_genres": ["Mystery", "Thriller"], "excluded_genres": ["Horror"], "free_minutes": 150},
        min_results=1,
    )
    res_ids = {m["movie_id"] for m in res}
    assert 5 not in res_ids  # Horror excluded
    assert 2 in res_ids or 8 in res_ids


def test_b3_cold_start_selected_vs_skipped():
    # Người dùng chọn phim Sci-Fi lúc onboarding
    res_selected = cold_start_recommend(
        SAMPLE_MOVIES,
        selected_movie_ids=[2],
        selected_genres=["Sci-Fi"],
        user={"allow_adult": False},
        k=3,
    )
    assert res_selected[0]["movie_id"] == 8  # Inception cùng nhóm Sci-Fi/Action
    assert all(m["movie_id"] != 2 for m in res_selected)
    assert all(not m["adult"] for m in res_selected)

    # Người dùng bỏ qua bước chọn phim -> trả phim phổ biến an toàn
    res_skipped = cold_start_recommend(SAMPLE_MOVIES, selected_movie_ids=[], selected_genres=[], user={"allow_adult": False}, k=3)
    assert len(res_skipped) == 3
    assert all(not m["adult"] for m in res_skipped)


def test_b5_explain_verifiable_reasons():
    user = {
        "preferred_genres": ["Sci-Fi", "Action"],
        "liked_movies": [{"movie_id": 2, "title": "The Matrix (1999)", "genres": ["Action", "Sci-Fi"]}],
    }
    movie = SAMPLE_MOVIES[7]  # Inception
    reason_content = explain(user, movie, {"content_score": 0.85, "collab_score": 0.2})
    assert "The Matrix (1999)" in reason_content

    reason_genre = explain(user, movie, {"genre_match": 0.7, "content_score": -0.1})
    assert "Khoa học viễn tưởng" in reason_genre or "Hành động" in reason_genre

    reason_duration = explain(
        user,
        SAMPLE_MOVIES[5],
        {"duration_match": 0.9},
        context={"free_minutes": 95},
    )
    assert "88 phút" in reason_duration

    reason_explore = explain(user, SAMPLE_MOVIES[6], {}, is_exploration=True, exploration_type="diverse_genre")
    assert "Khám phá" in reason_explore and "Tài liệu" in reason_explore


def test_b6_exploration_8_plus_2():
    ranked_ids = list(range(1, 26))
    genres_map = {i: {"Action", "Sci-Fi"} for i in range(1, 15)}
    genres_map[12] = {"Documentary"}  # diverse genre inside window
    for i in range(15, 26):
        genres_map[i] = {"Comedy"}
    good_pool = [20, 21, 22, 23, 24, 25]

    selected = select_with_exploration(
        ranked_ids,
        movie_genres_map=genres_map,
        seen_ids={1},
        good_catalog_pool=good_pool,
        k=10,
        explore_slots=2,
        seed=42,
    )
    assert len(selected) == 10
    mids = [x["movie_id"] for x in selected]
    assert len(set(mids)) == 10  # no duplicates
    assert 1 not in mids  # respects seen_ids
    explore_items = [x for x in selected if x["is_exploration"]]
    assert len(explore_items) == 2
    assert any(x["movie_id"] == 12 and x["exploration_type"] == "diverse_genre" for x in explore_items)
    assert any(x["movie_id"] in good_pool and x["exploration_type"] == "serendipity_quality" for x in explore_items)


def test_b8_chat_intent_and_hard_hallucination_block():
    intent = extract_intent_rules("phim hài nhẹ nhàng khoảng 1 tiếng rưỡi không phải kinh dị giống Amélie")
    assert "Comedy" in intent["genres"]
    assert "Horror" in intent["excluded_genres"]
    assert intent["free_minutes"] == 90.0
    assert intent["reference_movie"] == "Amélie"

    # Mô phỏng LLM bịa thêm movie_id=999999 không nằm trong kho
    fake_llm_response = {
        "reply": "Gợi ý cho bạn:",
        "items": [
            {"movie_id": 6, "description": "Phim hài ngắn dễ xem."},
            {"movie_id": 999999, "description": "Phim bịa ngoài kho!"},
        ],
    }
    reply, cards, rejected = validate_and_merge_chat_items(fake_llm_response, [SAMPLE_MOVIES[5], SAMPLE_MOVIES[3]])
    assert rejected == [999999]
    assert {c["movie_id"] for c in cards} == {6, 4}
    assert all(c["in_catalog_verified"] for c in cards)
    assert reply == "Gợi ý cho bạn:"


def test_b8_chat_rate_limit_and_fallback():
    limiter = ChatRateLimiter(max_per_minute=2)
    engine = CineMatchChatEngine(catalog_movies=SAMPLE_MOVIES, rate_limiter=limiter)
    r1 = engine.ask("phim hài khoảng 90 phút", user={"user_id": 99, "allow_adult": False}, top_n=3, use_llm=False)
    r2 = engine.ask("phim tài liệu", user={"user_id": 99, "allow_adult": False}, top_n=3, use_llm=False)
    r3 = engine.ask("phim hành động", user={"user_id": 99, "allow_adult": False}, top_n=3, use_llm=False)
    assert r1["ok"] is True and len(r1["movies"]) > 0
    assert r2["ok"] is True
    assert r3["ok"] is False and r3["fallback_used"] == "rate_limited"


def test_fastapi_recommend_and_chat_endpoints():
    with TestClient(app) as client:
        # 1. Verify 1-star rating is NOT treated as liked movie in explanation
        rec_resp = client.post(
            "/api/recommend",
            json={
                "user_ratings": {"1": 5.0, "2": 1.0},
                "disliked_movie_ids": [2],
                "preferred_genres": ["Animation"],
                "top_k": 10,
                "enable_exploration": True,
            },
        )
        assert rec_resp.status_code == 200
        rec_data = rec_resp.json()
        assert len(rec_data["items"]) == 10
        assert sum(1 for it in rec_data["items"] if it["is_exploration"]) == 2
        for it in rec_data["items"]:
            assert "Jumanji" not in it["reason"]  # movie_id=2 rated 1.0 must NOT be cited as liked!

        # 2. Verify POST /api/chat returns 100% in-catalog movies
        chat_resp = client.post(
            "/api/chat",
            json={
                "message": "phim hài nhẹ nhàng khoảng 90 phút",
                "user_ratings": {"1": 5.0},
                "allow_adult": False,
                "top_n": 5,
                "use_llm": False,
            },
        )
        assert chat_resp.status_code == 200
        chat_data = chat_resp.json()
        assert chat_data["ok"] is True
        assert len(chat_data["movies"]) == 5
        assert chat_data["in_catalog_rate"] == 1.0
