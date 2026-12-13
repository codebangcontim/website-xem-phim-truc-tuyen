# Bảng kết quả Thực nghiệm 1 (Task C6) – So sánh các phương pháp trên tập T3

- **Người thực hiện:** Trần Lê Quang Hữu (`N23DCCN024`) – Thành viên C
- **Số người dùng kiểm thử có phim thích ở T3:** `592` users
- **Tổng kích thước kho phim (có TMDB ID):** `9734` phim

| Phương pháp                                     |   P@10 |   R@10 |   HR@10 |   NDCG@10 |   Coverage |
|:------------------------------------------------|-------:|-------:|--------:|----------:|-----------:|
| 0. Phim phổ biến (không cá nhân hoá)            | 0.0586 | 0.0485 |  0.3209 |    0.0738 |     0.0067 |
| 1. Chỉ lọc theo nội dung (TF-IDF + Cosine)      | 0.0076 | 0.0086 |  0.0709 |    0.0104 |     0.2084 |
| 2. Hybrid trọng số cố định (alpha=0.1)          | 0.0882 | 0.0867 |  0.4747 |    0.1133 |     0.0419 |
| 3a. Hybrid + Cây quyết định (Chương 2)          | 0.0875 | 0.0865 |  0.4713 |    0.1101 |     0.0442 |
| 3b. Hybrid + SVM + StandardScaler (Chương 2)    | 0.0922 | 0.09   |  0.4865 |    0.1183 |     0.0318 |
| 4. Hybrid + LightGBM Ranker (thuần xếp hạng)    | 0.0885 | 0.0907 |  0.478  |    0.1154 |     0.0472 |
| 4+. Hybrid + LightGBM + Khám phá (8+2 trên Web) | 0.0828 | 0.0824 |  0.4527 |    0.1106 |     0.1019 |

## Đối chiếu ngưỡng mục tiêu (Mục 3.1 Kế hoạch v3.0)
- **Mức cải thiện NDCG@10 của LightGBM thuần so với Phim phổ biến:** `+56.4%` (Ngưỡng yêu cầu `>= +20%` -> **ĐẠT**)
- **Mức cải thiện NDCG@10 khi bật cơ chế Khám phá 8+2:** `+49.9%`, **Coverage đạt `10.2%`** (Ngưỡng yêu cầu `>= 30%` -> **CHƯA ĐẠT**)
