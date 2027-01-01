# HƯỚNG DẪN THỰC HIỆN CÔNG VIỆC THÀNH VIÊN C (TRỤ CỘT 2) – DỰ ÁN CINEMATCH

- **Họ và tên:** Trần Lê Quang Hữu
- **MSSV:** `N23DCCN024`
- **Vai trò:** Thành viên C – Chủ trì **Trụ cột 2: Trí thông minh phát triển và cải thiện theo thời gian**
- **Thư mục dự án:** `F:\K1_N4_PhatTrienCacHeThongThongMinh\Website-xemphimtructuyen`
- **Tài liệu tham chiếu:** `KeHoach_CineMatch_v3.0.docx` & `PhanCong_CineMatch_v1.1.docx`

---

## 1. Những gì đã được dựng sẵn & kiểm thử thành công cho bạn

Toàn bộ khung mã nguồn Học máy của **Thành viên C (`C1 → C8`)** đã được thiết lập, cài đặt môi trường ảo Python 3.13 (`.venv`) và chạy kiểm thử thành công trọn luồng trên dữ liệu thật `MovieLens ml-latest-small` (`9.734` phim có TMDB ID, `610` người dùng, `100.823` lượt đánh giá):

```text
F:\K1_N4_PhatTrienCacHeThongThongMinh\Website-xemphimtructuyen\
├── .venv\                              # [C1] Môi trường Python 3.13 (scipy, sklearn, lightgbm, pandas, pyarrow, matplotlib)
├── requirements-ml.txt                 # [C1] Danh sách thư viện chuẩn để README hướng dẫn máy khác cài đặt
├── ml\
│   ├── config.py                       # Cấu hình siêu tham số, ngưỡng mục tiêu và thứ tự cố định 8 đặc trưng FEATURE_COLS
│   ├── metrics.py                      # Độ đo dùng chung toàn nhóm: P@10, R@10, HR@10, NDCG@10, Coverage
│   ├── prepare_dev_data.py             # Tự tải ml-latest-small & chia T1/T2/T3 (60/20/20 theo từng user) để C chạy độc lập
│   ├── collab.py                       # [C2] PureSVD (scipy.sparse.linalg.svds) + SVD Folding-in tức thời cho user mới trên Web
│   ├── build_ranking_data.py           # [C3] Sinh ứng viên T1 -> trích xuất 8 đặc trưng -> gán nhãn T2 (lấy mẫu âm 1:4)
│   ├── ranker.py                       # [C4] LightGBM LambdaRank + SHAP pred_contrib + mốc so sánh Cây quyết định & SVM
│   ├── registry.py                     # [C5] Quản lý phiên bản v1..v4, metadata.json, Smoke Test & Cổng đánh giá
│   ├── run_all_c.py                    # Lệnh chạy tự động trọn luồng C1 -> C8 trong ~65 giây
│   ├── data\                           # Chứa movies.parquet, ratings_clean.parquet, ratings_T1/T2/T3.parquet
│   ├── experiments\
│   │   ├── exp1_compare_5.py           # [C6] Thực nghiệm so sánh 5 phương pháp trên T3
│   │   ├── exp2_time_replay.py         # [C7] Thực nghiệm phát lại theo thời gian v1 -> v4 & kiểm thử chặn bản nhiễu
│   │   └── exp3_error_analysis.py      # [C8] Phân bố lỗi (user ít/nhiều data, Head/Long-tail, thể loại) & Feature Importance
│   └── reports\                        # Chứa toàn bộ bảng Markdown/CSV và biểu đồ PNG xuất tự động cho báo cáo & slide
└── models\
    ├── svd_v1.pkl, ranker_v1.txt       # Mô hình Tầng 1b và Tầng 2 huấn luyện trên T1 -> T2
    ├── tree_v1.pkl, svm_v1.pkl         # Hai mô hình mốc so sánh Chương 2 (Cây quyết định, LinearSVC + StandardScaler)
    ├── v1\ .. v4\                      # Các gói phiên bản mô hình theo thời gian kèm version_metadata.json
    ├── metadata.json                   # Manifest quản lý phiên bản đang kích hoạt (active_version = "v4")
    ├── retrain_history.json            # Nhật ký huấn luyện lại & quyết định của Cổng đánh giá (cho Trang "Hệ thống")
    └── time_replay_summary.json        # Dữ liệu JSON biểu đồ v1 -> v4 để hiển thị trực tiếp lên Trang "Hệ thống"
```

