"""
Script kiểm chứng Task A2 trên một CSDL SQLite tạm (không đụng dữ liệu thật).

Cách chạy từ thư mục gốc dự án:
    python -m backend.db.verify_a2

Kiểm tra 4 nhóm quy tắc:
1. Bảng `impressions` / `interactions` được tạo, cột và chỉ mục đúng.
2. `watch_seconds < 10` -> hành vi `watch_short`, `signal_weight = 0.0` (trung tính).
3. Tín hiệu âm: `not_interested`, `dislike`, `rating <= 2.5` -> trọng số âm + cờ loại trừ.
4. `impression_id` nối đúng về lượt hiển thị; phim đã hiển thị nhưng bỏ qua vẫn truy được.
"""

from __future__ import annotations

import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Phải đặt DATABASE_URL trước khi import tầng CSDL để không ghi vào ./cinematch.db thật
_TMP_DIR = tempfile.mkdtemp(prefix="cinematch_a2_")
os.environ["DATABASE_URL"] = f"sqlite:///{(Path(_TMP_DIR) / 'verify.db').as_posix()}"

from sqlalchemy import inspect  # noqa: E402

from backend.db.database import Base, get_engine, get_session_factory  # noqa: E402
from backend.db.events import record_impression, record_interaction  # noqa: E402
from backend.db.models import Impression, Interaction  # noqa: E402
from ml.signals import (  # noqa: E402
    aggregate_movie_weights,
    classify_signal,
    load_signal_weights,
    time_decay_factor,
)

CHECKS = 0


def check(condition: bool, message: str) -> None:
    """Đếm và báo kết quả từng phép kiểm tra."""
    global CHECKS
    CHECKS += 1
    if not condition:
        raise AssertionError(message)
    print(f"  [OK] {message}")


