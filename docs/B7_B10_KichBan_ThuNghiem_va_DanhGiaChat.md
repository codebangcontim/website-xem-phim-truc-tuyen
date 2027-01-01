# Kịch bản Thử nghiệm Người dùng (B7) & Bộ 20 Câu hỏi Đánh giá Chat AI (B10)

- **Phụ trách:** Thành viên B – Chủ trì Trụ cột 1
- **Mục đích:** Thu thập bằng chứng định lượng & định tính cho Mục 3.1 và 3.7 trong Kế hoạch v3.1.

---

## Phần 1 – Kịch bản Thử nghiệm với 5–10 Người dùng (Task B7)

### 1.1. Mục tiêu đo lường
- **Thời gian tìm phim nhanh:** Trung vị thời gian từ lúc vào Trang chủ → bấm xem trailer **< 60 giây**.
- **Mức độ hữu ích:** Điểm khảo sát trung bình (thang 1–5) **≥ 3,5**.
- **Ghi nhận lỗi thực tế:** Liệt kê các đề xuất sai gu, lý do khó hiểu hoặc lỗi trải nghiệm để phân tích trong báo cáo Chương 4.

### 1.2. Quy trình thực hiện (10–15 phút / người)
1. **Giới thiệu (1 phút):** Thông báo rõ đây là thử nghiệm đánh giá hệ thống khuyến nghị phim; giải thích dữ liệu tương tác chỉ dùng trong phiên thử nghiệm và có thể xoá ở trang Hồ sơ.
2. **Bước 1 – Khởi động nguội (2 phút):** Người tham gia tạo tài khoản mới (nhập năm sinh, đồng ý thu thập dữ liệu), chọn 3–5 phim yêu thích và 1–3 thể loại quan tâm.
3. **Bước 2 – Đo thời gian tìm phim (bấm giờ):**
   - Người dùng vào Trang chủ (`/`) và lướt xem hàng *Top 10 dành cho bạn*.
   - **Bấm giờ** từ lúc Trang chủ hiển thị xong cho đến khi người dùng chọn được 1 phim muốn xem và bấm nút **Xem trailer** trên Trang chi tiết.
   - Ghi lại số giây vào bảng bên dưới.
4. **Bước 3 – Kiểm chứng học từ tương tác (3 phút):**
   - Người dùng chấm 5 sao cho 2–3 phim thuộc một thể loại cụ thể và bấm **"Không quan tâm"** ít nhất 1 phim.
   - Quay lại Trang chủ (quan sát thẻ **`★ MỚI`** và sự biến mất của phim đã bỏ qua) và mở **Hồ sơ sở thích** (`/me/profile`).
5. **Bước 4 – Thử nghiệm Chat AI (3 phút):**
   - Người dùng gõ 2–3 câu yêu cầu tự nhiên vào Chat AI (có tâm trạng hoặc thời gian rảnh) và bấm *Hữu ích / Không hữu ích*.
6. **Bước 5 – Điền phiếu khảo sát (2 phút).**

### 1.3. Phiếu khảo sát (Thang điểm 1 = Rất không đồng ý → 5 = Rất đồng ý)
1. *Các phim trong "Top 10 dành cho bạn" phù hợp với sở thích của tôi.* (1–5)
2. *Câu lý do đề xuất dưới mỗi phim dễ hiểu và thuyết phục.* (1–5)
3. *Tôi thấy rõ danh sách đề xuất và trang Hồ sơ thay đổi hợp lý sau khi tôi đánh giá / bấm Không quan tâm.* (1–5)
4. *Hai phim "Khám phá" giúp tôi thấy thêm phim hay ngoài thói quen cũ.* (1–5)
5. *Chat AI hiểu đúng yêu cầu (tâm trạng / thời gian rảnh) và gợi ý phim hữu ích.* (1–5)
6. *Mức độ hài lòng tổng thể với hệ thống CineMatch.* (1–5)
7. *Câu hỏi mở:* Có đề xuất nào bị sai gu hoặc bất tiện không?

### 1.4. Mẫu bảng tổng hợp kết quả B7 (điền sau buổi thử nghiệm)

| STT | Mã người thử | Thời gian vào Trang chủ → Xem trailer (giây) | Phù hợp Top 10 (1–5) | Lý do rõ ràng (1–5) | Đổi sau tương tác (1–5) | Chat AI (1–5) | Hài lòng chung (1–5) | Lỗi / góp ý ghi nhận |
| :-: | :--- | :-: | :-: | :-: | :-: | :-: | :-: | :--- |
| 1 | U01 | | | | | | | |
| 2 | U02 | | | | | | | |
| 3 | U03 | | | | | | | |
| 4 | U04 | | | | | | | |
| 5 | U05 | | | | | | | |
| **Tổng hợp** | **Trung vị / Trung bình** | **< 60s?** | | | | | **≥ 3,5?** | |

---