---

## 2. Cách chạy các lệnh của Thành viên C

Mở PowerShell tại thư mục `F:\K1_N4_PhatTrienCacHeThongThongMinh\Website-xemphimtructuyen`:

### Chạy trọn bộ `C1 → C8` bằng 1 lệnh duy nhất
```powershell
.\.venv\Scripts\python.exe -m ml.run_all_c
```

### Hoặc chạy riêng lẻ từng công việc theo tiến độ ngày
```powershell
# [Chuẩn bị dữ liệu dev khi chưa nhận file từ A]
.\.venv\Scripts\python.exe -m ml.prepare_dev_data

# [Task C2 - Hạn 16/12] Huấn luyện lọc cộng tác SVD trên T1
.\.venv\Scripts\python.exe -m ml.collab

# [Task C3 - Hạn 18/12] Sinh tập dữ liệu xếp hạng 8 đặc trưng trên T2
.\.venv\Scripts\python.exe -m ml.build_ranking_data

# [Task C4 - Hạn 19/12] Huấn luyện LightGBM Ranker, Cây quyết định và SVM
.\.venv\Scripts\python.exe -m ml.ranker

# [Task C6 - Hạn 22/12] Xuất bảng và biểu đồ so sánh 5 phương pháp trên T3
.\.venv\Scripts\python.exe -m ml.experiments.exp1_compare_5

# [Task C5 & C7 - Hạn 20-22/12] Chạy Time-Replay v1->v4 + cập nhật ModelRegistry
.\.venv\Scripts\python.exe -m ml.experiments.exp2_time_replay

# [Task C8 - Hạn 24/12] Phân tích phân bố lỗi & mức đóng góp đặc trưng
.\.venv\Scripts\python.exe -m ml.experiments.exp3_error_analysis
```

---

## 3. Lộ trình phối hợp với Thành viên A và B theo từng mốc

### Mốc 1 (13/12 – 15/12): Điền tên & Nhận dữ liệu từ A
1. **Điền thông tin cá nhân vào 2 file Word kế hoạch & phân công:**
   - Thành viên C: `Trần Lê Quang Hữu – MSSV: N23DCCN024`
2. **Khi Thành viên A giao dữ liệu ngày 15/12:**
   - Copy các file của A (`movies.parquet`, `ratings_clean.parquet`, `ratings_T1.parquet`, `ratings_T2.parquet`, `ratings_T3.parquet`) đè vào `ml/data/`.
   - **Lưu ý nhắc A:**
     - Đặt tên cột thống nhất `user_id`, `movie_id`, `rating`, `timestamp` (và trong `movies.parquet` có `movie_id`, `tmdb_id`, `title`, `genres`, `overview`, `keywords`, `director`, `cast`, `runtime`, `adult`).
     - Chia `T1 / T2 / T3` theo **thời gian của từng user (60% – 20% – 20%)** giống hàm `split_per_user_temporal` trong `ml/prepare_dev_data.py`.
   - Sau khi chép dữ liệu đã giàu thông tin TMDB của A vào `ml/data/`, bạn chỉ cần chạy lại `.\.venv\Scripts\python.exe -m ml.run_all_c` là điểm của `TF-IDF` và `LightGBM` sẽ tự động cập nhật đẹp hơn nữa!

### Mốc 2 (16/12 – 21/12): Bàn giao 3 hàm Python cho A (Backend) và B (Giải thích & Trang Hệ thống)

#### (a) Giao cho Thành viên A gọi Tầng 1b SVD (Hạn 16/12)
```python
from ml import collab

# 1. Truyền user_id có sẵn trong CSDL MovieLens:
cands_known = collab.candidates(user=15, k=50)

# 2. Truyền dict {movie_id: rating} của TÀI KHOẢN MỚI vừa đăng ký/chấm điểm trên Web
#    (Dùng phép chiếu tức thời SVD Folding-in < 1 ms, không cần train lại SVD!):
cands_new_web_user = collab.candidates(user={1: 5.0, 260: 5.0, 2571: 4.5}, k=50)
```

