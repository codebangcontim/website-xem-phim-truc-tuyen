# Mô tả nhánh `feat/a8-admin-tfidf`

## Mục tiêu

Bổ sung quản trị dữ liệu phim/người dùng qua SQLAdmin và chỉ mục TF-IDF để việc thêm, sửa hoặc xoá phim trong trang quản trị được phản ánh vào gợi ý phim tương đồng.

## Thay đổi chính

- Tích hợp SQLAdmin tại `/admin`, dùng chung cơ sở dữ liệu SQLAlchemy của backend và hỗ trợ SQLite/PostgreSQL.
- Bảo vệ trang quản trị bằng đăng nhập lấy từ `ADMIN_USERNAME`, `ADMIN_PASSWORD`, `ADMIN_SECRET_KEY`; khi thiếu cấu hình, `/admin` trả về 403.
- Bổ sung giao diện quản trị tiếng Việt, bộ lọc/tìm kiếm, CRUD phim và người dùng, cùng các trang thống kê và bản nháp.
- Xây dựng chỉ mục TF-IDF từ thông tin phim; cung cấp tìm phim tương tự, điểm nội dung và cập nhật chỉ mục sau khi phim được lưu hoặc xoá.
- Bổ sung các bảng và API lưu impressions/interactions, hồ sơ sở thích, cấu hình tín hiệu và hướng dẫn dữ liệu.
- Cập nhật cấu hình backend, biến môi trường mẫu và hướng dẫn chạy.

## Cấu hình và chạy

1. Tạo môi trường và cài backend:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\pip install -r backend\requirements.txt
   Copy-Item .env.example .env
   ```

2. Trong `.env`, đặt `ADMIN_USERNAME`, `ADMIN_PASSWORD` và `ADMIN_SECRET_KEY` bằng giá trị riêng; không đưa `.env` hoặc thông tin đăng nhập thật lên Git.

3. Khởi tạo cơ sở dữ liệu và chỉ mục TF-IDF (nếu cần):

   ```powershell
   python -m backend.db.init_db
   python -m ml.content
   ```

4. Chạy backend bằng `run_backend.cmd` hoặc:

   ```powershell
   python -m uvicorn backend.main:app --reload --port 8000
   ```

   Trang quản trị: `http://localhost:8000/admin`.

## Kiểm tra thủ công

- Mở `/admin` khi chưa khai báo thông tin quản trị và xác nhận bị chặn.
- Đăng nhập bằng thông tin trong `.env`; thử tìm/lọc, thêm, sửa và xoá một phim.
- Kiểm tra chỉ mục TF-IDF được cập nhật sau thao tác phim; API và Swagger ở `/docs`.
- Có thể chạy các script kiểm chứng theo từng phần: `python -m backend.db.verify_a8`, `python -m ml.verify_a3`, `python -m ml.verify_a4_a5`.

## Ghi chú khi đưa lên nhánh

Tệp này mô tả phần việc của nhánh. Chỉ mục `models/tfidf.pkl` là artefact cần cho tính năng, không phải file tạm.
