# Frontend CineMatch (React + Vite)

Giao diện người dùng **CineMatch** (Trụ cột 1 & Trụ cột 3 – Thành viên B) tích hợp sẵn Trang Hệ thống (Trụ cột 2 – Thành viên C).

## Các trang chính
- `/` – **Trang chủ**: Hero #1, **Top 10 dành cho bạn** (8 khai thác + 2 thẻ *KHÁM PHÁ* + thẻ *★ MỚI* + 1 dòng lý do từ SHAP), hàng *Vì bạn thích «phim»*, *Thịnh hành*, và ô Tìm kiếm.
- `/auth` & `/onboarding` – **Đăng ký & Khởi động nguội (B3)**: nhập năm sinh (lọc độ tuổi), đồng ý quyền riêng tư, chọn 3–5 phim & thể loại (có nút bỏ qua).
- `/movie/:id` – **Chi tiết phim**: trình phát trailer YouTube nhúng, đánh giá 1–5 sao, Yêu thích, *Không quan tâm*, đo thời gian ở trang, và *Phim tương tự*.
- `/chat` – **Chat AI tìm phim trong kho (B8 – RAG 5 bước)**: tách ý định (tâm trạng, thời lượng, thể loại, phim tham chiếu), kiểm tra cứng 100% `movie_id` trong kho, nút *Hữu ích / Không hữu ích*, dự phòng khi API LLM lỗi.
- `/me/profile` – **Hồ sơ sở thích của bạn (B9)**: biểu đồ mức ưa thích thể loại (Recharts), Top 5 phim ảnh hưởng nhiều nhất, lịch sử tương tác và nút *Xoá lịch sử*.
- `/admin` – **Chuyển hướng sang trang quản trị thật ở backend (SQLAdmin)**: `http://localhost:8000/admin`. Các đường dẫn cũ `/admin/movies`, `/admin/users`, `/admin/system` cũng tự chuyển sang trang tương ứng. Trang quản trị React đã bỏ; các API huấn luyện lại và thống kê tổng hợp vẫn giữ trong `src/api/systemModelsApi.js`.

## Cách chạy nhanh
```powershell
cd frontend
npm.cmd install
npm.cmd run dev
```
Mở trình duyệt tại `http://localhost:5173`. (Bật thêm Backend FastAPI ở cổng `8000` để kết nối mô hình LightGBM thật; nếu chưa bật, Frontend vẫn tự chạy mượt ở chế độ dự phòng cục bộ.)