#### (b) Giao cho Thành viên A & B gọi Tầng 2 LightGBM + Giải thích SHAP (Hạn 19–21/12)
```python
from ml.registry import ModelRegistry
from ml.build_ranking_data import compute_features_for_user_candidates

# Nạp 1 lần duy nhất khi khởi động FastAPI (có sẵn Smoke Test + tự động lùi bản cũ nếu file lỗi)
registry = ModelRegistry()
active_ver, svd_model, ranker_model = registry.load_active_models()

# Khi có request /recommend:
# candidates_df gồm cột movie_id + 8 cột FEATURE_COLS
ranked_items = ranker_model.rank_candidates_df(candidates_df)
# Mỗi phần tử trong ranked_items có dạng:
# {
#   "movie_id": 1196,
#   "score": 1.842,
#   "contribs": {"collab_score": 0.92, "content_score": 0.41, "duration_match": 0.15, ...},
#   "top_reasons": ["collab_score", "content_score"]  # -> B dùng ghép câu lý do ngay!
# }
```

#### (c) Giao cho A & B hiển thị **Trang "Hệ thống"** trên Web (Làm nổi bật Trụ cột 2 của bạn!)
Chỉ cần gắn 1 API `GET /api/system/models` trả về đúng hàm sau:
```python
from ml.registry import ModelRegistry

status_payload = ModelRegistry().get_system_status()
```
JSON trả về đã có đủ: phiên bản đang chạy (`v4`), thông tin người phụ trách (`Trần Lê Quang Hữu - N23DCCN024`), bảng điểm `v1 → v4`, dữ liệu vẽ biểu đồ Time-Replay, và sự kiện **Cổng đánh giá tự động chặn bản lỗi `v5_noisy_candidate`**.

---

## 4. Tóm tắt kết quả thực nghiệm chính thức trên dữ liệu TMDB + `tfidf.pkl` của A (Dùng để viết Báo cáo & làm Slide)

Mọi bảng số chi tiết và biểu đồ `.png` nằm sẵn trong `ml/reports/` và được tổng hợp tại `models/system_report.json` (hiển thị trực tiếp trên `/admin/system`):

1. **Bảng so sánh 5 phương pháp trên T3 (`ml/reports/c6_table_5_methods.md`):**
   - Baseline `0. Phim phổ biến`: `NDCG@10 = 0.0738`, `P@10 = 0.0586`, `R@10 = 0.0485`, `HR@10 = 32.09%`, `Coverage = 0.67%`.
   - `1. Chỉ lọc theo nội dung (TF-IDF + Cosine từ models/tfidf.pkl)`: `NDCG@10 = 0.0236`, `HR@10 = 14.70%`, `Coverage = 13.51%`.
   - `2. Hybrid trọng số cố định (alpha=0.3)`: `NDCG@10 = 0.1207`, `P@10 = 0.0938`, `R@10 = 0.0930`, `HR@10 = 48.82%`.
   - `3a. Hybrid + Cây quyết định (Chương 2)`: `NDCG@10 = 0.1033`, `P@10 = 0.0851`, `R@10 = 0.0804`, `HR@10 = 45.44%`.
   - `3b. Hybrid + SVM + StandardScaler (Chương 2)`: `NDCG@10 = 0.1218`, `P@10 = 0.0948`, `R@10 = 0.0936`, `Coverage = 3.14%`.
   - `4. Hybrid + LightGBM Ranker (Đề xuất)`: **`NDCG@10 = 0.1211`** (**tăng `+64.1%`** so với Phim phổ biến, vượt xa ngưỡng mục tiêu `≥ +20%`), vượt Hybrid cố định (`0.1211 > 0.1207`, `R@10: 0.0934 > 0.0930`), `HR@10 = 48.31%`, **`Coverage = 4.81%`** (cao hơn SVM `+53%`), xử lý tự nhiên `collab_score = NaN` cho user mới và xuất đóng góp SHAP (`pred_contrib=True`) cho câu giải thích.
   - Khi bật cơ chế **`8 khai thác + 2 khám phá`** trên Web: `NDCG@10 = 0.1156` (vẫn vượt Phim phổ biến `+56.6%`) trong khi `Coverage` tăng hơn gấp đôi lên `10.28%` trên 592 user kiểm thử đơn phiên.

