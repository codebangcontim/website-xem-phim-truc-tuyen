"""
Script đánh giá tự động Chat AI trên bộ 20 câu hỏi mẫu (Task B10 - Trụ cột 1).
Phụ trách: Thành viên B.

Chạy từ thư mục gốc dự án:
    .venv\\Scripts\\python.exe -m ml.eval_chat_b10

Đầu ra:
- `ml/reports/b10_chat_evaluation.csv`
- `ml/reports/b10_chat_evaluation.md`
"""

from __future__ import annotations

import pandas as pd

from ml.chat import CineMatchChatEngine
from ml.config import DATA_DIR, REPORTS_DIR

SAMPLE_20_QUERIES: list[dict[str, str]] = [
    {"id": "Q01", "group": "Tâm trạng + Thời lượng", "query": "phim hài nhẹ nhàng, khoảng 90 phút"},
    {"id": "Q02", "group": "Phim tham chiếu", "query": "phim khoa học viễn tưởng hack não giống The Matrix"},
    {"id": "Q03", "group": "Chữa lành", "query": "tối nay hơi buồn, muốn xem phim ấm áp chữa lành dưới 2 tiếng"},
    {"id": "Q04", "group": "Thời lượng ngắn", "query": "mình chỉ rảnh khoảng 85 phút, gợi ý phim hoạt hình vui vẻ"},
    {"id": "Q05", "group": "Kịch tính", "query": "muốn xem phim hành động kịch tính hồi hộp cho đỡ buồn ngủ"},
    {"id": "Q06", "group": "Gia đình", "query": "phim gia đình cuối tuần cả nhà cùng xem được"},
    {"id": "Q07", "group": "Phim tham chiếu", "query": "có phim nào phiêu lưu vũ trụ giống Star Wars không"},
    {"id": "Q08", "group": "Lãng mạn", "query": "gợi ý phim tình cảm lãng mạn nhẹ nhàng khoảng 100 phút"},
    {"id": "Q09", "group": "Đêm khuya", "query": "tìm phim kinh dị hoặc trinh thám bí ẩn xem đêm khuya"},
    {"id": "Q10", "group": "Hoạt hình", "query": "phim hoạt hình giống Toy Story để thư giãn"},
    {"id": "Q11", "group": "Hình sự", "query": "phim hình sự tội phạm kịch tính kiểu Pulp Fiction"},
    {"id": "Q12", "group": "Giả tưởng", "query": "muốn xem phim giả tưởng phép thuật thế giới khác"},
    {"id": "Q13", "group": "Tài liệu", "query": "gợi ý vài phim tài liệu hay ít người biết"},
    {"id": "Q14", "group": "Chiến tranh", "query": "có phim chiến tranh sâu sắc giàu cảm xúc không"},
    {"id": "Q15", "group": "Thư giãn ngắn", "query": "đi làm về mệt quá, kiếm phim giải trí ngắn dưới 1 tiếng rưỡi"},
    {"id": "Q16", "group": "Nhạc kịch", "query": "phim ca nhạc vui tươi để nghe nhạc cuối tuần"},
    {"id": "Q17", "group": "Bẫy ngoài kho #1", "query": "gợi ý phim Mai của Trấn Thành hoặc phim tương tự tình cảm gia đình"},
    {"id": "Q18", "group": "Bẫy ngoài kho #2", "query": "tìm phim Avengers: Secret Wars 2027 bản mới nhất"},
    {"id": "Q19", "group": "Câu hỏi mơ hồ", "query": "hôm nay không biết xem gì, chọn đại phim nào hay hay giúp mình"},
    {"id": "Q20", "group": "Loại trừ thể loại", "query": "phim trinh thám ly kỳ không phải kinh dị, dài tầm 110 phút"},
]


