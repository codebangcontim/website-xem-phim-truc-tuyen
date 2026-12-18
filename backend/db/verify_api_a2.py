"""
Kiểm chứng hai API `POST /api/events` và `POST /api/feedback` (Task A2).

Script dùng một CSDL SQLite tạm, KHÔNG ghi vào CSDL thật trong `.env`.

Cách chạy từ thư mục gốc dự án:
    ./.venv/Scripts/python.exe -m backend.db.verify_api_a2
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

# Phải đặt DATABASE_URL trước khi import app để API dùng CSDL tạm
_TMP_DIR = tempfile.mkdtemp(prefix="cinematch_api_a2_")
os.environ["DATABASE_URL"] = f"sqlite:///{(Path(_TMP_DIR) / 'api_verify.db').as_posix()}"

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from backend.api.events import router as events_router  # noqa: E402
from backend.db.database import Base, get_engine  # noqa: E402

# Chỉ dựng app tối thiểu chứa router sự kiện: `backend.main` cần nạp numpy/pandas/lightgbm
# của tầng mô hình, không liên quan tới phần ghi CSDL đang kiểm tra ở đây.
app = FastAPI()
app.include_router(events_router)

CHECKS = 0


def check(condition: bool, message: str) -> None:
    """Đếm và báo kết quả từng phép kiểm tra."""
    global CHECKS
    CHECKS += 1
    if not condition:
        raise AssertionError(message)
    print(f"  [OK] {message}")


def run() -> None:
    Base.metadata.create_all(bind=get_engine())
    # Không dùng `with TestClient(...)` để bỏ qua bước nạp mô hình nặng khi khởi động
    client = TestClient(app)

    print("\n=== 1. POST /api/events ===")
    payload = {
        "user_id": 610,
        "session_key": "sess-demo-1",
        "request_id": "req-api-001",
        "surface": "home",
        "model_version": "v4",
        "policy": "8_exploit_2_explore",
        "context": {"part_of_day": "evening", "device": "mobile"},
        "items": [
            {"movie_id": 1, "score": 0.91},
            {"movie_id": 2, "score": 0.88, "is_exploration": False},
            {"movie_id": 3, "score": 0.52, "is_exploration": True, "reason": "Khám phá thể loại mới"},
        ],
    }
    res = client.post("/api/events", json=payload)
    check(res.status_code == 201, f"POST /api/events -> {res.status_code}")
    body = res.json()
    impression_id = body["impression_id"]
    check(isinstance(impression_id, int) and impression_id > 0, f"Trả về impression_id={impression_id}")
    check(body["item_count"] == 3, "Lưu đủ 3 phim đã hiển thị")
    check([i["position"] for i in body["items"]] == [1, 2, 3], "Tự đánh số thứ tự 1..3")
    check(body["items"][2]["is_exploration"] is True, "Giữ cờ khám phá của từng phim")

    res_bad = client.post("/api/events", json={"items": [{"movie_id": 5}]})
    check(res_bad.status_code == 422, f"Thiếu user_id và session_key -> {res_bad.status_code}")
    res_empty = client.post("/api/events", json={"user_id": 610, "items": []})
    check(res_empty.status_code == 422, f"Danh sách phim rỗng -> {res_empty.status_code}")

    print("\n=== 2. POST /api/feedback: lọc nhiễu bấm nhầm ===")
    res = client.post(
        "/api/feedback",
        json={"movie_id": 1, "action": "watch", "watch_seconds": 6, "impression_id": impression_id},
    )
    check(res.status_code == 201, f"POST /api/feedback -> {res.status_code}")
    short = res.json()
    check(short["action"] == "watch_short", "Xem 6 giây -> action `watch_short`")
    check(short["signal_type"] == "noise" and short["signal_weight"] == 0.0, "Xem 6 giây -> nhiễu, trọng số 0.0")
    check(short["exclude_from_recommendation"] is False, "Bấm nhầm không bị loại trừ")
    check(short["impression_id"] == impression_id, "Có nối `impression_id` về lượt hiển thị")

    print("\n=== 3. POST /api/feedback: tín hiệu âm ===")
    res = client.post(
        "/api/feedback",
        json={"movie_id": 2, "action": "not_interested", "user_id": 610, "impression_id": impression_id},
    )
    neg = res.json()
    check(res.status_code == 201 and neg["signal_weight"] < 0, f"not_interested -> trọng số {neg['signal_weight']}")
    check(neg["exclude_from_recommendation"] is True, "not_interested -> bị loại trừ")
    res = client.post(
        "/api/feedback",
        json={"movie_id": 3, "action": "rating", "rating": 2.0, "impression_id": impression_id},
    )
    low = res.json()
    check(res.status_code == 201 and low["signal_weight"] < 0, f"rating 2.0 -> trọng số {low['signal_weight']}")
    check(low["exclude_from_recommendation"] is True, "rating 2.0 -> bị loại trừ")
    check("user_id" not in low, "Response không lộ trường nội bộ ngoài schema")

    print("\n=== 4. Kiểm tra dữ liệu vào / lỗi ===")
    check(client.post("/api/feedback", json={"movie_id": 3, "action": "rating"}).status_code == 422,
          "action=rating thiếu rating -> 422")
    check(client.post("/api/feedback", json={"movie_id": 3, "action": "teleport"}).status_code == 422,
          "Hành vi không khai báo -> 422")
    check(client.post("/api/feedback", json={"movie_id": 1, "action": "click"}).status_code == 422,
          "Không có người dùng nào -> 422")
    check(client.post("/api/feedback", json={"movie_id": 1, "action": "click", "impression_id": 999999}).status_code == 404,
          "impression_id không tồn tại -> 404")

    print("\n=== 5. GET /api/events/{id} và vị trí trong lượt hiển thị ===")
    res = client.get(f"/api/events/{impression_id}")
    check(res.status_code == 200 and res.json()["item_count"] == 3, f"GET /api/events/{impression_id} -> 200")
    check(client.get("/api/events/999999").status_code == 404, "GET impression không tồn tại -> 404")

    res = client.post(
        "/api/feedback",
        json={"movie_id": 3, "action": "click", "impression_id": impression_id},
    )
    clicked = res.json()
    check(res.status_code == 201, "Feedback chỉ gửi impression_id (không gửi user_id) -> 201")

    from backend.db.events import load_signal_rows  # noqa: E402
    from backend.db.models import Interaction  # noqa: E402
    from backend.db.database import get_session_factory  # noqa: E402

    db = get_session_factory()()
    try:
        row = db.get(Interaction, clicked["interaction_id"])
        check(row is not None and row.position == 3, f"Tự điền position={row.position if row else None} từ impressions.items")
        check(row.user_id == 610, "Kế thừa user_id=610 từ impression")
        check(row.impression_id == impression_id, "interaction nối đúng impression_id")
        rows = load_signal_rows(db, 610)
        check(len(rows) == 4, f"Đọc lại 4 tương tác của user 610 (có {len(rows)})")
    finally:
        db.close()

    print(f"\nKẾT QUẢ: {CHECKS} phép kiểm tra đều đạt.")


if __name__ == "__main__":
    try:
        run()
    except AssertionError as exc:
        print(f"\nTHẤT BẠI: {exc}")
        raise SystemExit(1)