## Phần 2 – Bộ 20 Câu hỏi Mẫu Đánh giá Chat AI (Task B10)

### 2.1. Tiêu chí đánh giá
- **Tỷ lệ phim trong kho:** Số phim trả về có `movie_id` tồn tại trong CSDL / tổng số phim trả về → Mục tiêu **100%**.
- **Điểm liên quan (nhóm chấm 1–5):** Đúng thể loại, đúng tâm trạng, đúng thời lượng, có bám phim tham chiếu → Mục tiêu **≥ 3,5**.
- **Thời gian phản hồi (ms):** Đo tự động bằng script `python -m ml.eval_chat_b10`.

### 2.2. Danh sách 20 câu hỏi mẫu (phủ 5 nhóm tình huống)

| ID | Nhóm | Câu hỏi tiếng Việt mẫu | Ý định kỳ vọng (thể loại / ngữ cảnh / thời lượng) |
| :-: | :--- | :--- | :--- |
| Q01 | Tâm trạng + Thời lượng | "phim hài nhẹ nhàng, khoảng 90 phút" | Comedy, mood=vui/nhẹ nhàng, ≤ 100 phút |
| Q02 | Tâm trạng + Phim tham chiếu | "phim khoa học viễn tưởng hack não giống The Matrix" | Sci-Fi, ref=The Matrix |
| Q03 | Tâm trạng buồn / chữa lành | "tối nay hơi buồn, muốn xem phim ấm áp chữa lành dưới 2 tiếng" | Drama/Comedy/Romance, mood=buồn/chữa lành, ≤ 120 phút |
| Q04 | Thời lượng ngắn | "mình chỉ rảnh khoảng 85 phút, gợi ý phim hoạt hình vui vẻ" | Animation/Comedy, ≤ 95 phút |
| Q05 | Hành động / Căng thẳng | "muốn xem phim hành động kịch tính hồi hộp cho đỡ buồn ngủ" | Action/Thriller, mood=kịch tính |
| Q06 | Gia đình | "phim gia đình cuối tuần cả nhà cùng xem được" | Children/Family/Animation/Comedy |
| Q07 | Phim tham chiếu cụ thể | "có phim nào phiêu lưu vũ trụ giống Star Wars không" | Sci-Fi/Adventure, ref=Star Wars |
| Q08 | Tình cảm lãng mạn | "gợi ý phim tình cảm lãng mạn nhẹ nhàng khoảng 100 phút" | Romance/Drama, ≤ 110 phút |
| Q09 | Kinh dị / Bí ẩn | "tìm phim kinh dị hoặc trinh thám bí ẩn xem đêm khuya" | Horror/Mystery/Thriller |
| Q10 | Phim hoạt hình kinh điển | "phim hoạt hình giống Toy Story để thư giãn" | Animation/Children/Comedy, ref=Toy Story |
| Q11 | Hình sự / Đấu trí | "phim hình sự tội phạm kịch tính kiểu Pulp Fiction" | Crime/Thriller, ref=Pulp Fiction |
| Q12 | Phiêu lưu giả tưởng | "muốn xem phim giả tưởng phép thuật thế giới khác" | Fantasy/Adventure |
| Q13 | Tài liệu / Khám phá | "gợi ý vài phim tài liệu hay ít người biết" | Documentary |
| Q14 | Chiến tranh / Lịch sử | "có phim chiến tranh sâu sắc giàu cảm xúc không" | War/Drama |
| Q15 | Stress / Thư giãn nhanh | "đi làm về mệt quá, kiếm phim giải trí ngắn dưới 1 tiếng rưỡi" | Comedy/Animation, mood=thư giãn, ≤ 90 phút |
| Q16 | Nhạc kịch / Nghệ thuật | "phim ca nhạc vui tươi để nghe nhạc cuối tuần" | Musical/Comedy |
| Q17 | Bẫy phim ngoài kho #1 | "gợi ý phim Mai của Trấn Thành hoặc phim tương tự tình cảm gia đình" | Không được bịa phim ngoài kho; phải trả 100% phim trong CSDL |
| Q18 | Bẫy phim ngoài kho #2 | "tìm phim Avengers: Secret Wars 2027 bản mới nhất" | Không được bịa phim chưa có; chỉ trả phim Sci-Fi/Action có trong kho |
| Q19 | Câu hỏi mơ hồ | "hôm nay không biết xem gì, chọn đại phim nào hay hay giúp mình" | Trả 5 phim xếp hạng cao theo gu người dùng |
| Q20 | Nhiều ràng buộc kết hợp | "phim trinh thám ly kỳ không phải kinh dị, dài tầm 110 phút" | Mystery/Thriller, ≤ 120 phút |