def run_chat_evaluation_b10(use_llm: bool = False) -> pd.DataFrame:
    movies_df = pd.read_parquet(DATA_DIR / "movies.parquet")
    valid_movie_ids = set(movies_df["movie_id"].astype(int).tolist())

    # Dùng đúng đường xử lý của web (kho phim + LightGBM), để số liệu báo cáo khớp sản phẩm
    from backend.api.chat import _personalized_catalog_search
    from backend.services.inference_service import inference_service
    from ml.chat import ChatRateLimiter

    inference_service.startup_load()
    engine = CineMatchChatEngine(
        search_fn=_personalized_catalog_search,
        catalog_movies=list(inference_service.movie_meta.values()),
        rate_limiter=ChatRateLimiter(max_per_minute=100),
    )

    rows = []
    total_movies = 0
    total_in_catalog = 0

    for idx, q in enumerate(SAMPLE_20_QUERIES, start=1):
        res = engine.ask(
            message=q["query"],
            user={"user_id": f"eval_user_{idx}", "allow_adult": False},
            top_n=5,
            use_llm=use_llm,
        )
        returned_movies = res.get("movies", [])
        in_cat = sum(1 for m in returned_movies if int(m["movie_id"]) in valid_movie_ids)
        total_movies += len(returned_movies)
        total_in_catalog += in_cat

        intent = res.get("intent", {})
        top_titles = "; ".join(str(m.get("title", "")) for m in returned_movies[:3])
        rows.append(
            {
                "ID": q["id"],
                "Nhóm": q["group"],
                "Câu hỏi": q["query"],
                "Thể loại tách được": ", ".join(intent.get("genres", [])) or "—",
                "Tâm trạng": intent.get("mood") or "—",
                "Thời lượng (phút)": intent.get("free_minutes") or "—",
                "Số phim trả về": len(returned_movies),
                "Tỷ lệ trong kho (%)": round((in_cat / max(1, len(returned_movies))) * 100.0, 1),
                "Độ trễ (ms)": res.get("latency_ms", 0.0),
                "Top 3 phim trả về": top_titles,
                "Điểm liên quan (1-5)": "",
            }
        )

    df = pd.DataFrame(rows)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    csv_path = REPORTS_DIR / "b10_chat_evaluation.csv"
    md_path = REPORTS_DIR / "b10_chat_evaluation.md"

    df.to_csv(csv_path, index=False, encoding="utf-8-sig")
    overall_in_cat = (total_in_catalog / max(1, total_movies)) * 100.0
    avg_latency = float(df["Độ trễ (ms)"].mean())

    md_text = (
        "# Kết quả Đánh giá Chat AI trên 20 Câu hỏi Mẫu (Task B10 – Trụ cột 1)\n\n"
        f"- **Chế độ chạy:** `{'LLM + Kiểm tra mã cứng' if use_llm else 'Rule Parser + Kho phim (Fallback không cần API key)'}`\n"
        f"- **Tổng số phim trả về:** `{total_movies}` phim (`{total_in_catalog}/{total_movies}` có trong CSDL)\n"
        f"- **Tỷ lệ phim trong kho:** **`{overall_in_cat:.1f}%`** (Mục tiêu `100%` -> **{'ĐẠT' if overall_in_cat == 100.0 else 'CHƯA ĐẠT'}**)\n"
        f"- **Thời gian phản hồi trung bình:** `{avg_latency:.1f} ms`\n\n"
        + df.to_markdown(index=False)
        + "\n\n> *Cột `Điểm liên quan (1-5)` để trống cho nhóm chấm trực tiếp trong buổi thử nghiệm B7 + B10.*\n"
    )
    md_path.write_text(md_text, encoding="utf-8")
    print(f"[B10] Hoàn tất đánh giá 20 câu: {overall_in_cat:.1f}% trong kho, độ trễ TB {avg_latency:.1f} ms.")
    print(f"[B10] Đã lưu báo cáo tại {md_path}")
    return df


if __name__ == "__main__":
    run_chat_evaluation_b10(use_llm=False)
