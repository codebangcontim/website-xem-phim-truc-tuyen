# Frontend CineMatch (React + Vite)

Thư mục dành cho giao diện người dùng (Trụ cột 1 & Trụ cột 3) và bảng điều khiển vòng đời mô hình (Trụ cột 2):

- `src/api/systemModelsApi.js`: Hàm gọi `POST /api/recommend` (nhận Top 10 + câu lý do SHAP + cờ Khám phá 8+2) và `GET /api/system/models`.
- `src/pages/SystemModelDashboard.jsx`: Component **Trang "Hệ thống"** hiển thị phiên bản mô hình đang chạy (`v4`), bảng điểm tiến triển `v1 → v4` và lịch sử kiểm định Cổng đánh giá.
