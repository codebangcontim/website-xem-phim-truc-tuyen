"""
Cấu hình trung tâm cho hệ thống Học máy CineMatch (Trụ cột 2).
Phụ trách: Trần Lê Quang Hữu - MSSV: N23DCCN024

Mọi siêu tham số, ngưỡng đánh giá và danh sách đặc trưng được đặt tại đây
để dễ điều chỉnh mà không phải sửa mã nguồn (đáp ứng Mục 4.1 Kế hoạch v3.0).
"""

from pathlib import Path

# Thông tin thành viên phụ trách Trụ cột 2
MEMBER_C_INFO = {
    "name": "Trần Lê Quang Hữu",
    "student_id": "N23DCCN024",
    "role": "Thành viên C - Chủ trì Trụ cột 2 (Trí thông minh phát triển và cải thiện theo thời gian)",
}

# Đường dẫn thư mục chuẩn trong dự án
PROJECT_ROOT = Path(__file__).resolve().parent.parent
ML_DIR = PROJECT_ROOT / "ml"
DATA_DIR = ML_DIR / "data"
RAW_DATA_DIR = DATA_DIR / "raw"
MODELS_DIR = PROJECT_ROOT / "models"
REPORTS_DIR = ML_DIR / "reports"

# Đảm bảo các thư mục luôn tồn tại
for _dir in (DATA_DIR, RAW_DATA_DIR, MODELS_DIR, REPORTS_DIR):
    _dir.mkdir(parents=True, exist_ok=True)

# Thứ tự cố định 8 đặc trưng đầu vào của Tầng 2 (Mục 3.3 Kế hoạch v3.0)
# QUAN TRỌNG: Không tự ý đổi thứ tự khi chưa huấn luyện lại phiên bản mới;
# registry.py sẽ đối chiếu danh sách này khi nạp mô hình (Smoke Test).
FEATURE_COLS: list[str] = [
    "content_score",        # Cosine giữa phim ứng viên và hồ sơ nội dung người dùng
    "collab_score",         # Điểm dự đoán từ SVD (NaN với user mới hoàn toàn)
    "genre_match",          # Tỷ lệ trùng khớp thể loại phim với thể loại user quan tâm
    "user_genre_affinity",  # Độ ưa thích lịch sử của user với các thể loại của phim
    "popularity_score",     # Mức phổ biến chuẩn hoá log(1 + count)
    "rating_score",         # Điểm trung bình hiệu chỉnh Bayesian (IMDB weighted rating)
    "recency_feature",      # Mức gần đây của tương tác cùng nhóm thể loại
    "duration_match",       # Mức phù hợp thời lượng phim với thời gian rảnh đã chọn
]

# Tham số chia dữ liệu & sinh ứng viên
SPLIT_RATIOS = (0.60, 0.20, 0.20)  # T1 (60%) -> T2 (20%) -> T3 (20%) theo từng user
CANDIDATES_FROM_SVD = 60
CANDIDATES_FROM_CONTENT = 60
MAX_CANDIDATES_PER_USER = 100
NEGATIVE_SAMPLE_RATIO = 4          # 1 ứng viên có tương tác : tối đa 4 ứng viên chưa chọn

# Ngưỡng gán nhãn & đánh giá
RELEVANT_THRESHOLD = 4.0           # Rating >= 4.0 được tính là phim trúng gu (relevant)
DISLIKE_THRESHOLD = 2.5            # Rating <= 2.5 được tính là không hợp gu
TOP_K = 10
EXPLORATION_SLOTS = 2              # 8 phim khai thác + 2 phim khám phá

# Siêu tham số các mô hình Học máy
SVD_CONFIG = {
    "n_factors": 32,
    "random_state": 42,
}

LGBM_RANKER_CONFIG = {
    "objective": "lambdarank",
    "metric": "ndcg",
    "lambdarank_truncation_level": 10,
    "n_estimators": 90,
    "learning_rate": 0.04,
    "num_leaves": 7,
    "max_depth": 3,
    "min_child_samples": 50,
    "reg_alpha": 1.0,
    "reg_lambda": 5.0,
    "subsample": 0.8,
    "colsample_bytree": 0.9,
    "random_state": 42,
    "verbose": -1,
}

DECISION_TREE_CONFIG = {
    "max_depth": 5,
    "min_samples_leaf": 25,
    "random_state": 42,
}

SVM_CONFIG = {
    "C": 0.5,
    "max_iter": 3000,
    "random_state": 42,
}

# Ngưỡng mục tiêu đo được (Mục 3.1 Kế hoạch v3.0)
TARGET_GOALS = {
    "ndcg_lift_over_popular": 0.20,  # Cao hơn baseline phổ biến >= 20%
    "min_coverage": 0.30,            # Độ phủ kho phim >= 30%
}
