# Đặc tả Mục tiêu & Trải nghiệm Thông minh – CineMatch (B1 & B2)

- **Phụ trách:** Thành viên B – Chủ trì **Trụ cột 1: Kết nối người dùng với học máy để đạt mục tiêu có ý nghĩa**
- **Đồng bộ theo:** `KeHoach_CineMatch.docx` (v3.1) & `PhanCong_CineMatch.docx` (v1.2)

---

## 1. Bảng Mục tiêu đo được (Task B1 – Mục 3.1 Kế hoạch v3.1)

Mọi mục tiêu đều thỏa 3 tiêu chí của Chương 3 (truyền đạt được, đạt được, đo được):

| # | Mục tiêu | Chỉ số đo | Ngưỡng đạt | Cách đo | Phụ trách |
| :-: | :--- | :--- | :--- | :--- | :-: |
| 1 | Đề xuất đúng gu người dùng | **NDCG@10** (chỉ số chính) | Cao hơn baseline *Phim phổ biến* **≥ 20%** | Thực nghiệm offline trên tập tương lai `T3` | C (chạy), B (đối chiếu) |
| 2 | Học máy có giá trị thực sự | **NDCG@10, Recall@10** | LightGBM cao hơn Hybrid trọng số cố định | Thực nghiệm offline bảng 5 phương pháp | C (chạy), B (đối chiếu) |
| 3 | Không chỉ đề xuất phim hot ("đuôi dài") | **Coverage** | **≥ 30%** kho phim | Thực nghiệm offline (với 8+2 khám phá) | C, B |
| 4 | Tìm được phim hợp gu nhanh | Thời gian vào Trang chủ → bấm xem trailer | **< 60 giây** (trung vị) | Thử nghiệm thực tế với 5–10 người (B7) | B |
| 5 | Người dùng thấy hữu ích | Điểm khảo sát thang 1–5 | **≥ 3,5 / 5** | Phiếu khảo sát sau thử nghiệm (B7) | B |
| 6 | Chat AI không bịa phim ngoài kho | Tỷ lệ `movie_id` trả về có trong CSDL | **100%** | Đánh giá 20 câu hỏi mẫu (B10) + kiểm tra mã cứng | B |
| 7 | Chat AI trả lời đúng ý định | Điểm liên quan nhóm chấm thang 1–5 | **≥ 3,5 / 5** | Đánh giá 20 câu hỏi mẫu (B10) | B |

---

## 2. Thiết kế Trải nghiệm Thông minh theo 4 trụ cột Chương 3 (Task B2)

Học máy chạy phía sau, người dùng không tự nhìn thấy. Giao diện CineMatch phải làm rõ 3 dấu hiệu:
1. **Mỗi người thấy nội dung khác nhau** (cá nhân hóa thực sự).
2. **Hệ thống giải thích được vì sao đề xuất phim đó** (kiểm chứng từ dữ liệu & `pred_contrib`).
3. **Vừa tương tác xong thì giao diện thay đổi theo** (vòng lặp Trụ cột 3).

| 4 việc (Chương 3) | Thiết kế cụ thể trong CineMatch (v3.1) |
| :--- | :--- |
| **1. Thể hiện trí thông minh** | Trang chủ gồm: *Top 10 dành cho bạn* (kèm 1 dòng lý do + 2 thẻ *Khám phá* + thẻ *Mới*), hàng *Vì bạn thích «phim»*, hàng *Thịnh hành*. Trang chi tiết có *Phim tương tự*. **Chat AI** nhận yêu cầu bằng ngôn ngữ tự nhiên (gồm tâm trạng & thời gian rảnh – thay cho bộ lọc tâm trạng thủ công ở v3.0). |
| **2. Đạt mục tiêu hệ thống** | Top 10 áp dụng cơ chế **8 phim khai thác + 2 phim khám phá** (1 phim liên quan nhưng mở rộng thể loại ngoài nhóm chính; 1 phim ngẫu nhiên chất lượng tốt giúp chống buồng vang và tăng Coverage). |
| **3. Giảm thiểu sai sót** | Hiển thị dạng hàng để người dùng chủ động lướt, **không tự phát phim**; luôn có ô **Tìm kiếm** và nút **"Không quan tâm"** để sửa lỗi ngay; lọc cứng phim đã xem, đã chê và cờ `adult` theo năm sinh. Chat AI luôn kiểm tra `movie_id` với CSDL và có dự phòng hiển thị thẻ phim + tóm tắt khi API LLM lỗi. |
| **4. Tạo dữ liệu (nối Trụ cột 3)** | Ghi nhận đầy đủ bộ ba **Ngữ cảnh – Hành động – Kết quả** (kể cả danh sách phim đã hiển thị – `impression`), câu hỏi Chat AI và phản hồi *Hữu ích / Không hữu ích* để cập nhật hồ sơ tức thời. |

---

## 3. Luồng màn hình nơi trí thông minh xuất hiện (6 khu vực – Mục 2.2 v3.1)

### ① Đăng ký / Đăng nhập & Khởi động nguội (`B3` – Trụ cột 1)
- Người dùng đăng ký (tên, email, năm sinh để lọc độ tuổi, đồng ý quyền riêng tư).
- Chọn **3–5 phim yêu thích** và **thể loại quan tâm** (có nút **"Bỏ qua bước này"** → nhận danh sách *Phim phổ biến* theo thể loại/toàn kho).
- Ngay khi hoàn tất, Trang chủ có ngay **Top 10 dành cho bạn** riêng biệt.