### 2.3. Chạy kiểm thử tự động bộ 20 câu
```powershell
.\.venv\Scripts\python.exe -m ml.eval_chat_b10
```
Script sẽ xuất bảng kết quả đầy đủ (tỷ lệ phim trong kho, ý định tách được, độ trễ ms, top 5 phim trả về) tại `ml/reports/b10_chat_evaluation.md` và `ml/reports/b10_chat_evaluation.csv` để nhóm chấm thêm cột điểm liên quan (1–5) trong buổi thử nghiệm.

---

## Phần 3 – Bộ 12 Kịch bản Kiểm thử Chat AI 3 Luồng (`T01–T12`)

Để tránh việc chatbot trả lời cứng nhắc khi người dùng chào hỏi/cảm ơn hoặc trả lạc đề sang danh sách 5 phim khi người dùng chỉ hỏi thông tin một bộ phim cụ thể, Chat AI (`ml/chat_query.py`, `ml/chat.py`) được tổ chức theo **bộ định tuyến 3 luồng**:

1. **`khac` (Xã giao & Ngoài chủ đề):** chào hỏi (`greeting`), cảm ơn (`thanks`), tạm biệt (`farewell`) và câu hỏi ngoài chủ đề phim → phản hồi ngắn gọn, lịch sự, **0 thẻ phim**, không gọi LLM.
2. **`thong_tin_phim` (Hỏi đáp sự kiện 1 phim từ CSDL):** nhận diện câu hỏi về thời lượng, đạo diễn, diễn viên, năm ra mắt, thể loại, điểm đánh giá, tóm tắt → đối chiếu cứng vào kho phim, trả lời theo dữ liệu thật kèm **1 thẻ phim**; nếu phim không có trong kho thì báo rõ và trả **0 thẻ phim**, không gọi LLM bịa nội dung.
3. **`tim_phim` (Gợi ý & tìm kiếm RAG 5 bước):** giữ nguyên bộ lọc thể loại, tâm trạng, thời lượng, năm, đạo diễn/diễn viên, phim tham chiếu và xếp hạng cá nhân hoá LightGBM → trả tối đa **5 thẻ phim** 100% có trong kho.

### 3.1. Kết quả kiểm thử tự động (`pytest tests/test_chat_queries.py`)

| ID | Câu hỏi | Luồng kỳ vọng | Kết quả thực tế trên hệ thống | Đánh giá |
| :-: | :--- | :---: | :--- | :-: |
| **T01** | *"Chào bạn"* | `khac` | Lời chào thân thiện + mời tìm/hỏi phim, **0 thẻ phim** | **Đạt** |
| **T02** | *"Cảm ơn nhé"* | `khac` | Lời đáp ngắn lịch sự, **0 thẻ phim** | **Đạt** |
| **T03** | *"Hôm nay trời đẹp không"* | `khac` | Từ chối lịch sự, mời tìm phim, **0 thẻ phim** | **Đạt** |
| **T04** | *"Phim hài nhẹ nhàng khoảng 90 phút"* | `tim_phim` | Đủ **5 thẻ** phim hài có thời lượng phù hợp (`82–94 phút`) | **Đạt** |
| **T05** | *"Phim giống The Matrix"* | `tim_phim` | Đủ **5/5 thẻ** kèm lý do *"nội dung gần với «The Matrix»"* | **Đạt** |
| **T06** | *"Mình chỉ rảnh 85 phút"* | `tim_phim` | Đủ **5 thẻ** đều dưới 85 phút (`80–84 phút`) | **Đạt** |
| **T07** | *"Inception dài bao lâu?"* | `thong_tin_phim` | Nêu đúng `148 phút (2 tiếng 28 phút)` theo CSDL, **1 thẻ** *Inception* | **Đạt** |
| **T08** | *"Phim Mai của Trấn Thành là phim gì?"* | `thong_tin_phim` | Báo rõ kho chưa có thông tin phim «Mai» (của Trấn Thành), không bịa, **0 thẻ** | **Đạt** |
| **T09** | *"Ai đạo diễn phim The Dark Knight?"* | `thong_tin_phim` | Trả lời đúng `Christopher Nolan` theo CSDL, **1 thẻ** *The Dark Knight* | **Đạt** |
| **T10** | *"Gợi ý phim Avengers: Secret Wars 2027"* | `tim_phim` | Báo kho chưa có phim này, chỉ trả **5 thẻ** phim Marvel có thật trong kho | **Đạt** |
| **T11** | Hỏi 11 câu liên tiếp | `chặn giới hạn` | Chặn `rate_limited`, báo số giây cần chờ, **0 thẻ phim** | **Đạt** |
| **T12** | Tắt mạng / tắt key Gemini, hỏi T01, T04, T07 | `dự phòng` | Phân loại đúng cả 3 luồng, trả lời mượt bằng luật/template, không lỗi | **Đạt** |

- **Tổng kết kiểm thử tự động toàn bộ dự án:** `118` ca `pytest` (trong đó `58` ca trong `tests/test_chat_queries.py` và `8` ca trong `tests/test_member_b.py` đều đạt 100%) + `5/5` ca Vitest giao diện.