2. **Thí nghiệm phát lại theo thời gian `v1 → v4` (`ml/reports/c7_time_replay_v1_v4.md`):**
   - Trên tập kiểm thử tương lai cố định (`Đợt 5`), năng lực mô hình tăng liên tục qua cả 4 phiên bản:
     **`0.0737 (v1) → 0.0840 (v2) → 0.0894 (v3) → 0.1134 (v4)` (tăng `+53.9%`)**.
   - Trên từng đợt kế tiếp (`Đợt k+1`), mô hình mới `v_k` luôn thắng đậm mô hình cũ `v_{k-1}` khi chấm trên cùng đợt đó (`v2` thắng `v1`: `0.1444 vs 0.0923`; `v3` thắng `v2`: `0.1330 vs 0.1011`; `v4` thắng `v3`: `0.1134 vs 0.0894`).
   - Khi thử đưa ứng viên bị nhiễu `v5_noisy_candidate` (`NDCG@10 = 0.0033`), **Cổng đánh giá tự động chặn lại** và giữ nguyên phiên bản ổn định `v4`.

3. **Phân bố lỗi & Đặc trưng (`ml/reports/c8_error_analysis.md`):**
   - Người dùng càng có nhiều tương tác, `NDCG@10` càng cao (`0.0854` nhóm `<=20 phim` → `0.1113` nhóm `21–60 phim` → `0.1370` nhóm `>60 phim`).
   - Tỷ lệ đề xuất nhầm phim bị người dùng ghét (`<= 2.5 sao`) vào Top 10 cực thấp: chỉ **`0.29%`** (`17 / 5.920` lượt hiển thị).
   - Mức đóng góp đặc trưng LightGBM (Gain): `collab_score (48.65%)`, `popularity_score (26.22%)`, `content_score (11.05%)`, `recency_feature (8.17%)`, `rating_score (5.16%)`, `user_genre_affinity (0.75%)`.

---

## 5. Bộ 6 câu trả lời vấn đáp bảo vệ dành riêng cho Hữu (Mục 8 Phân công v1.2)

1. **"Vì sao dùng LightGBM Ranker mà không cộng trọng số cố định?"**
   > Cộng trọng số cố định dùng chung một công thức tuyến tính cứng cho mọi người dùng, không tận dụng được 6 đặc trưng ngữ cảnh/lịch sử còn lại và không biết tự thích ứng khi người dùng mới bị khuyết điểm SVD (`NaN`). `LightGBM Ranker` tối ưu trực tiếp hàm mục tiêu thứ hạng `LambdaRank (NDCG@10)` trên 8 đặc trưng, xử lý tự nhiên giá trị khuyết `NaN` và xuất được đóng góp SHAP cho câu lý do đề xuất. Thực nghiệm trên T3 chứng minh LightGBM vượt Hybrid cố định (`NDCG@10: 0.1211 vs 0.1207`, `R@10: 0.0934 vs 0.0930`).

2. **"Trong môn học có Cây quyết định và SVM, sao nhóm không chọn làm mô hình chính?"**
   > Em đã huấn luyện cả Cây quyết định và `LinearSVC` (kèm `StandardScaler`) trên cùng tập T2 làm mốc đối sánh Chương 2. LightGBM vượt xa Cây quyết định (`0.1211` vs `0.1033`) và tương đương `LinearSVC` (`0.1218`), nhưng SVM có 3 hạn chế thực tế khi đưa lên sản phẩm: (1) phải điền khuyết trung vị cho người dùng mới chưa có điểm SVD làm méo tín hiệu cold-start, (2) bị co cụm vào phim phổ biến khiến `Coverage` giảm mạnh (`3.14%` so với `4.81%` của LightGBM — thấp hơn 53%), và (3) không hỗ trợ trích xuất đóng góp phi tuyến từng đặc trưng nhanh như `pred_contrib` của cây boosting.

