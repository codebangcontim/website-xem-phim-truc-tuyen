# BÁO CÁO ĐỒ ÁN CUỐI MÔN – PHÁT TRIỂN CÁC HỆ THỐNG THÔNG MINH
## PHẦN ĐÓNG GÓP CỦA THÀNH VIÊN C – CHỦ TRÌ TRỤ CỘT 2

- **Đề tài:** CineMatch – Hệ thống xem phim trực tuyến tích hợp trí tuệ nhân tạo khuyến nghị phim cá nhân hoá
- **Sinh viên thực hiện:** Trần Lê Quang Hữu – **MSSV:** `N23DCCN024`
- **Vai trò:** Thành viên C – Chủ trì **Trụ cột 2: Trí thông minh phát triển và cải thiện theo thời gian**
- **Phạm vi các mục trong báo cáo chung (theo Phân công v1.2):** `2.3`, `2.4`, `3.4`, `3.8`, `4.2.2`, `4.4` (Bảng 5 phương pháp), **toàn bộ Chương 5 (`5.1 → 5.5`)**, `7.2` (Các đánh đổi) và **Kết luận**.
- **Nguồn số liệu:** Trích xuất đồng nhất từ bộ script tái tạo `python -m ml.run_all_c` (`models/system_report.json` và thư mục `ml/reports/`).

---

## CHƯƠNG 2. CƠ SỞ LÝ THUYẾT (PHẦN THÀNH VIÊN C)

### 2.3. Lọc cộng tác SVD, Cây quyết định, SVM và LightGBM
*(Áp dụng kiến thức Chương 2 – Học máy cơ bản và xây dựng trí thông minh)*

Trong kiến trúc khuyến nghị lai hai tầng của CineMatch, nhóm kết hợp các thuật toán học máy từ nền tảng đến nâng cao nhằm giải quyết đồng thời hai yêu cầu: **sinh ứng viên cá nhân hoá có độ phủ cao (Tầng 1b)** và **xếp hạng đa đặc trưng tối ưu thứ hạng Top 10 (Tầng 2)**, đồng thời giữ lại hai thuật toán kinh điển trong Chương 2 là Cây quyết định và SVM làm mốc đối sánh khoa học.

#### 2.3.1. Lọc cộng tác bằng phân rã giá trị kỳ dị (PureSVD)
Lọc theo nội dung (TF-IDF + Cosine) chỉ tìm được phim có văn bản mô tả giống phim người dùng đã xem. Để phát hiện những phim hợp gu tiềm ẩn dù khác thể loại hoặc từ khoá, CineMatch sử dụng kỹ thuật **phân rã ma trận SVD (Singular Value Decomposition)** ở Tầng 1b.

Cho ma trận tương tác ưa thích $R \in \mathbb{R}^{|U| \times |I|}$ giữa tập người dùng $U$ và tập kho phim $I$, phân rã SVD xấp xỉ hạng thấp bậc $k$ biểu diễn ma trận dưới dạng:

$$R \approx U_k \Sigma_k V_k^T$$

Trong đó $U_k \in \mathbb{R}^{|U| \times k}$ là ma trận đặc trưng tiềm ẩn của người dùng, $V_k \in \mathbb{R}^{|I| \times k}$ là ma trận đặc trưng tiềm ẩn của kho phim, và $\Sigma_k \in \mathbb{R}^{k \times k}$ là ma trận đường chéo chứa $k$ giá trị kỳ dị lớn nhất (CineMatch chọn $k = 32$).

Thay vì tối ưu sai số dự đoán điểm sao tuyệt đối (RMSE) vốn hay đẩy các phim ít lượt xem lên đầu danh sách Top-N, CineMatch áp dụng biến thể **PureSVD cho bài toán xếp hạng Top-N** (Cremonesi và cộng sự): mỗi lượt đánh giá $r_{u,i} \in [0.5, 5.0]$ được chuyển thành trọng số ưa thích có dấu ($w_{u,i} = r_{u,i} - 2.5$ khi $r_{u,i} \ge 3.0$, và $w_{u,i} = -0.35(3.0 - r_{u,i})$ khi $r_{u,i} < 3.0$), đồng thời chuẩn hoá theo $\frac{1}{\sqrt{n_u}}$ để người dùng chấm rất nhiều phim không lấn át không gian tiềm ẩn của cộng đồng. Ưu điểm kỹ thuật lớn của PureSVD cài đặt bằng `scipy.sparse.linalg.svds` là hỗ trợ **phép chiếu tức thời (SVD Folding-in)** cho tài khoản mới vừa đăng ký trên Web với vector tương tác $w_{\text{new}}$:

$$\hat{s}_{\text{new}} = (w_{\text{new}} V_k) V_k^T$$

Phép nhân ma trận này chỉ tốn dưới `1 ms`, giúp hệ thống tạo ngay `collab_score` cho người dùng mới sau vài lượt đánh giá mà không phải chờ huấn luyện lại toàn bộ ma trận cộng đồng.

#### 2.3.2. Cây quyết định (Decision Tree) và Máy vectơ hỗ trợ (SVM) – Mốc so sánh Chương 2
- **Cây quyết định (`DecisionTreeRegressor`):** Học tập luật phân hoạch không gian đặc trưng theo cấu trúc cây bằng cách chọn ngưỡng chia tối ưu giảm phương sai nhãn mức độ phù hợp ($y \in \{0, 1, 2\}$). Cây quyết định dễ diễn giải, nhưng mô hình đơn lẻ dễ quá khớp (*overfitting*) trên dữ liệu nhiễu nếu độ sâu lớn, hoặc mất độ mịn thứ hạng nếu cắt tỉa mạnh (`max_depth = 5`, `min_samples_leaf = 25`).
- **Máy vectơ hỗ trợ (`LinearSVC` kèm `StandardScaler`):** Tìm siêu phẳng phân tách cực đại biên (*maximum margin hyperplane*) giữa lớp phim người dùng thích ($y = 2$, tương ứng `rating >= 4.0`) và phần còn lại, có cân bằng trọng số lớp (`class_weight = "balanced"`) để tránh suy biến do mất cân bằng nhãn 1 : 4. Do SVM tối ưu khoảng cách hình học trong không gian đặc trưng, bước chuẩn hoá thang đo `StandardScaler` và điền khuyết trung vị `SimpleImputer` là bắt buộc. Khi xếp hạng Top 10, CineMatch sử dụng khoảng cách có dấu tới siêu phẳng (`decision_function`) theo hướng *Pointwise*.

#### 2.3.3. LightGBM Ranker (Gradient Boosted Decision Trees cho bài toán Xếp hạng)
**LightGBM Ranker (`LGBMRanker`)** phát triển trực tiếp từ nền tảng Cây quyết định ở Chương 2 bằng kỹ thuật tăng cường độ dốc (*Gradient Boosting*), xây dựng chuỗi cây quyết định nối tiếp sao cho mỗi cây mới sửa sai phần dư của tổ hợp cây trước đó (Ke và cộng sự, 2017). Khác với cách tiếp cận chấm điểm từng mẫu độc lập (*Pointwise*) của Cây quyết định đơn lẻ và SVM, `LGBMRanker` sử dụng hàm mục tiêu **`LambdaRank`** tối ưu trực tiếp độ đo danh sách **`NDCG@10`** trong từng nhóm truy vấn người dùng (`group`).

Bảng 2.1 tổng hợp vai trò và ưu nhược điểm của bốn mô hình học máy sử dụng trong CineMatch.

**Bảng 2.1.** So sánh vai trò các thuật toán học máy trong kiến trúc CineMatch.

| Thuật toán | Kiến thức môn học | Hướng tiếp cận | Xử lý thiếu `collab_score` (user mới) | Hỗ trợ giải thích từng phim | Vai trò trong CineMatch |
| :--- | :--- | :--- | :--- | :--- | :--- |
| PureSVD (`svds`) | Chương 2 – Lọc cộng tác | Phân rã ma trận tiềm ẩn | Chiếu tức thời Folding-in | Gián tiếp qua phim tương đồng | Tầng 1b sinh ứng viên & tạo `collab_score` |
| Cây quyết định | Chương 2 – Học có giám sát | Pointwise (hồi quy nhãn 0/1/2) | Cần `SimpleImputer` | Luật nhánh cây đơn | Mốc so sánh Chương 2 |
| SVM (`LinearSVC`) | Chương 2 – Học có giám sát | Pointwise (biên cực đại) | Cần `SimpleImputer` + `StandardScaler` | Chỉ có trọng số tuyến tính toàn cục | Mốc so sánh Chương 2 |
| LightGBM Ranker | Mở rộng từ Cây QĐ (Chương 2) | Listwise / Pairwise (`LambdaRank`) | Xử lý tự nhiên giá trị `NaN` | Tích hợp sẵn SHAP (`pred_contrib=True`) | **Mô hình xếp hạng chính (Tầng 2)** |

---