### ② Trang chủ (`/`) – Trụ cột 1 & 3
> **Lưu ý thay đổi v3.1:** Không đặt bộ lọc *Tâm trạng / Thời gian rảnh* cứng trên thanh Trang chủ; người dùng nêu ngữ cảnh tự nhiên qua **Chat AI** (mục ④), dùng chung bộ luật ngữ cảnh `ml/context_rules.py`.

```text
┌──────────────────────────────────────────────────────────────────────────┐
│ CineMatch   [Tìm kiếm phim...]   Trang chủ | Chat AI | Hồ sơ | Hệ thống  │
├──────────────────────────────────────────────────────────────────────────┤
│ HERO: Phim #1 dành cho bạn + Lý do đề xuất + [▶ Xem trailer] [Chi tiết]  │
├──────────────────────────────────────────────────────────────────────────┤
│ TOP 10 DÀNH CHO BẠN  (8 khai thác + 2 khám phá)        [Hỏi Chat AI →]   │
│ [Poster] Gravity          [Poster] The Martian      [Poster] Amélie      │
│ ★ MỚI                     Bạn hay xem Sci-Fi        ✦ KHÁM PHÁ           │
│ Vì bạn thích Interstellar                           Thử thể loại mới     │
│ [♥] [✕ Không quan tâm]    [♥] [✕ Không quan tâm]    [♥] [✕ Không quan tâm]│
├──────────────────────────────────────────────────────────────────────────┤
│ VÌ BẠN THÍCH «INTERSTELLAR»    [Poster] [Poster] [Poster] [Poster] ...   │
├──────────────────────────────────────────────────────────────────────────┤
│ THỊNH HÀNH                     [Poster] [Poster] [Poster] [Poster] ...   │
└──────────────────────────────────────────────────────────────────────────┘
```

- Mỗi thẻ trong Top 10 có **đúng 1 dòng lý do** sinh từ `ml/explain.py` dựa trên `pred_contrib=True` của LightGBM.
- 2 thẻ gắn nhãn **`✦ KHÁM PHÁ`** (từ `ml/exploration.py`).
- Phim vừa mới lọt vào Top 10 ngay sau tương tác của người dùng gắn nhãn **`★ MỚI`** để làm nổi bật cảnh *trước / sau* khi demo.

### ③ Trang chi tiết phim (`/movie/:id`) – Trụ cột 1 & 3
- Thông tin phim đầy đủ, **trình phát trailer YouTube nhúng** (từ nguồn được phép, không phát lậu phim đầy đủ).
- Khu vực **Phản hồi người dùng**: đánh giá 1–5 sao, Thích / Yêu thích, *"Không quan tâm"*.
- Sau mỗi phản hồi, hiện thông báo **`"Đã cập nhật sở thích của bạn"`** và cập nhật hồ sơ ngay.
- Tự động theo dõi thời gian ở trang (`> 30 giây` → tín hiệu `+0,2`; `< 10 giây` → `0`) và hoàn tất xem trailer (`+0,6`).
- Danh sách **"Phim tương tự"** (TF-IDF + Cosine).

### ④ Chat AI tìm phim trong kho (`/chat` – RAG, `B8`) – Trụ cột 1 & 3
- Người dùng hỏi tự nhiên, ví dụ: *"phim hài nhẹ nhàng, khoảng 90 phút, giống The Intouchables"*.
- **5 bước bắt buộc (Mục 3.6 v3.1):**
  1. Tách ý định (`genres`, `mood`, `free_minutes`, `reference_movie`) bằng LLM (có fallback luật từ khóa khi lỗi API).
  2. Tìm trong kho (`/chat/search` → TF-IDF + `context_rules` + LightGBM Ranker) → **chỉ lấy 5 phim trong CSDL**.
  3. Gửi LLM **chỉ 5 phim + tóm tắt** để viết lời giới thiệu JSON `{movie_id, description}`.
  4. **Kiểm tra mã cứng:** loại bỏ mọi `movie_id` không có trong danh sách 5 phim của CSDL.
  5. Hiển thị 5 thẻ phim từ CSDL + lời mô tả + nút **"Hữu ích / Không hữu ích"** (`+0,3 / -0,3` cập nhật sở thích).
- **Dự phòng:** khi API LLM lỗi / hết hạn mức / chưa cấu hình key → bỏ bước 3, vẫn hiển thị đủ 5 thẻ phim từ bước 2 kèm tóm tắt gốc.
- **Minh bạch quyền riêng tư:** hiển thị thông báo rõ chat dùng dịch vụ AI bên ngoài để diễn đạt, không gửi thông tin cá nhân.

### ⑤ Trang "Hồ sơ sở thích của bạn" (`/me/profile`, `B9`) – Trụ cột 3
- Biểu đồ thanh (Recharts) hiển thị **mức ưa thích từng thể loại** – thay đổi ngay sau mỗi tương tác.
- **5 phim ảnh hưởng nhiều nhất** tới hồ sơ (tính theo trọng số tín hiệu × độ gần đây).
- Lịch sử xem, đánh giá, phản hồi chat và nút **"Xoá lịch sử"** (đáp ứng quyền riêng tư Chương 3 / Mục 7.2).

### ⑥ Trang "Hệ thống" (`/admin/system`, `C9`) – Trụ cột 2
- Gắn component `SystemModelDashboard.jsx` của Thành viên C vào hệ thống định tuyến chung, hiển thị phiên bản mô hình đang chạy (`v4`), bảng & biểu đồ tiến trình `v1 → v4`, và nhật ký Cổng đánh giá.