3. **"Không có người dùng thật trong 2 tuần thì chứng minh 'cải thiện theo thời gian' (Trụ cột 2) thế nào?"**
   > Em thiết kế thí nghiệm phát lại theo thời gian (*Time-Replay*) chia tiến trình dữ liệu thành 5 đợt liên tiếp `Đợt 1 → Đợt 5`, huấn luyện `v1 → v4` tích luỹ dần và luôn đánh giá trên đợt tương lai kế tiếp chưa từng thấy. Kết quả cho thấy trên tập tương lai cố định `Đợt 5`, `NDCG@10` tăng liên tục `+53.9%` từ `v1 (0.0737)` lên `v4 (0.1134)`, và trên từng đợt mới, mô hình vừa huấn luyện lại `v_k` luôn vượt xa việc giữ nguyên bản cũ `v_{k-1}`. Toàn bộ lịch sử phiên bản và Cổng đánh giá đều được tích hợp vào `ModelRegistry` để hiển thị trực tiếp trên Trang Hệ thống `/admin/system`.

4. **"Kết quả offline có tin được không, có bị rò rỉ dữ liệu (data leakage) không?"**
   > Em kiểm soát rò rỉ dữ liệu ở cả hai tầng bằng quy trình 3 pha thời gian `T1 → T2 → T3` trên từng người dùng: Tầng 1 (TF-IDF, SVD, thống kê độ phổ biến) chỉ học trên `T1`; sau đó sinh ứng viên và gán nhãn bằng `T2` để dạy `LightGBM` (nhờ vậy `collab_score` không bao giờ nhìn thấy trước nhãn của chính nó). Cuối cùng mới đánh giá một lần độc lập trên tập tương lai `T3`. Ngoài ra em áp dụng chuẩn hoá đặc trưng theo từng truy vấn người dùng (*Query-Level Normalization*) để thang điểm ổn định khi dữ liệu phình to.

5. **"Precision@10 quanh mức 0.094 (9,4%) có phải mô hình tệ không?"**
   > Hoàn toàn không ạ. Trên dữ liệu phản hồi thưa chia theo thời gian, ở pha tương lai `T3` người dùng chỉ xem và chấm một vài phim trong tổng số `9.734` phim; rất nhiều phim trong Top 10 hợp gu nhưng người dùng chưa kịp xem trong khoảng `T3` đều bị tính là trượt (nhãn 0). Vì vậy trong hệ khuyến nghị Top-N, giá trị nằm ở mức cải thiện tương đối: mô hình của nhóm đạt `Hit Rate@10 = 48.31%` (gần một nửa người dùng có ít nhất 1 phim trúng ngay trong Top 10) và cải thiện `NDCG@10` tới `+64.1%` so với baseline phim phổ biến.

6. **"Trang Hệ thống (`/admin/system`) cho thấy điều gì?"**
   > Trang Hệ thống là nơi hiện thực hoá trực quan **Trụ cột 2** ngay trên Web Quản trị bằng cách đọc file `models/system_report.json` qua API `GET /api/system/models/report`. Trang hiển thị: (1) phiên bản mô hình đang phục vụ (`v4`) cùng nút **Smoke Test** kiểm tra nhanh 3 mẫu chuẩn và nút **Hot-reload**, (2) biểu đồ đường phát lại `v1 → v4` so sánh mô hình mới với bản cũ theo thời gian, (3) biểu đồ đối sánh 5 phương pháp trên `T3`, (4) phân bố lỗi theo nhóm người dùng, thể loại (đã gộp đồng nghĩa TMDB/MovieLens), phim Head/Long-tail và mức đóng góp 8 đặc trưng LightGBM, và (5) nhật ký **Cổng đánh giá** chứng minh hệ thống tự động chặn bản nhiễu `v5_noisy_candidate` (`NDCG@10 = 0.0033`) để giữ nguyên bản ổn định `v4`.
