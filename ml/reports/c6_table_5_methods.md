# Bảng kết quả Thực nghiệm 1 (Task C6) – So sánh các phương pháp trên tập T3

- **Người thực hiện:** Trần Lê Quang Hữu (`N23DCCN024`) – Thành viên C
- **Số người dùng kiểm thử có phim thích ở T3:** `592` users
- **Tổng kích thước kho phim (có TMDB ID):** `9734` phim

| Phương pháp                                     |   P@10 |   R@10 |   HR@10 |   NDCG@10 |   Coverage |
|:------------------------------------------------|-------:|-------:|--------:|----------:|-----------:|
| 0. Phim phổ biến (không cá nhân hoá)            | 0.0586 | 0.0485 |  0.3209 |    0.0738 |     0.0067 |
| 1. Chỉ lọc theo nội dung (TF-IDF + Cosine)      | 0.0174 | 0.0171 |  0.147  |    0.0236 |     0.1351 |
| 2. Hybrid trọng số cố định (alpha=0.3)          | 0.0938 | 0.093  |  0.4882 |    0.1207 |     0.0484 |
| 3a. Hybrid + Cây quyết định (Chương 2)          | 0.0851 | 0.0804 |  0.4544 |    0.1033 |     0.0509 |
| 3b. Hybrid + SVM + StandardScaler (Chương 2)    | 0.0948 | 0.0936 |  0.5017 |    0.1218 |     0.0314 |
| 4. Hybrid + LightGBM Ranker (thuần xếp hạng)    | 0.0936 | 0.0934 |  0.4831 |    0.1211 |     0.0481 |
| 4+. Hybrid + LightGBM + Khám phá (8+2 trên Web) | 0.0863 | 0.0862 |  0.4662 |    0.1156 |     0.1028 |

## Đối chiếu ngưỡng mục tiêu (Mục 3.1 Kế hoạch v3.0)
- **Mức cải thiện NDCG@10 của LightGBM thuần so với Phim phổ biến:** `+64.1%` (Ngưỡng yêu cầu `>= +20%` -> **ĐẠT**)
- **Mức cải thiện NDCG@10 khi bật cơ chế Khám phá 8+2:** `+56.6%`, **Coverage đạt `10.3%`** (Ngưỡng yêu cầu `>= 30%` -> **CHƯA ĐẠT**)