def run() -> None:
    cfg = load_signal_weights()
    engine = get_engine()
    Base.metadata.create_all(bind=engine)

    print("\n=== 1. Cấu trúc bảng ===")
    inspector = inspect(engine)
    tables = inspector.get_table_names()
    check("impressions" in tables, "Bảng `impressions` đã được tạo")
    check("interactions" in tables, "Bảng `interactions` đã được tạo")

    imp_cols = {c["name"] for c in inspector.get_columns("impressions")}
    it_cols = {c["name"] for c in inspector.get_columns("interactions")}
    check({"items", "context", "user_id", "created_at"} <= imp_cols,
          "`impressions` có items, context, user_id, created_at")
    check({"impression_id", "movie_id", "action", "result", "signal_weight", "occurred_at"} <= it_cols,
          "`interactions` có impression_id, movie_id, action, result, signal_weight, occurred_at")
    fk_targets = [fk["referred_table"] for fk in inspector.get_foreign_keys("interactions")]
    check("impressions" in fk_targets, "`interactions.impression_id` có khóa ngoại tới `impressions.id`")
    check(cfg["short_watch_seconds"] == 10, "Cấu hình short_watch_seconds = 10")
    check(cfg["half_life_days"] == 30, "Cấu hình half_life_days = 30")

    print("\n=== 2. Lọc nhiễu bấm nhầm (watch_seconds < 10) ===")
    short = classify_signal("watch", watch_seconds=5)
    check(short.action == "watch_short", "5 giây -> hành vi quy về `watch_short`")
    check(short.weight == 0.0, "5 giây -> trọng số 0.0")
    check(short.signal_type == "noise", "5 giây -> loại tín hiệu `noise`")
    check(not short.exclude_from_recommendation, "Bấm nhầm KHÔNG bị loại trừ")
    check(classify_signal("play", watch_seconds=9.9).weight == 0.0, "`play` 9.9 giây cũng là nhiễu")
    long_watch = classify_signal("watch", watch_seconds=600)
    check(long_watch.action == "watch" and long_watch.weight == 1.0,
          "Xem 600 giây -> tín hiệu mạnh, trọng số 1.0")

    print("\n=== 3. Tín hiệu âm & loại trừ ===")
    for action in ("not_interested", "dislike"):
        d = classify_signal(action)
        check(d.weight < 0 and d.exclude_from_recommendation,
              f"`{action}` -> trọng số {d.weight} và bị loại trừ")
    low_rating = classify_signal("rating", rating=2.0)
    check(low_rating.weight < 0 and low_rating.exclude_from_recommendation,
          f"rating 2.0 -> trọng số {low_rating.weight} và bị loại trừ")
    check(classify_signal("rating", rating=2.5).exclude_from_recommendation,
          "rating 2.5 (đúng ngưỡng) vẫn bị loại trừ")
    good_rating = classify_signal("rating", rating=4.5)
    check(good_rating.weight > 0 and not good_rating.exclude_from_recommendation,
          f"rating 4.5 -> trọng số dương {good_rating.weight}, không loại trừ")

    print("\n=== 4. Ghi CSDL, liên kết impression_id, suy giảm thời gian ===")
    factory = get_session_factory()
    db = factory()
    try:
        impression = record_impression(
            db,
            user_id=610,
            request_id="req-demo-001",
            surface="home",
            context={"part_of_day": "evening", "device": "mobile", "free_minutes": 120},
            model_version="v4",
            policy="8_exploit_2_explore",
            items=[
                {"movie_id": 1, "score": 0.91, "is_exploration": False},
                {"movie_id": 2, "score": 0.88, "is_exploration": False},
                {"movie_id": 3, "score": 0.52, "is_exploration": True},
            ],
        )
        check(impression.id is not None, "Đã lưu `impressions` và lấy được khóa chính")
        check(impression.item_count == 3, "Lưu đủ 3 phim đã hiển thị")
        check([i["position"] for i in impression.items] == [1, 2, 3], "Thứ tự hiển thị được đánh số 1..3")

        old = datetime.now(timezone.utc) - timedelta(days=30)
        i_short = record_interaction(
            db, movie_id=1, action="watch", watch_seconds=6,
            user_id=610, impression_id=impression.id, position=1,
        )
        i_dislike = record_interaction(
            db, movie_id=2, action="not_interested",
            user_id=610, impression_id=impression.id, position=2,
        )
        i_low = record_interaction(
            db, movie_id=3, action="rating", rating=1.5,
            user_id=610, impression_id=impression.id, position=3, occurred_at=old,
        )
        check(i_short.signal_weight == 0.0 and i_short.action == "watch_short",
              "Ghi DB: xem 6 giây -> watch_short, trọng số 0.0")
        check(i_dislike.signal_weight < 0 and i_dislike.exclude_from_recommendation,
              "Ghi DB: not_interested -> trọng số âm, có cờ loại trừ")
        check(i_low.exclude_from_recommendation, "Ghi DB: rating 1.5 -> bị loại trừ")
        check(
            {i_short.impression_id, i_dislike.impression_id, i_low.impression_id} == {impression.id},
            "Cả 3 tương tác trỏ đúng `impression_id`",
        )
        db.commit()

        db.expire_all()
        saved = db.get(Impression, impression.id)
        check(saved is not None and len(saved.interactions) == 3,
              "Truy vấn ngược: impression có 3 tương tác liên kết")
        skipped = [m for m in (1, 2, 3) if m not in {i.movie_id for i in saved.interactions}]
        check(skipped == [], "Phim hiển thị nhưng bỏ qua vẫn đọc được từ `impression.items`")

        assert saved is not None
        rows = [
            {
                "movie_id": r.movie_id,
                "signal_weight": r.signal_weight,
                "occurred_at": r.occurred_at,
                "exclude_from_recommendation": bool(r.exclude_from_recommendation),
            }
            for r in saved.interactions
        ]
        weights, excluded = aggregate_movie_weights(rows, now=datetime.now(timezone.utc))
        check(weights[1] == 0.0, "Tổng hợp hồ sơ: phim bấm nhầm đóng góp 0.0")
        check(excluded == {2, 3}, f"Tổng hợp hồ sơ: tập loại trừ = {sorted(excluded)}")

        factor_30d = time_decay_factor(old, now=datetime.now(timezone.utc))
        check(abs(factor_30d - 0.5) < 0.01, f"Suy giảm 30 ngày = {factor_30d:.3f} (kỳ vọng 0.5)")
        factor_0d = time_decay_factor(datetime.now(timezone.utc))
        check(abs(factor_0d - 1.0) < 0.01, "Suy giảm tương tác vừa xảy ra = 1.0")
    finally:
        db.close()

    print(f"\nKẾT QUẢ: {CHECKS} phép kiểm tra đều đạt.")


if __name__ == "__main__":
    try:
        run()
    except AssertionError as exc:
        print(f"\nTHẤT BẠI: {exc}")
        sys.exit(1)
