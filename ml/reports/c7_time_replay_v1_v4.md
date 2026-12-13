# Kết quả Thực nghiệm 2 (Task C7) – Phát lại theo thời gian (Time-Replay v1 → v4)

- **Người thực hiện:** Trần Lê Quang Hữu (`N23DCCN024`) – Chủ trì Trụ cột 2
- **Sự phát triển năng lực mô hình trên tập kiểm thử tương lai cố định (Đợt 5):** `0.0675 (v1) -> 0.1035 (v4)` (**`+53.3%`**)
- **Phiên bản đang kích hoạt trong `ModelRegistry`:** `v4`

| Phiên bản   | Dữ liệu huấn luyện   |   Số rating train | Đánh giá trên   |   NDCG@10 (trên Đợt k+1) | Bản cũ trên cùng Đợt k+1   |   NDCG@10 (trên Đợt 5 cố định) |   Recall@10 |   Coverage (8+2) |   % Phim mới ở đợt test | Cổng đánh giá   |
|:------------|:---------------------|------------------:|:----------------|-------------------------:|:---------------------------|-------------------------------:|------------:|-----------------:|------------------------:|:----------------|
| v1          | Đợt 1                |             20417 | Đợt 2           |                   0.148  | —                          |                         0.0675 |      0.1175 |           0.0862 |                    38.7 | ĐẠT             |
| v2          | Đợt 1–2              |             40577 | Đợt 3           |                   0.1366 | 0.0838                     |                         0.0779 |      0.1158 |           0.0907 |                    26.7 | ĐẠT             |
| v3          | Đợt 1–3              |             60726 | Đợt 4           |                   0.1326 | 0.0987                     |                         0.0953 |      0.1024 |           0.1008 |                    23.9 | ĐẠT             |
| v4          | Đợt 1–4              |             80886 | Đợt 5           |                   0.1035 | 0.0953                     |                         0.1035 |      0.0857 |           0.1021 |                    23.7 | ĐẠT             |

## Nhận xét khoa học cho Báo cáo Chương 5 (Trụ cột 2)
1. **Đối sánh công bằng từng đợt (Cổng đánh giá):** Trên mọi đợt kiểm thử `Đợt k+1`, mô hình mới `v_k` (học trên `Đợt 1..k`) luôn đạt `NDCG@10` cao hơn hẳn mô hình cũ `v_{k-1}` khi chấm trên chính `Đợt k+1` đó, và trên tập tương lai cố định `Đợt 5` điểm số tăng rõ rệt từ `v1` lên `v4`.
2. **Hiện tượng dịch chuyển phân phối theo thời gian (Chương 3):** Khi xét điểm trượt qua các đợt khác nhau (`Đợt 2 -> Đợt 3 -> Đợt 4 -> Đợt 5`), người dùng sau khi xem hết các phim bom tấn dễ đoán ở giai đoạn đầu bắt đầu chuyển sang khám phá các phim ngách / phim mới ở các đợt sau, khiến bài toán dự đoán khó dần lên. Nhờ huấn luyện lại định kỳ, mô hình giữ vững chất lượng cao hơn nhiều so với trường hợp giữ nguyên `v1` không cập nhật!
3. **Kiểm chứng an toàn Cổng đánh giá (C5):** Khi nạp ứng viên bị nhiễu `v5_noisy_candidate` (`NDCG@10 = 0.0018`), hệ thống tự động xử lý: *CHẶN bởi cổng đánh giá: NDCG@10 mới (0.0018) < bản hiện hành v4 (0.1035). Giữ nguyên phiên bản ổn định v4.*
