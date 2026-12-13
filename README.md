# Website Xem Phim Trực Tuyến – CineMatch

**Đề tài cuối môn: Phát triển các Hệ thống thông minh**  
Hệ thống xem phim trực tuyến (trailer + thông tin phim) tích hợp trí tuệ nhân tạo khuyến nghị phim cá nhân hoá theo kiến trúc lai 2 tầng (**TF-IDF + PureSVD → LightGBM Ranker**).

---

## 1. Cấu trúc thư mục dự án

```text
website-xem-phim-truc-tuyen/
├── frontend/                       # Giao diện React + Vite (Trang chủ, Chi tiết, Onboarding, Trang Hệ thống)
│   └── src/
│       ├── api/systemModelsApi.js  # Client gọi API đề xuất & quản trị phiên bản mô hình
│       └── pages/SystemModelDashboard.jsx
├── backend/                        # Dịch vụ REST API FastAPI
│   ├── main.py                     # Entrypoint FastAPI (nạp mô hình 1 lần khi khởi động)
│   ├── requirements.txt
│   ├── api/
│   │   ├── recommend.py            # POST /api/recommend (Top 10 + lý do SHAP + Khám phá 8+2 + Dự phòng)
│   │   └── system_models.py        # GET /api/system/models (Quản lý phiên bản & Cổng đánh giá Trụ cột 2)
│   ├── schemas/recommendation.py   # Pydantic request/response schemas
│   └── services/inference_service.py
├── ml/                             # Lõi Học máy & Thực nghiệm đánh giá
│   ├── config.py                   # Siêu tham số, ngưỡng mục tiêu & 8 đặc trưng FEATURE_COLS
│   ├── metrics.py                  # Độ đo chuẩn: P@10, R@10, HR@10, NDCG@10, Coverage
│   ├── prepare_dev_data.py         # Tải MovieLens ml-latest-small & chia T1/T2/T3 theo từng user
│   ├── collab.py                   # Tầng 1b: PureSVD + SVD Folding-in tức thời cho user mới
│   ├── build_ranking_data.py       # Feature Engineering 8 đặc trưng & lấy mẫu âm 1:4 trên T2
│   ├── ranker.py                   # Tầng 2: LightGBM LambdaRank + SHAP + Cây quyết định & LinearSVC
│   ├── registry.py                 # Quản lý phiên bản v1..v4, Smoke Test & Cổng đánh giá
│   ├── run_all_c.py                # Chạy trọn bộ pipeline huấn luyện & 3 thực nghiệm
│   ├── data/                       # Dữ liệu parquet sạch (T1, T2, T3)
│   ├── experiments/                # exp1_compare_5.py, exp2_time_replay.py, exp3_error_analysis.py
│   └── reports/                    # Bảng số liệu (.md, .csv) & biểu đồ (.png) tự động xuất
├── models/                         # Các gói mô hình v1..v4, metadata.json, retrain_history.json
├── docs/                           # Kế hoạch v3.0, Bảng phân công v1.1, Đặc tả giao diện & Sổ tay hướng dẫn
└── requirements-ml.txt
```

---

## 2. Ba trụ cột của Hệ thống thông minh CineMatch

1. **Trụ cột 1 – Kết nối người dùng với Học máy để đạt mục tiêu có ý nghĩa:** Khuyến nghị lai 2 tầng xuất Top 10 phim hợp gu kèm câu giải thích từ đóng góp đặc trưng SHAP (`pred_contrib=True`) và cơ chế khám phá `8 + 2` chống buồng vang.
2. **Trụ cột 2 – Trí thông minh phát triển và cải thiện theo thời gian:** Quản lý phiên bản `model_v{n}`, kiểm tra toàn vẹn bằng Smoke Test, xét duyệt qua **Cổng đánh giá (Evaluation Gate)** trước khi kích hoạt và kiểm chứng qua thí nghiệm *Time-Replay (`v1 → v4`)*.
3. **Trụ cột 3 – Cải thiện bằng cách quan sát người dùng tương tác:** Ghi nhận bộ ba *Ngữ cảnh – Hành động – Kết quả* (gồm cả *impression*), cập nhật tức thời vector sở thích nội dung và chiếu nhanh SVD Folding-in ngay sau mỗi tương tác.

---

## 3. Hướng dẫn cài đặt và chạy nhanh

### Bước 1: Tạo môi trường Python 3.11–3.13 và cài thư viện
```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r backend\requirements.txt
```

### Bước 2: Chạy trọn bộ pipeline huấn luyện & tái tạo toàn bộ bảng số thực nghiệm
```powershell
.\.venv\Scripts\python -m ml.run_all_c
```

### Bước 3: Khởi động dịch vụ Backend API
```powershell
.\.venv\Scripts\python -m uvicorn backend.main:app --reload --port 8000
```
Mở tài liệu tương tác Swagger UI tại: `http://localhost:8000/docs`
