# Báo cáo Thực nghiệm 3 (Task C8) – Phân bố lỗi & Mức độ quan trọng đặc trưng

- **Người thực hiện:** Trần Lê Quang Hữu (`N23DCCN024`) – Chủ trì Trụ cột 2

## 1. Phân bố NDCG@10 theo mức độ dày lịch sử người dùng

| bucket                       |   So_nguoi_dung |   NDCG_at_10 |
|:-----------------------------|----------------:|-------------:|
| 1. Ít dữ liệu (<= 20 phim)   |              66 |       0.0796 |
| 2. Trung bình (21-60 phim)   |             234 |       0.1156 |
| 3. Nhiều dữ liệu (> 60 phim) |             292 |       0.1234 |

## 2. Phân bố khả năng phát hiện trên Phim phổ biến (Head) vs Phim đuôi dài (Long-tail)

| Nhóm phim                                             |   Số lượt thích ở T3 |   Số lượt bắt trúng Top 10 |   Tỷ lệ bắt trúng (Recall) |
|:------------------------------------------------------|---------------------:|---------------------------:|---------------------------:|
| Phim phổ biến - Head (Top 20%, >= 11 lượt chấm)       |                 6479 |                        524 |                     0.0809 |
| Phim đuôi dài - Long-tail (80% kho phim ít lượt chấm) |                 2878 |                          0 |                     0      |

## 3. Phân bố theo 10 thể loại phổ biến nhất

| Thể loại   |   Số lượt thích ở T3 |   Trúng trong Top 10 |   Recall@10 theo thể loại |
|:-----------|---------------------:|---------------------:|--------------------------:|
| Drama      |                 4493 |                  269 |                    0.0599 |
| Comedy     |                 3216 |                  156 |                    0.0485 |
| Action     |                 2393 |                  198 |                    0.0827 |
| Thriller   |                 2298 |                  174 |                    0.0757 |
| Adventure  |                 2013 |                  162 |                    0.0805 |
| Crime      |                 1626 |                  149 |                    0.0916 |
| Romance    |                 1625 |                  101 |                    0.0622 |
| Sci-Fi     |                 1456 |                  121 |                    0.0831 |
| Fantasy    |                 1004 |                   69 |                    0.0687 |
| Mystery    |                  805 |                   44 |                    0.0547 |

## 4. Phân tích chi tiết các loại lỗi (Chương 3)

| Loại kết quả / lỗi                                                |   Số lượng | Tỷ lệ                                       |
|:------------------------------------------------------------------|-----------:|:--------------------------------------------|
| Đề xuất trúng phim người dùng chấm cao (>= 4.0)                   |        524 | 5.60% (trên tổng phim thích ở T3)           |
| Bỏ sót ở Tầng 1 (chưa lọt vào 100 ứng viên TF-IDF U SVD)          |       7622 | 81.46% (trên tổng phim thích ở T3)          |
| Bỏ sót ở Tầng 2 (có trong 100 ứng viên nhưng ngoài Top 10 Ranker) |       1211 | 12.94% (trên tổng phim thích ở T3)          |
| Đề xuất nhầm phim bị người dùng chấm thấp (<= 2.5)                |         25 | 0.42% (trên tổng vị trí Top 10 đã hiển thị) |

## 5. Mức độ quan trọng của 8 đặc trưng trong LightGBM Ranker (Feature Importance)

| Đặc trưng           |   Tỷ trọng Gain (%) |
|:--------------------|--------------------:|
| collab_score        |               62.84 |
| popularity_score    |               19.57 |
| content_score       |                7.93 |
| recency_feature     |                6.25 |
| rating_score        |                1.93 |
| user_genre_affinity |                1.48 |
| genre_match         |                0    |
| duration_match      |                0    |