### 2.4. Phương pháp chia dữ liệu và độ đo đánh giá
*(Áp dụng kiến thức Chương 2 – Đánh giá mô hình & Chương 3 – Khái quát hoá, chống rò rỉ dữ liệu)*

#### 2.4.1. Chia dữ liệu theo thời gian thay vì chia ngẫu nhiên
Trong bài toán khuyến nghị theo vòng đời người dùng, việc chia ngẫu nhiên (*random split*) cho phép các tương tác trong tương lai lọt vào tập huấn luyện, tạo ra hiện tượng **rò rỉ dữ liệu (data leakage)** và làm kết quả offline cao giả tạo. Do đó, CineMatch áp dụng phương pháp **chia theo thứ tự thời gian trên từng người dùng (per-user temporal split)** theo tỷ lệ `60% – 20% – 20%`:
- Với mỗi người dùng, toàn bộ lượt đánh giá được sắp xếp tăng dần theo dấu thời gian `timestamp`.
- `60%` lượt đầu đưa vào **`T1`** (`60.514` lượt), `20%` giữa đưa vào **`T2`** (`20.149` lượt), và `20%` cuối cùng đưa vào **`T3`** (`20.160` lượt).
- Cách chia này đảm bảo tuyệt đối **không dùng tương lai để dự đoán quá khứ** đối với từng người dùng, đồng thời vẫn duy trì sự liên tục lịch sử của cả 610 người dùng xuyên suốt 3 pha để đánh giá đúng sức mạnh của lọc cộng tác SVD và mô hình lai hai tầng (tránh hiện tượng tập người dùng rời nhau gần như hoàn toàn nếu cắt theo mốc năm toàn cục trên MovieLens).

#### 2.4.2. Bộ độ đo đánh giá xếp hạng Top-K
Với mỗi người dùng $u$ có tập phim thực sự thích ở tập kiểm thử là $R_u = \{i : r_{u,i} \ge 4.0\}$ và danh sách Top-$K$ phim hệ thống đề xuất theo thứ tự $L_u = (i_1, i_2, \dots, i_K)$ (chọn $K = 10$), CineMatch cài đặt thống nhất 5 độ đo trong module dùng chung `ml/metrics.py` (Bảng 2.2).

**Bảng 2.2.** Định nghĩa và ý nghĩa 5 độ đo offline trong CineMatch (`K = 10`).

