# Website Xem Phim Trực Tuyến – CineMatch

**Đề tài cuối môn: Phát triển các Hệ thống thông minh**  
Hệ thống xem phim trực tuyến (trailer + thông tin phim) tích hợp trí tuệ nhân tạo khuyến nghị phim cá nhân hoá theo kiến trúc lai 2 tầng (**TF-IDF + PureSVD → LightGBM Ranker**).

---

## 1. Phân công nhóm theo 3 Trụ cột Hệ thống thông minh

| Vai trò | Họ tên – MSSV | Trụ cột chủ trì | Thư mục làm việc chính |
| :--- | :--- | :--- | :--- |
| **Thành viên A** | *(Cập nhật tên & MSSV)* | **Trụ cột 3:** Cải thiện nhờ quan sát người dùng tương tác | `backend/` (`auth`, `movies`, `events`, CSDL) · `ml/content.py`, `ml/profile.py` |
| **Thành viên B** | *(Cập nhật tên & MSSV)* | **Trụ cột 1:** Kết nối người dùng với Học máy đạt mục tiêu có ý nghĩa | `frontend/` (React + Vite) · `ml/context_rules.py`, `ml/explain.py` |
| **Thành viên C** | **Trần Lê Quang Hữu – `N23DCCN024`** | **Trụ cột 2:** Trí thông minh phát triển và cải thiện theo thời gian | `ml/` (`collab.py`, `build_ranking_data.py`, `ranker.py`, `registry.py`, `experiments/`) · `models/` · `backend/api/system_models.py` |

> Việc của Thành viên A (A2 → A5) gom theo 7 cụm tại: [`docs/HUONG_DAN_CONG_VIEC_A_TruCot3.md`](docs/HUONG_DAN_CONG_VIEC_A_TruCot3.md)

---

## 2. Cấu trúc thư mục dự án

```text
Website-xemphimtructuyen/
├── frontend/                       # [Thành viên B chủ trì] Giao diện React + Vite
│   └── src/
│       ├── api/systemModelsApi.js  # Client gọi API /api/recommend & /api/system/models
│       └── pages/SystemModelDashboard.jsx  # Component Trang "Hệ thống" (Trụ cột 2) dựng sẵn để gắn route
├── backend/                        # [Thành viên A chủ trì + C tích hợp ML] Dịch vụ FastAPI
│   ├── main.py                     # Entrypoint FastAPI (nạp mô hình 1 lần khi startup)
│   ├── requirements.txt
│   ├── api/
│   │   ├── recommend.py            # POST /api/recommend (Top 10 + lý do SHAP + Khám phá 8+2 + Dự phòng)
│   │   └── system_models.py        # GET /api/system/models (Quản lý phiên bản & Cổng đánh giá Trụ cột 2)
│   ├── schemas/recommendation.py   # Pydantic request/response schemas
│   └── services/inference_service.py
├── ml/                             # [Thành viên C chủ trì + A, B đóng góp module riêng]
│   ├── config.py                   # Siêu tham số, ngưỡng mục tiêu & 8 đặc trưng FEATURE_COLS
│   ├── metrics.py                  # Độ đo dùng chung toàn nhóm: P@10, R@10, HR@10, NDCG@10, Coverage
│   ├── prepare_dev_data.py         # Tải MovieLens ml-latest-small & chia T1/T2/T3 theo từng user
│   ├── collab.py                   # [C2] PureSVD + SVD Folding-in tức thời cho user mới
│   ├── build_ranking_data.py       # [C3] Feature Engineering 8 đặc trưng & lấy mẫu âm 1:4 trên T2
│   ├── ranker.py                   # [C4] LightGBM LambdaRank + SHAP + Cây quyết định & LinearSVC
│   ├── registry.py                 # [C5] Quản lý phiên bản v1..v4, Smoke Test & Cổng đánh giá
│   ├── run_all_c.py                # Chạy trọn bộ pipeline huấn luyện & 3 thực nghiệm C1 -> C8
│   ├── data/                       # Dữ liệu parquet sạch (movies, ratings_T1, ratings_T2, ratings_T3)
│   ├── experiments/                # [C6, C7, C8] 3 kịch bản thực nghiệm đánh giá
│   └── reports/                    # Bảng số liệu (.md, .csv) & biểu đồ (.png) tự động xuất
├── models/                         # Các gói mô hình v1..v4, metadata.json, retrain_history.json
├── docs/                           # Kế hoạch v3.0, Bảng phân công v1.1, Đặc tả giao diện & Sổ tay hướng dẫn
├── .env.example                    # Mẫu cấu hình biến môi trường (copy thành .env, không commit .env)
├── .gitattributes                  # Chuẩn hoá xuống dòng tránh xung đột Git giữa các máy
└── requirements-ml.txt
```

---

## 3. Hướng dẫn cài đặt và chạy nhanh

### Bước 1: Clone dự án & tạo môi trường ảo Python (3.11 – 3.13)
```powershell
git clone https://github.com/codebangcontim/website-xem-phim-truc-tuyen.git
cd website-xem-phim-truc-tuyen
copy .env.example .env

python -m venv .venv
.\.venv\Scripts\pip install -r backend\requirements.txt
```

### Bước 2: Chạy pipeline Học máy & tái tạo thực nghiệm
```powershell
.\.venv\Scripts\python -m ml.run_all_c
```

### Bước 3: Chạy dịch vụ Backend FastAPI
```powershell
.\.venv\Scripts\python -m uvicorn backend.main:app --reload --port 8000
```
* Mở tài liệu API tương tác (Swagger UI) tại: `http://localhost:8000/docs`

---

## 4. Quy ước làm việc nhóm trên GitHub (Tránh xung đột code)

1. **Làm việc trên nhánh riêng (Feature Branch), gộp qua Pull Request:**
   * Thành viên A: `git checkout -b feat/a-backend-telemetry`
   * Thành viên B: `git checkout -b feat/b-frontend-experience` *(khi khởi tạo Vite trong `frontend/`, giữ lại 2 file trong `frontend/src/` để gắn vào route `/system`)*
   * Thành viên C: `git checkout -b feat/c-ml-lifecycle`
2. **Bảo mật khoá API:** Chỉ lưu `TMDB_API_KEY` trong file `.env` ở máy cá nhân (đã được chặn sẵn trong `.gitignore`), tuyệt đối không đẩy key thật lên GitHub.
3. **Thống nhất độ đo:** Mọi thực nghiệm đánh giá (`C6`, `C7`, `C8` và đường cong học `A6`) đều import hàm từ `ml/metrics.py` để số liệu toàn báo cáo khớp tuyệt đối.
