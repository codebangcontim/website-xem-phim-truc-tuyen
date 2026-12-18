# Báo cáo Thực nghiệm 3 (Task C8) – Phân bố lỗi & Mức độ quan trọng đặc trưng

- **Người thực hiện:** Trần Lê Quang Hữu (`N23DCCN024`) – Chủ trì Trụ cột 2

## 1. Phân bố NDCG@10 theo mức độ dày lịch sử người dùng

| bucket                       |   So_nguoi_dung |   NDCG_at_10 |
|:-----------------------------|----------------:|-------------:|
| 1. Ít dữ liệu (<= 20 phim)   |              66 |       0.0883 |
| 2. Trung bình (21-60 phim)   |             234 |       0.1177 |
| 3. Nhiều dữ liệu (> 60 phim) |             292 |       0.1371 |

## 2. Phân bố khả năng phát hiện trên Phim phổ biến (Head) vs Phim đuôi dài (Long-tail)

| Nhóm phim                                             |   Số lượt thích ở T3 |   Số lượt bắt trúng Top 10 |   Tỷ lệ bắt trúng (Recall) |
|:------------------------------------------------------|---------------------:|---------------------------:|---------------------------:|
| Phim phổ biến - Head (Top 20%, >= 11 lượt chấm)       |                 6479 |                        566 |                     0.0874 |
| Phim đuôi dài - Long-tail (80% kho phim ít lượt chấm) |                 2878 |                          0 |                     0      |

## 3. Phân bố theo 10 thể loại phổ biến nhất

| Thể loại        |   Số lượt thích ở T3 |   Trúng trong Top 10 |   Recall@10 theo thể loại |
|:----------------|---------------------:|---------------------:|--------------------------:|
| Drama           |                 5177 |                  325 |                    0.0628 |
| Comedy          |                 3468 |                  146 |                    0.0421 |
| Thriller        |                 2829 |                  229 |                    0.0809 |
| Action          |                 2637 |                  223 |                    0.0846 |
| Adventure       |                 2362 |                  180 |                    0.0762 |
| Crime           |                 2102 |                  175 |                    0.0833 |
| Romance         |                 1954 |                  103 |                    0.0527 |
| Sci-Fi          |                 1456 |                  125 |                    0.0859 |
| Science Fiction |                 1393 |                  115 |                    0.0826 |
| Fantasy         |                 1286 |                   81 |                    0.063  |

## 4. Phân tích chi tiết các loại lỗi (Chương 3)

| Loại kết quả / lỗi                                                |   Số lượng | Tỷ lệ                                       |
|:------------------------------------------------------------------|-----------:|:--------------------------------------------|
| Đề xuất trúng phim người dùng chấm cao (>= 4.0)                   |        566 | 6.05% (trên tổng phim thích ở T3)           |
| Bỏ sót ở Tầng 1 (chưa lọt vào 100 ứng viên TF-IDF U SVD)          |       7500 | 80.15% (trên tổng phim thích ở T3)          |
| Bỏ sót ở Tầng 2 (có trong 100 ứng viên nhưng ngoài Top 10 Ranker) |       1291 | 13.80% (trên tổng phim thích ở T3)          |
| Đề xuất nhầm phim bị người dùng chấm thấp (<= 2.5)                |         17 | 0.29% (trên tổng vị trí Top 10 đã hiển thị) |

## 5. Mức độ quan trọng của 8 đặc trưng trong LightGBM Ranker (Feature Importance)

| Đặc trưng           |   Tỷ trọng Gain (%) |
|:--------------------|--------------------:|
| collab_score        |               49.23 |
| popularity_score    |               25.64 |
| content_score       |               11.33 |
| recency_feature     |                7.93 |
| rating_score        |                5.33 |
| user_genre_affinity |                0.53 |
| genre_match         |                0    |
| duration_match      |                0    |
