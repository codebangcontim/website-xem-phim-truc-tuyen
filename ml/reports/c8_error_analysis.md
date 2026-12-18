# Báo cáo Thực nghiệm 3 (Task C8) – Phân bố lỗi & Mức độ quan trọng đặc trưng

- **Người thực hiện:** Trần Lê Quang Hữu (`N23DCCN024`) – Chủ trì Trụ cột 2

## 1. Phân bố NDCG@10 theo mức độ dày lịch sử người dùng

| bucket                       |   So_nguoi_dung |   NDCG_at_10 |
|:-----------------------------|----------------:|-------------:|
| 1. Ít dữ liệu (<= 20 phim)   |              66 |       0.0854 |
| 2. Trung bình (21-60 phim)   |             234 |       0.1113 |
| 3. Nhiều dữ liệu (> 60 phim) |             292 |       0.137  |

## 2. Phân bố khả năng phát hiện trên Phim phổ biến (Head) vs Phim đuôi dài (Long-tail)

| Nhóm phim                                             |   Số lượt thích ở T3 |   Số lượt bắt trúng Top 10 |   Tỷ lệ bắt trúng (Recall) |
|:------------------------------------------------------|---------------------:|---------------------------:|---------------------------:|
| Phim phổ biến - Head (Top 20%, >= 11 lượt chấm)       |                 6479 |                        554 |                     0.0855 |
| Phim đuôi dài - Long-tail (80% kho phim ít lượt chấm) |                 2878 |                          0 |                     0      |

## 3. Phân bố theo 10 thể loại phổ biến nhất

| Thể loại   |   Số lượt thích ở T3 |   Trúng trong Top 10 |   Recall@10 theo thể loại |
|:-----------|---------------------:|---------------------:|--------------------------:|
| Drama      |                 5177 |                  311 |                    0.0601 |
| Comedy     |                 3468 |                  141 |                    0.0407 |
| Thriller   |                 2829 |                  231 |                    0.0817 |
| Action     |                 2637 |                  215 |                    0.0815 |
| Adventure  |                 2362 |                  178 |                    0.0754 |
| Crime      |                 2102 |                  168 |                    0.0799 |
| Romance    |                 1954 |                  104 |                    0.0532 |
| Sci-Fi     |                 1543 |                  132 |                    0.0855 |
| Fantasy    |                 1286 |                   80 |                    0.0622 |
| Mystery    |                 1094 |                   73 |                    0.0667 |

## 4. Phân tích chi tiết các loại lỗi (Chương 3)

| Loại kết quả / lỗi                                                |   Số lượng | Tỷ lệ                                       |
|:------------------------------------------------------------------|-----------:|:--------------------------------------------|
| Đề xuất trúng phim người dùng chấm cao (>= 4.0)                   |        554 | 5.92% (trên tổng phim thích ở T3)           |
| Bỏ sót ở Tầng 1 (chưa lọt vào 100 ứng viên TF-IDF U SVD)          |       7500 | 80.15% (trên tổng phim thích ở T3)          |
| Bỏ sót ở Tầng 2 (có trong 100 ứng viên nhưng ngoài Top 10 Ranker) |       1303 | 13.93% (trên tổng phim thích ở T3)          |
| Đề xuất nhầm phim bị người dùng chấm thấp (<= 2.5)                |         17 | 0.29% (trên tổng vị trí Top 10 đã hiển thị) |

## 5. Mức độ quan trọng của 8 đặc trưng trong LightGBM Ranker (Feature Importance)

| Đặc trưng           |   Tỷ trọng Gain (%) |
|:--------------------|--------------------:|
| collab_score        |               48.65 |
| popularity_score    |               26.22 |
| content_score       |               11.05 |
| recency_feature     |                8.17 |
| rating_score        |                5.16 |
| user_genre_affinity |                0.75 |
| genre_match         |                0    |
| duration_match      |                0    |
