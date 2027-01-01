"""
Script chạy trọn bộ công việc Thành viên C (C1 -> C8) chỉ bằng một lệnh duy nhất.
Phụ trách: Trần Lê Quang Hữu - MSSV: N23DCCN024

Cách chạy từ thư mục gốc dự án:
    .venv\\Scripts\\python.exe -m ml.run_all_c
"""

from __future__ import annotations

import time

from ml.build_ranking_data import run_build_and_save_ranking_data
from ml.collab import train_and_save_svd_v1
from ml.experiments.exp1_compare_5 import run_experiment_1
from ml.experiments.exp2_time_replay import run_experiment_2
from ml.experiments.exp3_error_analysis import run_experiment_3
from ml.experiments.export_system_report import export_system_report
from ml.prepare_dev_data import prepare_parquet_datasets
from ml.ranker import train_and_save_all_rankers_v1
from ml.registry import ModelRegistry


def main() -> None:
    t0 = time.perf_counter()
    print("=" * 76)
    print("CINEMATCH - PIPELINE HỌC MÁY TRỤ CỘT 2 (TRẦN LÊ QUANG HỮU - N23DCCN024)")
    print("=" * 76)

    # 1. Chuẩn bị dữ liệu (dùng file của A nếu đã có, hoặc tự tạo từ ml-latest-small)
    prepare_parquet_datasets(force=False)

    # 2. C2: Huấn luyện SVD trên T1
    train_and_save_svd_v1()

    # 3. C3: Sinh tập huấn luyện xếp hạng trên T2 (8 đặc trưng, lấy mẫu âm 1:4)
    run_build_and_save_ranking_data()

    # 4. C4: Huấn luyện LightGBM Ranker + Cây quyết định + SVM
    train_and_save_all_rankers_v1()

    # 5. C6: Bảng so sánh 5 phương pháp trên T3
    run_experiment_1()

    # 6. C5 + C7: Phát lại theo thời gian v1 -> v4 & kiểm định ModelRegistry + Cổng đánh giá
    run_experiment_2()

    # 7. C8: Phân bố lỗi & Mức đóng góp đặc trưng
    run_experiment_3()

    # 8. C9: Xuất báo cáo hợp nhất `models/system_report.json` cho Trang Hệ thống (/admin/system)
    export_system_report()

    # 9. Kiểm tra nạp mô hình active như khi FastAPI khởi động
    registry = ModelRegistry()
    active_ver, svd_model, ranker_model = registry.load_active_models()
    # Kiểm thử chiếu tức thời (folding-in) cho người dùng mới trên Web
    sample_new_user = {1: 5.0, 260: 5.0, 2571: 4.5}  # Toy Story, Star Wars, The Matrix
    top_svd_new = svd_model.candidates(sample_new_user, k=5)

    elapsed = time.perf_counter() - t0
    print("=" * 76)
    print(f"[HOÀN TẤT] Toàn bộ pipeline C1 -> C8 chạy thành công sau {elapsed:.1f} giây!")
    print(f"  - Phiên bản mô hình đang kích hoạt (Active): {active_ver}")
    print(f"  - Kiểm thử SVD Folding-in cho user mới trên Web (Top 5): {top_svd_new}")
    print(f"  - Số đặc trưng trong Booster LightGBM: {len(ranker_model.feature_cols)}")
    print("=" * 76)


if __name__ == "__main__":
    main()