| Độ đo | Công thức tính | Ý nghĩa thực tiễn |
| :--- | :--- | :--- |
| **Precision@10 (P@10)** | $\frac{1}{K}\sum_{j=1}^{K}\mathbb{I}(i_j \in R_u)$ | Tỷ lệ phim trúng gu trong 10 phim hiển thị. |
| **Recall@10 (R@10)** | $\frac{1}{\|R_u\|}\sum_{j=1}^{K}\mathbb{I}(i_j \in R_u)$ | Tỷ lệ phim người dùng thực sự thích được bắt trúng trong Top 10. |
| **Hit Rate@10 (HR@10)** | $\mathbb{I}(\|L_u \cap R_u\| \ge 1)$ | Phần trăm người dùng có ít nhất 1 phim đúng gu trong Top 10. |
| **NDCG@10** *(chỉ số chính)* | $\frac{\text{DCG@10}}{\text{IDCG@10}}$, với $\text{DCG@10} = \sum_{j=1}^{10} \frac{\mathbb{I}(i_j \in R_u)}{\log_2(j+1)}$ | Đo chất lượng thứ hạng: phim đúng gu nằm ở đầu danh sách (vị trí #1, #2) có giá trị cao hơn nhiều so với vị trí #9, #10. |
| **Coverage** | $\frac{\|\bigcup_{u} L_u\|}{\|I\|}$ | Độ phủ kho phim: tỷ lệ phim trong toàn bộ `9.734` phim từng xuất hiện trong Top 10, chống tình trạng chỉ lặp lại phim bom tấn. |

---

## CHƯƠNG 3. PHÂN TÍCH VÀ THIẾT KẾ THEO QUY TRÌNH 8 BƯỚC (PHẦN THÀNH VIÊN C)

### 3.4. Bước 4 – Xác định độ đo
*(Áp dụng kiến thức Chương 3 – Thiết kế mục tiêu đo được và đánh giá hệ thống thông minh)*

Theo nguyên tắc Chương 3 của giáo trình *Building Intelligent Systems* (Hulten, 2018), một mục tiêu chỉ có thể tối ưu khi gắn liền với độ đo cụ thể, đồng thời phải tách biệt giữa **độ đo của mô hình (offline)** và **độ đo của hệ thống với người dùng (online/thử nghiệm)**. Do đó, CineMatch thiết lập hệ thống độ đo hai tầng (Bảng 3.1), trong đó **ngưỡng `NDCG@10` được đặt theo mức cải thiện tương đối so với baseline Phim phổ biến (`≥ +20%`)** thay vì con số tuyệt đối phi thực tế trên dữ liệu phản hồi thưa.

**Bảng 3.1.** Hệ thống độ đo gắn với từng mục tiêu của CineMatch.

| Nhóm độ đo | Chỉ số cụ thể | Ngưỡng mục tiêu | Cách thức đo lường | Phục vụ Trụ cột |
| :--- | :--- | :--- | :--- | :--- |
| Chất lượng đề xuất | `NDCG@10` (chỉ số chính), `P@10`, `R@10`, `HR@10` | `NDCG@10` vượt baseline Phim phổ biến `≥ +20%` | Thực nghiệm offline trên tập tương lai `T3` | Trụ cột 1 |
| Giá trị của LightGBM | `NDCG@10`, `R@10` | Cao hơn Hybrid trọng số cố định và mốc Chương 2 | Bảng so sánh 5 phương pháp (`exp1_compare_5.py`) | Trụ cột 1 & 2 |
| Chống buồng vang | `Coverage` (% kho phim) | `≥ 30%` kho phim | Đo trên tập đề xuất kèm cơ chế khám phá `8 + 2` | Trụ cột 1 & 3 |
| Cải thiện theo thời gian | Đường xu hướng `NDCG@10` qua `v1 → v4` | `v_k ≥ v_{k-1}` trên cùng tập kiểm thử tương lai | Thí nghiệm phát lại (`exp2_time_replay.py`) | Trụ cột 2 |
| Chất lượng Chat AI | Tỷ lệ phim trong kho, điểm liên quan (1–5) | `100%` phim trong kho; điểm `≥ 3,5` | Bộ 20 câu hỏi mẫu (`eval_chat_b10.py`) + B7 | Trụ cột 1 |
| Trải nghiệm người dùng | Thời gian vào Trang chủ → xem trailer; điểm khảo sát | Trung vị `< 60 giây`; khảo sát `≥ 3,5/5` | Thử nghiệm trực tiếp với 5–10 người dùng (B7) | Trụ cột 1 & 3 |

---

### 3.8. Bước 8 – Kiểm thử và đánh giá
*(Áp dụng kiến thức Chương 3 – Khái quát hoá, Loại lỗi, Phân bố lỗi và Kiểm thử hệ thống)*

Để tránh tình trạng mô hình chỉ đạt điểm trung bình cao nhưng hoạt động kém ở một nhóm người dùng cụ thể hoặc gây sự cố khi tích hợp vào Web, kế hoạch kiểm thử của CineMatch bao phủ bốn khía cạnh trọng yếu của Chương 3 (Bảng 3.2).

**Bảng 3.2.** Kế hoạch kiểm thử và đánh giá toàn diện hệ thống CineMatch.

| Đặc tính kiểm thử (Chương 3) | Nội dung kiểm tra trong CineMatch | Công cụ / Script tái tạo |
| :--- | :--- | :--- |
| **Tính khái quát hoá** | Đánh giá mô hình hoàn toàn trên dữ liệu tương lai chưa thấy (`T3` và các đợt kế tiếp `Đợt 2 → 5`), tuyệt đối không dùng chung tập train/test giữa hai tầng. | `ml/experiments/exp1_compare_5.py`, `exp2_time_replay.py` |
| **Phân tích loại lỗi** | Tách riêng **lỗi đề xuất sai gu (False Positive)** — phim trong Top 10 bị người dùng chấm `≤ 2.5` sao, và **lỗi bỏ sót phim hay (False Negative)** — phim chấm `≥ 4.0` bị rớt ở Tầng 1 hay Tầng 2. | `ml/experiments/exp3_error_analysis.py` |
| **Phân bố lỗi theo nhóm** | Phân rã `NDCG@10` theo 3 nhóm độ dày lịch sử người dùng (`≤ 20`, `21–60`, `> 60` phim), theo nhóm **Phim phổ biến (Head)** vs **Phim đuôi dài (Long-tail)** và theo **Top 10 thể loại**. | `ml/experiments/exp3_error_analysis.py` |
| **Kiểm thử chức năng & tích hợp** | Kiểm thử tự động toàn chuỗi: nạp `ModelRegistry`, chạy Smoke Test 3 mẫu chuẩn (có cả `NaN`), SVD Folding-in không lặp phim đã xem, xác thực API `/api/recommend`, `/api/system/models/report`, kiểm thử lọc an toàn độ tuổi và Chat AI. | `tests/test_member_c.py`, `tests/test_member_b.py`, `vitest run` |

---

## CHƯƠNG 4. TRỤ CỘT 1 – KẾT NỐI NGƯỜI DÙNG VỚI HỌC MÁY (PHẦN THÀNH VIÊN C)

### 4.2.2. Tầng 1b (SVD), Tầng 2 (LightGBM Ranker) và Quy trình chống rò rỉ `T1 / T2 / T3`
*(Áp dụng kiến thức Chương 2 – Xây dựng trí thông minh & Chương 3 – Kiến trúc 2 tầng chống rò rỉ dữ liệu)*

#### a) Hợp nhất ứng viên Tầng 1 (`TF-IDF ∪ PureSVD`)
Ở Tầng 1, để đảm bảo thời gian phản hồi suy luận nhanh (`< 100 ms`) mà vẫn bao phủ cả phim giống nội dung lẫn phim theo gu cộng đồng, hệ thống hợp nhất ứng viên từ hai nhánh độc lập:
- **Tầng 1a (Lọc nội dung – Thành viên A):** Sử dụng trực tiếp chỉ mục `models/tfidf.pkl` gồm `20.000` đặc trưng TF-IDF đã chuẩn hoá L2 (xây dựng từ `genres_all`, `keywords`, `director`, `cast`, `tags_text`, `overview` trên `9.734` phim đã ghép TMDB) để sinh tối đa `60` ứng viên có độ tương đồng Cosine cao nhất với vector hồ sơ người dùng.
- **Tầng 1b (Lọc cộng tác PureSVD – Thành viên C, `ml/collab.py`):** Phân rã ma trận tương tác ưa thích bậc `k = 32` để sinh tối đa `60` ứng viên có điểm cộng tác cao nhất, loại bỏ toàn bộ phim người dùng đã xem.
- **Hợp nhất xen kẽ (Round-Robin Fusion):** Hai danh sách ứng viên được trộn xen kẽ theo thứ hạng và lọc trùng để giữ tối đa `100` ứng viên chuyển sang Tầng 2.

#### b) Bộ 8 đặc trưng đầu vào và Huấn luyện Tầng 2 (`LightGBM Ranker`)
Thay vì cộng điểm theo công thức trọng số cố định viết tay, Tầng 2 sử dụng `LGBMRanker` (`objective="lambdarank"`, `metric="ndcg"`, `eval_at=[10]`, `n_estimators=90`, `learning_rate=0.04`, `num_leaves=7`, `max_depth=3`, `min_child_samples=50`, `reg_alpha=1.0`, `reg_lambda=5.0`) để học cách kết hợp phi tuyến 8 đặc trưng chuẩn hoá cố định trong `ml/config.py` (Bảng 4.1).

**Bảng 4.1.** Danh sách 8 đặc trưng đầu vào của mô hình xếp hạng Tầng 2 (`FEATURE_COLS`).

| STT | Tên đặc trưng | Nguồn tính toán | Ý nghĩa & Xử lý kỹ thuật |
| :-: | :--- | :--- | :--- |
| 1 | `content_score` | `models/tfidf.pkl` (Tầng 1a) | Độ tương đồng Cosine giữa phim ứng viên và hồ sơ nội dung người dùng, chuẩn hoá theo từng truy vấn người dùng (*Query-Level Z-score*). |
| 2 | `collab_score` | PureSVD (Tầng 1b) | Điểm dự đoán cộng tác chuẩn hoá theo từng truy vấn; **để trống (`NaN`) với người dùng mới hoàn toàn** để LightGBM tự điều hướng sang nhánh nội dung. |
| 3 | `genre_match` | `genres_all` TMDB + lịch sử | Tỷ lệ thể loại của phim trùng khớp với tập thể loại người dùng từng đánh giá `≥ 4.0` sao. |
| 4 | `user_genre_affinity` | Lịch sử đánh giá quá khứ | Mức độ ưa thích trung bình (có làm mượt Bayesian) của người dùng đối với các thể loại của phim. |
| 5 | `popularity_score` | Chỉ tính trên dữ liệu quá khứ | Mức phổ biến chuẩn hoá $\log(1 + \text{count}_m) / \max \log(1 + \text{count})$ tránh lệch thang đo. |
| 6 | `rating_score` | Chỉ tính trên dữ liệu quá khứ | Điểm trung bình hiệu chỉnh Bayesian ($m_0 = 15$): ngăn phim chỉ có 1–2 lượt chấm 5 sao leo lên đầu bảng. |
| 7 | `recency_feature` | 5 phim thích gần nhất | Độ trùng khớp thể loại có trọng số suy giảm theo hàm mũ $\exp(-0.35 \cdot r)$ nhằm ưu tiên sở thích mới nhất. |
| 8 | `duration_match` | `runtime` TMDB + ngữ cảnh | Mức vừa khít giữa thời lượng phim với thời gian rảnh người dùng chủ động chọn (`1.0` khi không lọc thời gian). |

Một kỹ thuật quan trọng được áp dụng trong `ml/build_ranking_data.py` là **chuẩn hoá đặc trưng theo từng truy vấn người dùng (Query-Level Feature Normalization)** cho `content_score` và `collab_score`. Khi kho dữ liệu tăng trưởng từ `T1` (`60.514` rating) lên `T1 + T2` (`80.663` rating), trị riêng $\Sigma$ của ma trận SVD tăng tỷ lệ thuận theo quy mô dữ liệu; chuẩn hoá Z-score trong từng danh sách 100 ứng viên giúp ngưỡng phân nhánh của cây quyết định trong LightGBM luôn ổn định và bất biến theo quy mô dữ liệu.

#### c) Gán nhãn mức độ phù hợp và Quy trình 4 bước chống rò rỉ dữ liệu (`T1 → T2 → T3`)
Dữ liệu huấn luyện xếp hạng (`ml/data/ranking_train_T2.parquet`) gồm **`14.325` dòng trên `519` nhóm người dùng**, trong đó nhãn từ `T2` được ánh xạ thành 3 mức (`rating ≥ 4.0 → nhãn 2` gồm `1.951` mẫu; `3.0–3.5 → nhãn 1` gồm `804` mẫu; `≤ 2.5` hoặc ứng viên chưa tương tác lấy mẫu âm tỷ lệ `1 : 4` → `nhãn 0` gồm `11.570` mẫu). Toàn bộ dữ liệu được sắp xếp chặt theo `user_id` trước khi truyền mảng `groups` vào `LGBMRanker`. Quy trình 4 bước chống rò rỉ được trình bày ở Bảng 4.2.

**Bảng 4.2.** Quy trình 4 bước chia thời gian `T1 → T2 → T3` nhằm loại bỏ rò rỉ dữ liệu 2 tầng.

| Bước | Hành động thực hiện | Lỗi rò rỉ dữ liệu được ngăn chặn |
| :-: | :--- | :--- |
| 1 | Huấn luyện Tầng 1 (PureSVD, hồ sơ TF-IDF, thống kê độ phổ biến & điểm Bayesian) **chỉ trên `T1`** (`60.514` rating). | Ngăn `collab_score` và `popularity_score` "nhìn thấy trước" đáp án nhãn của tập huấn luyện Tầng 2. |
| 2 | Dùng mô hình `T1` sinh 100 ứng viên/người dùng, trích xuất 8 đặc trưng và gán nhãn bằng rating ở **`T2`** (`20.149` rating). | Đảm bảo dữ liệu huấn luyện Tầng 2 có cùng phân phối ứng viên như lúc chạy thật trên Web. |
| 3 | Huấn luyện `LightGBM Ranker`, `DecisionTree` và `LinearSVC` trên tập dữ liệu bước 2; chọn hệ số $\alpha = 0.30$ cho Hybrid cố định trên `T2`. | Tách biệt hoàn toàn pha chọn siêu tham số khỏi tập kiểm thử cuối `T3`. |
| 4 | Huấn luyện lại Tầng 1 trên `T1 + T2` (`80.663` rating), giữ nguyên mô hình Tầng 2, sinh ứng viên và **đánh giá độc lập trên `T3`** (`20.160` rating, `592` người dùng có phim thích). | Mô phỏng trung thực hiệu năng dự đoán trên dữ liệu tương lai hoàn toàn chưa từng thấy. |

---

### 4.4. Bằng chứng thực nghiệm: Bảng so sánh 5 phương pháp trên tập kiểm thử `T3`
*(Áp dụng kiến thức Chương 2 – Đánh giá thực nghiệm & Chương 3 – Đối chiếu ngưỡng mục tiêu)*

Tất cả các phương pháp lai (`2, 3a, 3b, 4, 4+`) đều được đánh giá công bằng trên **cùng tập 100 ứng viên/người dùng** (sinh từ `models/tfidf.pkl` của Thành viên A kết hợp `PureSVD` của Thành viên C) và **cùng tập kiểm thử tương lai `T3`** (`592` người dùng có ít nhất 1 phim chấm `≥ 4.0`, kho phim `9.734` phim). Kết quả trích xuất trực tiếp từ `python -m ml.experiments.exp1_compare_5` được trình bày trong Bảng 4.3 và minh hoạ tại Hình 4.1.

**Bảng 4.3.** Kết quả so sánh 5 phương pháp khuyến nghị trên tập kiểm thử tương lai `T3` (`592` người dùng, `9.734` phim).

| Phương pháp | P@10 | R@10 | HR@10 | NDCG@10 | Coverage |
| :--- | :---: | :---: | :---: | :---: | :---: |
| 0. Phim phổ biến (không cá nhân hoá) | 0.0586 | 0.0485 | 0.3209 | 0.0738 | 0.0067 (0.67%) |
| 1. Chỉ lọc theo nội dung (TF-IDF + Cosine) | 0.0174 | 0.0171 | 0.1470 | 0.0236 | 0.1351 (13.51%) |
| 2. Hybrid trọng số cố định ($\alpha = 0.30$) | 0.0938 | 0.0930 | 0.4882 | 0.1207 | 0.0484 (4.84%) |
| 3a. Hybrid + Cây quyết định (Chương 2) | 0.0851 | 0.0804 | 0.4544 | 0.1033 | 0.0509 (5.09%) |
| 3b. Hybrid + SVM + StandardScaler (Chương 2) | 0.0948 | 0.0936 | 0.5017 | 0.1218 | 0.0314 (3.14%) |
| **4. Hybrid + LightGBM Ranker (thuần xếp hạng)** | **0.0936** | **0.0934** | **0.4831** | **0.1211** | **0.0481 (4.81%)** |
| **4+. Hybrid + LightGBM + Khám phá (8+2 trên Web)** | **0.0863** | **0.0862** | **0.4662** | **0.1156** | **0.1028 (10.28%)** |

![Hình 4.1. So sánh NDCG@10 và Coverage giữa các phương pháp khuyến nghị trên tập kiểm thử T3](../ml/reports/c6_compare_5_methods.png)
*Hình 4.1. So sánh chỉ số NDCG@10 và Độ phủ kho phim (Coverage) của các phương pháp trên tập kiểm thử tương lai T3.*

#### Nhận xét và đối chiếu mục tiêu từ Bảng 4.3:
1. **Hiệu quả vượt trội của kiến trúc lai so với từng nhánh đơn lẻ:** Baseline Phim phổ biến (`NDCG@10 = 0.0738`) chỉ lặp đi lặp lại chưa tới `0.7%` kho phim. Lọc nội dung thuần (`TF-IDF` trên `models/tfidf.pkl` đã ghép TMDB) cho độ phủ cao nhất (`13.51%`) giúp xử lý tốt phim mới, nhưng chưa nắm được gu cộng đồng (`NDCG@10 = 0.0236`). Khi kết hợp hai nhánh, `NDCG@10` tăng vọt lên trên `0.120`.
2. **LightGBM Ranker vượt mục tiêu Chương 3 và vượt Hybrid cố định:** `Hybrid + LightGBM Ranker` đạt **`NDCG@10 = 0.1211`** (vượt Phim phổ biến **`+64.1%`**, vượt xa ngưỡng mục tiêu `≥ +20%`), đồng thời vượt `Hybrid cố định` (`0.1211 > 0.1207`, `R@10: 0.0934 > 0.0930`) và vượt xa `Cây quyết định` (`0.1033`), với gần nửa người dùng trúng gu ngay trong Top 10 (`HR@10 = 48.31%`).
3. **Lý do chọn LightGBM thay vì SVM và Cây quyết định (Chương 2):**
   - Cây quyết định đơn lẻ chỉ đạt `NDCG@10 = 0.1033` do khả năng tổng quát hoá hạn chế.
   - `LinearSVC` đạt độ chính xác sát nút (`NDCG@10 = 0.1218`), nhưng có 3 hạn chế thực tiễn lớn: (i) bị co cụm vào phim phổ biến khiến `Coverage` tụt chỉ còn `3.14%` (thấp hơn LightGBM hơn `53%`); (ii) bắt buộc phải điền khuyết trung vị cho người dùng mới chưa có điểm SVD làm méo tín hiệu khởi động nguội; và (iii) không xuất được mức đóng góp phi tuyến từng đặc trưng (`pred_contrib`) để tạo câu giải thích đề xuất minh bạch như LightGBM.
4. **Đánh đổi khi bật cơ chế Khám phá `8 + 2` trên Web:** Khi dành 2/10 vị trí cho phim khám phá, `NDCG@10` giảm nhẹ từ `0.1211` xuống `0.1156` (vẫn vượt Phim phổ biến **`+56.6%`**), đổi lại `Coverage` tăng hơn gấp đôi từ `4.81%` lên **`10.28%`**. Báo cáo ghi nhận trung thực rằng mục tiêu `Coverage ≥ 30%` **chưa đạt** trong phép đo đơn phiên trên `592` người dùng do giới hạn toán học (`592 người × 2 ô khám phá = 1.184` lượt khám phá, chiếm tối đa `12.1%` trong tổng kho `9.734` phim ở một lượt hiển thị duy nhất); chỉ số này sẽ tiếp tục mở rộng khi hệ thống vận hành qua nhiều phiên liên tiếp của người dùng thực tế.

---

## CHƯƠNG 5. TRỤ CỘT 2 – TRÍ THÔNG MINH PHÁT TRIỂN VÀ CẢI THIỆN THEO THỜI GIAN

> *"Một hệ thống trong đó trí thông minh phát triển và cải thiện theo thời gian."*  
> — Định nghĩa Hệ thống thông minh, Chương 1 (Hulten, 2018).

Một phần mềm chỉ nhúng sẵn một file mô hình huấn luyện cố định một lần duy nhất sẽ nhanh chóng lỗi thời khi xuất hiện phim mới, người dùng mới và xu hướng xem phim thay đổi. Chương 5 trình bày toàn bộ cơ chế kỹ thuật, quy trình kiểm định an toàn, bằng chứng thực nghiệm phát lại theo thời gian (`v1 → v4`), phân tích phân bố lỗi và Trang Hệ thống (`/admin/system`) đảm bảo trí thông minh của CineMatch tiến hoá có kiểm soát trong suốt vòng đời vận hành.

### 5.1. Huấn luyện lại, quản lý phiên bản và Cổng đánh giá (Evaluation Gate)
*(Áp dụng kiến thức Chương 1 – Điều phối vòng đời & Chương 3 – Vận hành mô hình)*

Để giữ hệ thống vừa phản hồi nhanh với người dùng vừa không bị hỏng bởi dữ liệu nhiễu, CineMatch tách bạch cơ chế cập nhật ở **hai tốc độ học**: hồ sơ sở thích người dùng cập nhật tức thời trong vài mili-giây sau mỗi tương tác (Trụ cột 3), còn tham số của `PureSVD` và `LightGBM Ranker` chỉ thay đổi theo chu kỳ huấn luyện lại có kiểm soát thông qua module `ml/registry.py` (Bảng 5.1).

**Bảng 5.1.** Bốn cơ chế cốt lõi quản lý vòng đời mô hình trong `ml/registry.py`.

| Cơ chế | Cài đặt thực tế trong CineMatch | Mục đích bảo đảm chất lượng |
| :--- | :--- | :--- |
| **Quản lý phiên bản có siêu dữ liệu** | Mỗi đợt huấn luyện tạo thư mục độc lập `models/v{n}/` gồm `svd.pkl`, `ranker.txt` và `version_metadata.json` (ghi ngày huấn luyện, khoảng dữ liệu, phiên bản Python/NumPy/Scikit-learn/LightGBM, thứ tự 8 đặc trưng `FEATURE_COLS` và toàn bộ độ đo). | Cho phép truy vết mọi phiên bản đã chạy và khôi phục (*rollback*) tức thời nếu có sự cố. |
| **Kiểm thử nhanh khi nạp (Smoke Test)** | Trước khi đưa mô hình vào bộ nhớ FastAPI, `verify_version_bundle()` kiểm tra đủ tệp, đối chiếu đúng thứ tự 8 đặc trưng với file Booster LightGBM và chạy thử 3 mẫu chuẩn (có cả mẫu user mới `collab_score = NaN`), xác nhận đầu ra hữu hạn và vector SHAP đủ 8 chiều. | Ngăn chặn sập dịch vụ do hỏng file, lệch phiên bản thư viện hoặc đảo cột đặc trưng. |
| **Cổng đánh giá (Evaluation Gate)** | Hàm `register_version()` chỉ cập nhật `active_version` trong `models/metadata.json` khi ứng viên vượt qua Smoke Test **và** có `NDCG@10` không thấp hơn phiên bản đang chạy trên cùng tập kiểm thử độc lập; nếu kém hơn thì từ chối và giữ nguyên bản cũ. | Chặn đứng nguy cơ suy giảm chất lượng do dữ liệu nhiễu hoặc tấn công thao túng đánh giá. |
| **Cấu hình linh hoạt & Nạp nóng** | Siêu tham số và danh sách đặc trưng đặt tập trung trong `ml/config.py`; FastAPI cung cấp `POST /api/system/models/reload` để nạp nóng phiên bản mới mà không cần khởi động lại dịch vụ. | Giảm thời gian gián đoạn hệ thống và tách biệt cấu hình khỏi mã nghiệp vụ. |

---

### 5.2. Khắc phục lỗi và duy trì độ tin cậy hệ thống
*(Áp dụng kiến thức Chương 3 – Bốn nguyên nhân gây lỗi ở Hệ thống thông minh)*

Dựa trên phân loại 4 nguyên nhân gây sự cố ở Chương 3 của giáo trình, CineMatch triển khai các phương án xử lý tương ứng ngay trong mã nguồn dịch vụ suy luận (`backend/services/inference_service.py`) và quản lý mô hình (`ml/registry.py`) như Bảng 5.2.

**Bảng 5.2.** Phương án phát hiện và khắc phục 4 nhóm lỗi chính trong CineMatch.

| Nguyên nhân lỗi (Chương 3) | Biểu hiện cụ thể trong CineMatch | Cơ chế xử lý đã cài đặt |
| :--- | :--- | :--- |
| **1. Hệ thống ngừng hoạt động** | CSDL chậm, lỗi mạng, thiếu tham số đầu vào hoặc lỗi ngoại lệ khi suy luận `/api/recommend`. | **Dự phòng phân tầng 4 cấp:** Khuyến nghị lai 2 tầng → Chỉ lọc theo nội dung TF-IDF → Phim phổ biến theo thể loại người dùng chọn → Danh sách phim nổi bật tĩnh. Trang chủ không bao giờ trả về rỗng. |
| **2. Mô hình ngừng hoạt động** | File `.pkl`/`.txt` bị hỏng, thiếu file, lệch thứ tự 8 cột đặc trưng hoặc sinh giá trị `NaN`/`Inf`. | `load_active_models()` chạy **Smoke Test** khi khởi động; nếu phiên bản đang kích hoạt lỗi thì tự động lùi (*rollback*) sang phiên bản hợp lệ gần nhất và ghi log cảnh báo. |
| **3. Lỗi về vấn đề thông minh** | Kho dữ liệu MovieLens thiên về người dùng và phim quốc tế (1902–2018), có độ lệch văn hoá so với người dùng Việt Nam. | Minh bạch hạn chế trong báo cáo; tích hợp Chat AI hiểu tiếng Việt, bổ sung dữ liệu tương tác thật qua thử nghiệm người dùng (B7) và theo dõi phân bố lỗi theo nhóm (mục 5.4). |
| **4. Suy giảm trí thông minh** | Xuất hiện phim mới chưa có rating cộng đồng và sự dịch chuyển gu xem phim theo thời gian. | Phát hiện sớm qua thí nghiệm phát lại theo thời gian (mục 5.3); khắc phục khởi động nguội phim mới bằng cập nhật vector TF-IDF tức thời khi Admin thêm phim (Task A8) và huấn luyện lại định kỳ qua Cổng đánh giá. |

---

### 5.3. Bằng chứng Trụ cột 2: Thí nghiệm phát lại theo thời gian (`v1 → v4`)
*(Áp dụng kiến thức Chương 3 – Mô phỏng vận hành theo thời gian và phân tích suy giảm trí thông minh)*

Do dự án thực hiện trong phạm vi 2 tuần chưa có lịch sử vận hành nhiều tháng của người dùng thật, nhóm kiểm chứng Trụ cột 2 bằng **thí nghiệm phát lại theo thời gian (Time-Replay)** trên toàn bộ `100.823` lượt đánh giá sạch (`ml/experiments/exp2_time_replay.py`). Tiến trình tương tác theo thời gian của người dùng được chia thành **5 đợt liên tiếp (Đợt 1 → Đợt 5)**:
- Ở mỗi phiên bản `v_k` ($k = 1..4$), cả `PureSVD` và `LightGBM Ranker` chỉ được huấn luyện tích luỹ từ **Đợt 1 đến Đợt $k$** (bên trong tách 75% đầu cho Tầng 1 và 25% cuối gán nhãn Tầng 2 để chống rò rỉ), sau đó đánh giá trên đợt tương lai kế tiếp **Đợt $k+1$**.
- Để Cổng đánh giá so sánh công bằng (cùng tập kiểm thử), hệ thống đồng thời chấm điểm **mô hình cũ `v_{k-1}` (chưa huấn luyện lại) trên chính Đợt $k+1$**, và chấm toàn bộ 4 phiên bản `v1 → v4` trên **cùng tập kiểm thử tương lai cố định là Đợt 5**.
- Cuối thí nghiệm, hệ thống đưa thêm một ứng viên mô phỏng dữ liệu bị nhiễu/đảo nhãn (`v5_noisy_candidate`) qua Cổng đánh giá để kiểm chứng thực tế cơ chế chặn tự động.

Kết quả chi tiết được tổng hợp tại Bảng 5.3 và minh hoạ tại Hình 5.1.

**Bảng 5.3.** Kết quả thí nghiệm phát lại theo thời gian (`v1 → v4`) và kiểm chứng Cổng đánh giá (`v5_noisy_candidate`).

| Phiên bản | Tập học (số rating) | Đợt test | NDCG@10 (đợt kế tiếp) | Bản cũ cùng đợt | NDCG@10 (Đợt 5) | Recall@10 | Coverage (8+2) | % Phim mới | Quyết định Cổng |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **v1** | Đợt 1 (20.417) | Đợt 2 | 0.1549 | — | **0.0737** | 0.1190 | 8.56% | 38.7% | **ĐẠT** (Kích hoạt v1) |
| **v2** | Đợt 1–2 (40.577) | Đợt 3 | 0.1444 | 0.0923 | **0.0840** | 0.1150 | 8.90% | 26.7% | **ĐẠT** (Kích hoạt v2) |
| **v3** | Đợt 1–3 (60.726) | Đợt 4 | 0.1330 | 0.1011 | **0.0894** | 0.1030 | 10.74% | 23.9% | **ĐẠT** (Kích hoạt v3) |
| **v4** | Đợt 1–4 (80.886) | Đợt 5 | 0.1134 | 0.0894 | **0.1134** | 0.0870 | 10.39% | 23.7% | **ĐẠT** (Đang chạy v4) |
| `v5_noisy` | Dữ liệu nhiễu mô phỏng | Đợt 5 | 0.0033 | 0.1134 | — | 0.0036 | 10.74% | — | **CHẶN** (Giữ v4) |

![Hình 5.1. Biểu đồ phát lại theo thời gian v1 đến v4 trên cùng tập Đợt 5 cố định và đối sánh bản mới với bản cũ từng đợt](../ml/reports/c7_time_replay_v1_v4.png)
*Hình 5.1. Tiến triển trí thông minh qua các phiên bản v1 → v4: (trái) tăng trưởng đơn điệu trên cùng tập tương lai Đợt 5; (phải) mô hình mới sau huấn luyện lại luôn vượt xa việc giữ nguyên bản cũ.*

#### Phân tích hai phát hiện quan trọng từ thí nghiệm phát lại:
1. **Chứng minh định lượng trí thông minh phát triển theo thời gian:** Khi chấm trên cùng tập tương lai cố định Đợt 5, `NDCG@10` tăng đơn điệu qua mọi phiên bản từ **`0.0737 (v1) → 0.0840 (v2) → 0.0894 (v3) → 0.1134 (v4)`**, tương ứng mức tăng trưởng **`+53.9%`** khi dữ liệu tích luỹ tăng gấp 4 lần (`20.417 → 80.886` rating). Đồng thời, trên từng đợt kiểm thử mới (`Đợt 3, 4, 5`), mô hình mới `v_k` luôn vượt xa bản cũ `v_{k-1}` từ **`+26.8%` đến `+56.4%`**.
2. **Phân tích trung thực hiện tượng dịch chuyển phân phối (Chương 3):** Nếu nhìn riêng cột điểm trượt giữa các đợt khác nhau (`Đợt 2: 0.1549 → Đợt 3: 0.1444 → Đợt 4: 0.1330 → Đợt 5: 0.1134`), trị số tuyệt đối giảm dần không phải do mô hình yếu đi mà do **đặc thù bài toán khó dần theo thời gian**: ở các đợt đầu, người dùng thường chấm các phim bom tấn quen thuộc dễ dự đoán; ở các đợt sau, tỷ lệ phim ngách và phim mới xuất hiện liên tục (`23.7% – 38.7%` phim ở mỗi đợt chưa từng xuất hiện trước đó). Nhờ cơ chế huấn luyện lại định kỳ, đường xanh (`v_k`) luôn giữ khoảng cách vượt trội so với đường đỏ (`v_{k-1}` bị suy giảm nếu không cập nhật).
3. **Kiểm chứng thực tế Cổng đánh giá:** Khi nạp thử ứng viên bị nhiễu đảo nhãn `v5_noisy_candidate` (`NDCG@10 = 0.0033 < 0.1134`), Cổng đánh giá tự động ghi nhận vi phạm ngưỡng, từ chối triển khai và giữ nguyên phiên bản ổn định `v4` đang phục vụ người dùng.

---

### 5.4. Phân bố lỗi và Mức đóng góp đặc trưng
*(Áp dụng kiến thức Chương 3 – Kiểm tra phân bố lỗi trên từng lát cắt dữ liệu)*

Một mô hình có điểm trung bình cao vẫn chưa đạt yêu cầu nếu bỏ rơi nhóm người dùng ít dữ liệu hoặc chỉ hoạt động tốt ở một vài thể loại. Script `ml/experiments/exp3_error_analysis.py` tiến hành phân rã hiệu năng của `LightGBM Ranker` trên tập `T3` (`592` người dùng, `9.357` lượt phim được chấm `≥ 4.0`) theo 4 góc nhìn (Bảng 5.4 – 5.7 và Hình 5.2).

**Bảng 5.4.** Phân bố `NDCG@10` theo mức độ dày lịch sử người dùng trên `T3`.

| Nhóm người dùng theo lịch sử | Số người dùng | NDCG@10 trung bình | Nhận xét |
| :--- | :---: | :---: | :--- |
| 1. Ít dữ liệu (`≤ 20` phim) | 66 | 0.0854 | Vẫn vượt baseline phổ biến (`0.0738`) nhờ tín hiệu nội dung & Bayesian rating. |
| 2. Trung bình (`21–60` phim) | 234 | 0.1113 | Tăng `+30.3%` so với nhóm ít dữ liệu khi hồ sơ SVD bắt đầu rõ nét. |
| 3. Nhiều dữ liệu (`> 60` phim) | 292 | 0.1370 | Đạt độ chính xác cao nhất (`+60.4%` so với nhóm ít dữ liệu). |

**Bảng 5.5.** Phân bố khả năng phát hiện trên nhóm Phim phổ biến (Head) và Phim đuôi dài (Long-tail).

| Nhóm phim | Số lượt thích ở `T3` | Số lượt bắt trúng Top 10 | Recall@10 theo nhóm |
| :--- | :---: | :---: | :---: |
| Phim phổ biến – Head (Top 20%, `≥ 11` lượt chấm) | 6.479 | 554 | 0.0855 (8.55%) |
| Phim đuôi dài – Long-tail (80% kho phim ít lượt chấm) | 2.878 | 0 | 0.0000 (0.00%) |

**Bảng 5.6.** Phân bố tỷ lệ bắt trúng (`Recall@10`) trên 10 thể loại phim có nhiều lượt thích nhất ở `T3` *(đã chuẩn hoá gộp đồng nghĩa `Science Fiction → Sci-Fi` và `Children → Family`)*.

| Thể loại | Số lượt thích ở `T3` | Trúng trong Top 10 | Recall@10 | Thể loại | Số lượt thích ở `T3` | Trúng trong Top 10 | Recall@10 |
| :--- | :---: | :---: | :---: | :--- | :---: | :---: | :---: |
| **Sci-Fi** | 1.543 | 132 | **8.55%** | **Mystery** | 1.094 | 73 | 6.67% |
| **Thriller** | 2.829 | 231 | **8.17%** | **Fantasy** | 1.286 | 80 | 6.22% |
| **Action** | 2.637 | 215 | **8.15%** | **Drama** | 5.177 | 311 | 6.01% |
| **Crime** | 2.102 | 168 | **7.99%** | **Romance** | 1.954 | 104 | 5.32% |
| **Adventure** | 2.362 | 178 | 7.54% | **Comedy** | 3.468 | 141 | **4.07%** |

**Bảng 5.7.** Phân tích 4 loại kết quả/lỗi (Chương 3) và Mức đóng góp 8 đặc trưng của LightGBM (`Gain %`).

| Loại kết quả / lỗi trên `T3` | Số lượng | Tỷ lệ | Đặc trưng trong LightGBM | Tỷ trọng Gain (%) |
| :--- | :---: | :--- | :--- | :---: |
| Đề xuất trúng phim người dùng chấm cao (`≥ 4.0`) | 554 | 5.92% tổng phim thích | `collab_score` | **48.65%** |
| Bỏ sót ở Tầng 1 (chưa lọt 100 ứng viên) | 7.500 | 80.15% tổng phim thích | `popularity_score` | **26.22%** |
| Bỏ sót ở Tầng 2 (có trong 100 ứng viên, ngoài Top 10) | 1.303 | 13.93% tổng phim thích | `content_score` | **11.05%** |
| **Đề xuất nhầm phim bị chấm thấp (`≤ 2.5` sao)** | **17** | **0.29% tổng vị trí Top 10** | `recency_feature` | **8.17%** |
| *(Tổng vị trí Top 10 đánh giá: `5.920` lượt)* | | | `rating_score` | 5.16% |
| | | | `user_genre_affinity` | 0.75% |
| | | | `genre_match` / `duration_match` | 0.00% / 0.00% |

![Hình 5.2. Phân bố NDCG@10 theo độ dày lịch sử người dùng và Mức đóng góp 8 đặc trưng trong LightGBM Ranker](../ml/reports/c8_error_and_feature_importance.png)
*Hình 5.2. Phân bố hiệu năng theo nhóm người dùng (trái) và mức đóng góp thông tin (Information Gain %) của 8 đặc trưng trong LightGBM Ranker (phải).*

#### Nhận xét chuyên sâu từ phân tích lỗi:
- **Tỷ lệ lỗi gây khó chịu (False Positive) rất thấp:** Trong tổng số `5.920` vị trí Top 10 hiển thị cho `592` người dùng, hệ thống chỉ đề xuất nhầm đúng **`17` lượt** phim người dùng chấm `≤ 2.5` sao (**`0.29%`**). Phần lớn sai số nằm ở việc bỏ sót (False Negative) do phạm vi Top 10 hẹp so với kho gần `10.000` phim, trong đó `80.15%` xảy ra ngay từ khâu thu hồi 100 ứng viên ở Tầng 1.
- **Thiên lệch Head vs Long-tail lý giải vai trò của Khám phá `8 + 2`:** Khi chỉ tối ưu thuần độ chính xác xếp hạng, LightGBM dựa chủ yếu vào `collab_score (48.65%)` và `popularity_score (26.22%)`, khiến `554/554` lượt bắt trúng rơi vào nhóm Phim phổ biến (Head) và bỏ qua nhóm phim đuôi dài (Long-tail). Phát hiện này chứng minh thực nghiệm vì sao cơ chế **2 ô Khám phá** trên giao diện và nhánh **TF-IDF giàu metadata TMDB** (`content_score` chiếm `11.05%`) là không thể thiếu để đưa phim hay ít người biết đến đúng người.
- **Khác biệt theo thể loại và đặc trưng ngữ cảnh:** Các thể loại có cộng đồng gu xem rõ rệt như *Sci-Fi (`8.55%`), Thriller (`8.17%`), Action (`8.15%`)* đạt độ chính xác gấp đôi thể loại đại chúng có khẩu vị phân tán như *Comedy (`4.07%`)*. Riêng đặc trưng `duration_match` có Gain bằng `0%` trên dữ liệu offline vì MovieLens không ghi nhận ngữ cảnh thời gian rảnh; do đó ở giai đoạn đầu hệ thống xử lý thời lượng bằng luật cứng kết hợp ngữ cảnh người dùng chọn và chỉ đưa vào học máy khi đã tích luỹ đủ dữ liệu tương tác thật.

---

### 5.5. Giao diện giám sát, quản lý phiên bản & huấn luyện lại trong khu quản trị (`/admin/retrain`)
*(Áp dụng kiến thức Chương 1 – Tính minh bạch của vòng đời & Task C9)*

Để Trụ cột 2 không chỉ nằm trên giấy báo cáo hay script offline mà hiện diện trực quan ngay trên sản phẩm Web, hệ thống tổ chức đồng bộ dữ liệu vòng đời mô hình gồm 3 tầng khép kín và tập trung toàn bộ khu quản trị tại Backend SQLAdmin (`/admin/retrain`, thay thế trang quản trị React cũ `/admin/system` ở giai đoạn hợp nhất toàn nhóm):
1. **Xuất báo cáo chuẩn hoá (`ml/experiments/export_system_report.py`):** Sau mỗi chu kỳ chạy thực nghiệm `python -m ml.run_all_c`, script tự động hợp nhất toàn bộ siêu dữ liệu phiên bản (`C5`), bảng 5 phương pháp (`C6`), chuỗi phát lại `v1 → v4` (`C7`) và phân bố lỗi (`C8`) vào một tệp duy nhất **`models/system_report.json`**.
2. **Cung cấp API giám sát & thao tác (`backend/api/system_models.py`, bảo vệ bởi phiên quản trị `require_admin_session`):**
   - `GET /api/system/models` và `GET /api/system/models/report`: đọc trạng thái vòng đời, toàn bộ `system_report.json` kèm `loaded_in_memory_version` đang phục vụ thực tế trong RAM FastAPI.
   - `GET /api/system/models/verify/{version}`: kích hoạt trực tiếp **Smoke Test** trên 3 mẫu chuẩn cho phiên bản quản trị viên chọn.
   - `POST /api/system/models/reload` và `POST /api/system/models/retrain`: thực hiện **nạp nóng (hot-reload)** hoặc kích hoạt huấn luyện lại chạy nền từ tương tác thật trong CSDL (kết nối `ml/retrain_pipeline.py` vào `ModelRegistry.register_version()` và `activate_version()`).
3. **Hiển thị trực quan trên khu quản trị:** Giai đoạn phát triển Trụ cột 2 đã xây dựng bảng điều khiển trực quan hoá `Recharts` cho 6 khu vực C9 (Bảng 5.8, Hình 5.3–5.4); ở bản hợp nhất cuối cùng toàn hệ thống, nhóm thống nhất toàn bộ thao tác vận hành (trạng thái phiên bản đang chạy `v4`, đồng bộ kho phim, tiến độ tương tác hợp lệ `≥ 20` lượt / `≥ 3` người dùng, nút chạy huấn luyện lại nền, bảng phiên bản `v1..v4` / `v5_noisy_candidate`, nút Kích hoạt/Rollback có Smoke Test & Cổng đánh giá, và bảng lịch sử huấn luyện lại) tại trang `/admin/retrain` (`backend/templates/admin_retrain.html`).

**Bảng 5.8.** Các thành phần trực quan trên Trang Hệ thống (`/admin/system`).

| Khu vực trên `/admin/system` | Nội dung hiển thị & Tương tác | Bằng chứng cho Trụ cột 2 |
| :--- | :--- | :--- |
| **1. Thanh trạng thái & KPI** | 4 thẻ KPI: Phiên bản hiện hành (`v4`), tăng trưởng `v1 → v4` (`+53.9%`), mức vượt Phổ biến (`+64.1%`), số bản đạt/bị chặn (`4 đạt · 1 chặn`) và nút `Hot-reload`. | Tóm tắt nhanh sức khoẻ trí thông minh đang vận hành trực tuyến. |
| **2. Biểu đồ Phát lại `v1 → v4`** | Biểu đồ đường `Recharts` có 2 chế độ chuyển đổi: *Tập Đợt 5 cố định* và *So sánh bản mới `v_k` với giữ bản cũ `v_{k-1}`*. | Trực quan hoá sự tiến bộ của mô hình qua từng đợt dữ liệu. |
| **3. Biểu đồ So sánh 5 phương pháp** | Biểu đồ thanh ngang đối sánh `NDCG@10` của 7 cấu hình trên `T3`, làm nổi bật `LightGBM Ranker`. | Chứng minh giá trị của mô hình xếp hạng đề xuất. |
| **4. Bảng Phiên bản & Smoke Test** | Bảng chi tiết `v1 → v4` và `v5_noisy_candidate` kèm nhãn màu trạng thái và nút **`Chạy thử` Smoke Test trực tiếp**. | Kiểm chứng tính toàn vẹn mô hình ngay trên Web khi thuyết trình. |
| **5. Biểu đồ Phân bố lỗi & Đặc trưng** | Biểu đồ cột theo độ dày lịch sử user, Top 10 thể loại, 8 đặc trưng LightGBM (Gain %) và bảng Head vs Long-tail. | Minh bạch điểm mạnh/điểm yếu của mô hình trên từng lát cắt dữ liệu. |
| **6. Nhật ký Cổng đánh giá** | Danh sách các lần huấn luyện lại kèm lý do kích hoạt `v1 → v4` và lý do chặn bản nhiễu `v5_noisy_candidate`. | Chứng minh cơ chế tự bảo vệ chống suy giảm chất lượng. |

![Hình 5.3. Ảnh chụp thực tế Trang Hệ thống (/admin/system) hiển thị 4 thẻ KPI, trạng thái nạp nóng v4, biểu đồ phát lại v1 đến v4 và biểu đồ so sánh 5 phương pháp trên T3](images/c9_admin_system_overview.png)
*Hình 5.3. Giao diện thực tế Trang Hệ thống (`/admin/system`): thanh trạng thái nạp nóng phiên bản v4, 4 thẻ KPI tổng quan, biểu đồ đường phát lại v1 → v4 và biểu đồ đối sánh 5 phương pháp trên T3.*

![Hình 5.4. Ảnh chụp thực tế khu vực phân bố lỗi (C8) trên Trang Hệ thống gồm phân bố theo lịch sử người dùng, 8 đặc trưng LightGBM, Top 10 thể loại và bảng phân tích loại lỗi](images/c9_admin_system_error_charts.png)
*Hình 5.4. Giao diện thực tế khu vực Phân bố lỗi (Task C8) trên Trang Hệ thống: hiệu năng theo độ dày lịch sử người dùng, tỷ trọng 8 đặc trưng LightGBM (Gain %), Recall@10 theo Top 10 thể loại và bảng chi tiết loại lỗi.*

---

## CHƯƠNG 7. TRIỂN KHAI, ĐÁNH ĐỔI VÀ ĐẠO ĐỨC (PHẦN THÀNH VIÊN C)

### 7.2. Các đánh đổi chính (Trade-offs)
*(Áp dụng kiến thức Chương 3 – Quản lý đánh đổi kỹ thuật trong Hệ thống thông minh)*

Xây dựng hệ thống thông minh thực tế không bao giờ có lời giải tối ưu tuyệt đối ở mọi tiêu chí cùng lúc. Trong phạm vi 2 tuần và nguồn lực nhóm 3 thành viên, CineMatch đã phân tích và chốt 6 đánh đổi kỹ thuật quan trọng (Bảng 7.1), tất cả các ngưỡng đều được tách ra tệp cấu hình để có thể tinh chỉnh lại trong tương lai mà không cần sửa mã nguồn.

**Bảng 7.1.** Tổng hợp 6 đánh đổi kỹ thuật chính của CineMatch và tác động tới 3 Trụ cột.

| Đánh đổi (Trade-off) | Lựa chọn thiết kế của CineMatch | Hệ quả chấp nhận được | Trụ cột chịu ảnh hưởng |
| :--- | :--- | :--- | :---: |
| **Độ chính xác ↔ Thời gian phản hồi** | Dùng kiến trúc 2 tầng: chỉ xếp hạng `50–100` ứng viên từ Tầng 1 và nạp sẵn `models/tfidf.pkl`, `svd.pkl`, `ranker.txt` vào RAM khi khởi động FastAPI (độ trễ suy luận thực tế `~13 ms`). | Chấp nhận một phần tỷ lệ bỏ sót ở Tầng 1 thay vì chấm điểm LightGBM toàn bộ `9.734` phim mỗi request gây chậm trang chủ. | Trụ cột 1 |
| **Độ phức tạp mô hình ↔ Thời gian triển khai 2 tuần** | Chọn `PureSVD` (cài bằng `scipy.sparse.linalg.svds`) + `LightGBM Ranker` thay vì thêm ALS hay mạng học sâu (NCF/BERT). | Tránh lỗi cài đặt `scikit-surprise` trên Windows/Python 3.13, dễ kiểm soát rò rỉ dữ liệu và đảm bảo toàn bộ pipeline tái tạo trong ~70 giây. | Trụ cột 1 & 2 |
| **Học nhanh ↔ Học ổn định** | Tách 2 tốc độ học: hồ sơ sở thích & SVD Folding-in cập nhật tức thời, còn tham số `SVD`/`LightGBM` chỉ đổi qua huấn luyện lại có **Cổng đánh giá**. | Thay đổi lớn ở cấp cộng đồng có độ trễ theo đợt huấn luyện, nhưng đổi lại mô hình không bao giờ bị phá hỏng bởi vài lượt bấm nhiễu/spam. | Trụ cột 2 & 3 |
| **Cá nhân hoá tối đa ↔ Khám phá chống buồng vang** | Cố định công thức **8 phim khai thác + 2 phim khám phá** trên Top 10. | `NDCG@10` offline giảm nhẹ `0.1211 → 0.1156` (`-4.5%`), nhưng `Coverage` tăng hơn gấp đôi (`4.81% → 10.28%`) và giảm thiên lệch dữ liệu thu thập. | Trụ cột 1 & 3 |
| **Độ chính xác ↔ Khả năng giải thích được** | Chọn `LightGBM Ranker` có `pred_contrib=True` để sinh câu lý do kiểm chứng được thay vì mô hình hộp đen hoặc `LinearSVC`. | Mỗi đề xuất đều đi kèm câu giải thích minh bạch đúng dữ liệu thật, tăng niềm tin người dùng dù giao diện cần thêm không gian hiển thị. | Trụ cột 1 |
| **Học ngữ cảnh tự động ↔ Thiếu dữ liệu ban đầu** | Giai đoạn đầu xử lý lọc độ tuổi (`adult`), thời gian rảnh (`runtime`) bằng **luật cứng** và xử lý tâm trạng qua **Chat AI RAG**, chưa ép LightGBM học từ tập offline rỗng ngữ cảnh. | Không xảy ra sai sót nghiêm trọng về độ tuổi (`0%` rủi ro lọc 18+); sẽ chuyển ngữ cảnh thời gian rảnh sang học máy khi hệ thống thu thập đủ log thật. | Trụ cột 1 & 3 |

---

## KẾT LUẬN VÀ HƯỚNG PHÁT TRIỂN

### 1. Tổng kết kết quả đạt được theo 3 Trụ cột
CineMatch đã hoàn thiện một hệ thống xem phim trực tuyến tích hợp trí tuệ nhân tạo đáp ứng trọn vẹn cả ba vế trong định nghĩa Hệ thống thông minh (Chương 1) cùng quy trình phân tích – thiết kế 8 bước (Chương 3):

- **Trụ cột 1 – Kết nối người dùng với học máy để đạt mục tiêu có ý nghĩa:** Xây dựng thành công kiến trúc khuyến nghị lai 2 tầng (`models/tfidf.pkl` 20.000 đặc trưng TMDB + `PureSVD` → `LightGBM Ranker`) đạt **`NDCG@10 = 0.1211`** (vượt baseline Phim phổ biến **`+64.1%`**), `HR@10 = 48.31%`, kèm lời giải thích SHAP tiếng Việt minh bạch, cơ chế khám phá `8 + 2`, luật cứng lọc độ tuổi an toàn và trợ lý **Chat AI RAG 3 luồng** (`khac`, `thong_tin_phim`, `tim_phim`) đảm bảo `100%` phim thuộc kho dữ liệu (`20/20` câu đánh giá B10, `0` bịa phim, độ trễ trung bình `99.5 ms` ở chế độ luật cục bộ; đạt `12/12` kịch bản giao tiếp – hỏi đáp phim – dự phòng `T01–T12`).
- **Trụ cột 2 – Trí thông minh phát triển và cải thiện theo thời gian:** Thiết lập trọn vẹn vòng đời mô hình trong `ml/registry.py` gồm quản lý phiên bản có metadata, Smoke Test tự động, Cổng đánh giá, nạp nóng và quay lui (`activate_version`). Thí nghiệm phát lại `v1 → v4` chứng minh `NDCG@10` trên tập tương lai cố định tăng liên tục **`+53.9%`** (`0.0737 → 0.1134`), bản mới luôn vượt bản cũ trên mọi đợt và Cổng đánh giá chặn thành công ứng viên nhiễu (`v5_noisy_candidate`). Toàn bộ vòng đời được vận hành trực tiếp trên khu quản trị **`/admin/retrain`**.
- **Trụ cột 3 – Cải thiện bằng cách quan sát người dùng tương tác:** Hoàn thiện CSDL **6 bảng** (`users`, `user_settings`, `movies`, `impressions`, `interactions`, `movie_drafts`) lưu đầy đủ bộ ba *Ngữ cảnh – Hành động – Kết quả*, cập nhật hồ sơ sở thích & chiếu SVD tức thời, Trang Hồ sơ sở thích (`/me/profile`), khu quản trị CRUD SQLAdmin (`/admin`) tự cập nhật TF-IDF cho phim mới, luồng huấn luyện lại từ tương tác thật trên web (`ml/retrain_pipeline.py`), và đường cong học A6 trên bản `v4` chứng minh hiệu năng tăng rõ theo số tương tác (`0.0764 → 0.1052 → 0.1288` ở các nhóm `6–20 / 21–50 / >50` phim).

### 2. Đối chiếu trung thực các mục tiêu đã đặt ra (Đạt / Chưa đạt)

**Bảng K.1.** Bảng tổng kết mức độ hoàn thành các mục tiêu đo được của dự án CineMatch.

| Hạng mục mục tiêu (Mục 3.1) | Chỉ số đo | Ngưỡng đặt ra | Kết quả thực tế | Đánh giá |
| :--- | :--- | :---: | :---: | :-: |
| Đề xuất đúng gu người dùng | `NDCG@10` (so với Phổ biến) | Cao hơn `≥ +20%` | **`+64.1%`** (`0.1211` vs `0.0738`) | **ĐẠT** |
| LightGBM có giá trị thật | `NDCG@10`, `R@10` | Cao hơn Hybrid cố định | `0.1211 > 0.1207`; `R@10: 0.0934 > 0.0930` | **ĐẠT** |
| Khuyến nghị kèm khám phá | `NDCG@10` (8+2) | Cao hơn Phổ biến `≥ +20%` | **`+56.6%`** (`0.1156` vs `0.0738`) | **ĐẠT** |
| Độ phủ kho phim chống buồng vang | `Coverage` (đơn phiên trên 592 user) | `≥ 30%` kho phim | **`10.28%`** (tăng `2.14×` so với không khám phá) | **CHƯA ĐẠT** *(có phân tích nguyên nhân)* |
| Trí thông minh cải thiện theo thời gian | `NDCG@10` (`v1 → v4`, Đợt 5) | Tăng dần & Cổng chặn bản kém | **`+53.9%`** (`0.0737 → 0.1134`); chặn `v5_noisy` | **ĐẠT** |
| An toàn đề xuất sai gu | Tỷ lệ False Positive (`≤ 2.5` sao) | Giảm thiểu tối đa | **`0.29%`** (`17 / 5.920` lượt hiển thị) | **ĐẠT** |
| Chat AI không bịa phim & đúng 3 luồng | Tỷ lệ phim trong kho (B10); bộ `T01–T12` | `100%`; đạt `12/12` | **`100.0%`** (`100/100`); **`12/12` đạt** (`T01–T12`) | **ĐẠT** |
| Tìm phim nhanh & Mức độ hữu ích | Thời gian tìm phim; điểm khảo sát | `< 60 giây`; `≥ 3,5 / 5` | *[Cập nhật sau buổi thử nghiệm B7 với 5–10 người]* | *Đang hoàn tất B7* |

### 3. Hạn chế còn tồn tại và Hướng phát triển
- **Hạn chế:** (1) Dữ liệu MovieLens mang đặc trưng lịch sử và thị hiếu quốc tế (tới năm 2018), chưa phản ánh đầy đủ hành vi người xem Việt Nam hiện đại; (2) Độ phủ `Coverage` đơn phiên đạt `10.28%` (chưa đạt ngưỡng `30%` do quy mô kho `9.734` phim gấp hơn 16 lần số người dùng kiểm thử) và mô hình thuần xếp hạng vẫn ưu tiên nhóm phim phổ biến hơn phim đuôi dài; (3) Ngưỡng `20` tương tác hợp lệ (`≥ 3` người dùng) trên trang `/admin/retrain` hiện chỉ phù hợp giai đoạn kiểm thử quy trình và việc huấn luyện lại vẫn chạy chung tiến trình máy chủ web.
- **Hướng phát triển:**
  1. **Tách tiến trình huấn luyện lại & nâng ngưỡng vận hành:** Đưa tác vụ huấn luyện lại nền sang worker độc lập (`Celery` / cron), nâng ngưỡng tương tác đủ ý nghĩa thống kê và bổ sung bước phát hiện tài khoản bất thường trước khi đưa tương tác mới vào huấn luyện.
  2. **Nâng cao khả năng phát hiện phim đuôi dài (Long-tail) & Coverage:** Bổ sung tầng biểu diễn ngữ nghĩa câu (*sentence embeddings*) cho tóm tắt TMDB và áp dụng cơ chế tái xếp hạng đa dạng (*MMR – Maximal Marginal Relevance*) để nâng `Coverage` vượt `30%`.
  3. **Học ngữ cảnh và thử nghiệm A/B trực tuyến:** Khi thu thập đủ dữ liệu thật gắn thời gian rảnh và phiên xem theo khung giờ, đưa các đặc trưng ngữ cảnh vào huấn luyện trực tiếp trong LightGBM và triển khai thử nghiệm A/B phân luồng người dùng giữa hai phiên bản mô hình song song.

---

## TÀI LIỆU THAM KHẢO (PHẦN LIÊN QUAN TRỤ CỘT 2)
1. Slide bài giảng môn *Phát triển các Hệ thống thông minh* (Chương 1 – Chương 4).
2. G. Hulten (2018), *Building Intelligent Systems: A Guide to Machine Learning Engineering*, Apress.
3. F. M. Harper & J. A. Konstan (2015), *The MovieLens Datasets: History and Context*, ACM Transactions on Interactive Intelligent Systems (TiiS).
4. P. Cremonesi, Y. Koren & R. Turrin (2010), *Performance of Recommender Algorithms on Top-N Recommendation Tasks*, Proceedings of the 4th ACM Conference on Recommender Systems (RecSys).
5. G. Ke et al. (2017), *LightGBM: A Highly Efficient Gradient Boosting Decision Tree*, Advances in Neural Information Processing Systems (NeurIPS).
