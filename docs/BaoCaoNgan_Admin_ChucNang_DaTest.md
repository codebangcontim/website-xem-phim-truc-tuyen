# Trang quản trị (/admin) – Chức năng & Kết quả kiểm thử

> Báo cáo ngắn phần backend/admin của CineMatch. Mọi kiểm thử đều chạy trên **SQLite tạm** và **bản sao tạm** của `models/`, `ml/data/`; dữ liệu thật (PostgreSQL, `models/v1–v4`, `metadata.json`, `retrain_history.json`, `tfidf.pkl`, `ml/data/*`) được đối chiếu SHA-256 trước/sau và **không thay đổi**.

## 1. Admin làm được gì

| Khu vực | Chức năng |
| :--- | :--- |
| **Đăng nhập bảo vệ** | `GET /admin/login`, session cookie; chỉ tài khoản `role = admin` và đang `is_active` vào được; có rate-limit chống dò mật khẩu (429); đăng xuất `GET /admin/logout`. |
| **Quản lý người dùng** | Thêm / sửa / khoá tài khoản, đổi mật khẩu (hash bcrypt, kiểm tra "nhập lại"), chọn vai trò `user` / `admin` bằng dropdown. Chặn hạ vai trò hoặc khoá **admin cuối cùng**; chặn trùng tên đăng nhập (báo lỗi tiếng Việt, không lộ câu SQL). |
| **Quản lý phim** | Xem danh sách, tìm kiếm, lọc (năm, điểm, thể loại…), sắp xếp, xem chi tiết, thêm / sửa / xoá phim; kiểm tra `movie_id` dương & không trùng, `vote_average` 0–10, `runtime > 0`, `year` 1888–2100. Lưu/xoá phim tự nạp lại kho phim cho gợi ý (`reload_movie_catalog`). |
| **Bản nháp phim (MovieDraft)** | Tiếp nhận, duyệt / từ chối đề xuất phim trước khi đưa vào kho chính thức. |
| **Thống kê** | Trang thống kê tổng hợp (số phim, số người dùng, tương tác theo hành động, top phim…) cho admin. |
| **Huấn luyện lại mô hình (`/admin/retrain`)** | Xem trạng thái mô hình đang dùng, số phim trong CSDL, số tương tác hợp lệ / người dùng; **Đồng bộ kho phim** (`movies → movies.parquet`); **Chạy huấn luyện lại định kỳ** chạy nền (chống bấm trùng, tự làm mới trang khi đang chạy); xem bảng phiên bản (`v1..v4`, `v5_noisy_candidate`, bản mới sinh) và bảng lịch sử; **Kích hoạt / Rollback** phiên bản hợp lệ (chặn bản nhiễu và bản lỗi Smoke Test); nạp nóng mô hình sau khi đổi phiên bản. |
| **Tài khoản của tôi** | Đổi mật khẩu / thông tin tài khoản admin đang đăng nhập. |
| **API quản trị mô hình** | `/api/system/models/*` (trạng thái model, summary tương tác, retrain, reload, verify) nay yêu cầu **JWT admin** (`require_admin`): không token 401, user thường 403. |

## 2. Đã kiểm thử những gì

Các script kiểm thử có sẵn (chạy bằng `.venv/Scripts/python.exe`, `PYTHONPATH=.`):

| Script | Kết quả | Nội dung chính |
| :--- | :--- | :--- |
| `backend/db/verify_a8.py` | **59/59 đạt** | CRUD phim, CRUD user, chặn hạ/khoá admin cuối cùng, đổi mật khẩu, phân quyền, bảo vệ artefact thật. |
| `backend/db/verify_drafts.py` | **49/49 đạt** | Luồng bản nháp phim (đề xuất / duyệt / từ chối) và ảnh hưởng kho phim. |
| `backend/db/verify_stats.py` | **24/24 đạt** | Chức năng thống kê admin. |
| `backend/auth/verify_auth.py` | **42/42 đạt** | Đăng ký / đăng nhập / JWT / khoá tài khoản / rate-limit. |
| `backend/verify_retrain.py` | **69/69 đạt** | Đồng bộ phim (20 cột chuẩn), lọc nhiễu tương tác, ngưỡng tối thiểu, pipeline sinh `v5`/`v6` nối tiếp, giữ `T3`, append metadata + lịch sử, route `/admin/retrain` (chặn chưa đăng nhập, sync, start nền, chặn bản nhiễu, rollback/promote). |
| Probe độc lập (SQLite tạm) | Pass toàn bộ | Login/logout, phân quyền trang admin, CRUD user & phim (trùng `movie_id`, trùng username, role rác, giá trị số ngoài miền), search/filter/sort, draft, retrain đầy đủ 6 hạng mục, API admin có/không JWT. |

Kết quả retrain thực tế trên bản sao tạm: sinh **v5** với **NDCG@10 = 0.1185–0.1201** (tùy bộ tương tác thử), vượt cổng đánh giá, active `v4 → v5`; lần chạy qua giao diện sinh tiếp **v6** (NDCG@10 = 0.1188); `ratings_T3.parquet` và `models/v1–v4` giữ nguyên.

## 3. Điểm đã sửa & lưu ý còn lại

**Đã sửa**
- Gắn `require_admin` cho toàn bộ API `/api/system/models/*`.
- Ô vai trò người dùng chuyển thành select `user/admin`; chặn dữ liệu lỗi (role lạ, trùng username/`movie_id`, `vote_average` ngoài 0–10, `runtime ≤ 0`, `year` ngoài 1888–2100) bằng thông báo tiếng Việt thay vì lộ lỗi SQL/hash.
- `password_confirm` chỉ bắt buộc khi biểu mẫu thực sự gửi trường này (không làm hỏng lời gọi trực tiếp `on_model_change`).

**Lưu ý còn lại (chưa sửa)**
- `retrain_service._eligible_conditions()` chưa loại `user_id IS NULL`: tương tác khách bị tính vào "tương tác hợp lệ" trên trang admin và cổng `start()` có thể cho chạy rồi job nền thất bại (`Không đủ tương tác hợp lệ`). Nên thêm `Interaction.user_id.is_not(None)`.
- `verify_retrain.py` để lại thư mục tạm `%TEMP%\cinematch_retrain_verify_*` (do engine SQLite chưa dispose + `shutil.rmtree(..., ignore_errors=True)`), nên dispose engine trước khi xoá.
- UI nhỏ: thông báo thành công đang dùng `alert-warning` (màu vàng), modal hướng dẫn ghi "Bắt đầu huấn luyện lại" trong khi nút thật là "Chạy huấn luyện lại định kỳ", nhãn "Người dùng mới" thực chất là số user khác nhau có tương tác mới.
