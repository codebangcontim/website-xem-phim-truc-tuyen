# Dữ liệu đã làm sạch (CineMatch)

Đọc thư mục này bằng `pandas.read_parquet(...)`. Dữ liệu do `ml/prepare_data.py`
tạo ra từ `ml-latest-small/*.csv` và cache `artifacts/tmdb_cache.jsonl`.

## File trong thư mục này

| File | Số dòng | Kích thước | Nội dung |
|---|---|---|---|
| `movies.parquet` | 9.734 | ~3,8 MB | 1 dòng / phim, đã ghép MovieLens + TMDB |
| `ratings_T1.parquet` | 33.608 | ~385 KB | Rating giai đoạn 1 |
| `ratings_T2.parquet` | 33.608 | ~547 KB | Rating giai đoạn 2 |
| `ratings_T3.parquet` | 33.607 | ~541 KB | Rating giai đoạn 3 |
| `stats.csv` | 7 dòng (1 tiêu đề + 6 bước) | 1 KB | Bảng thống kê trước/sau khi ghép, làm sạch, chia giai đoạn |

Tổng rating 3 giai đoạn: 100.823. Tổng phim: 9.734. Tổng user: 610.

## Tham số chạy

| Tham số | Mặc định | Tác dụng |
|---|---|---|
| `--out-dir` | `ml/data` | Thư mục ghi 4 file Parquet |
| `TMDB_API_KEY` (biến môi trường) | rỗng | Có key thì gọi TMDB cho phim thiếu cache, luôn lấy `en-US` |

```bash
python ml/prepare_data.py
python ml/prepare_data.py --out-dir ml/data
TMDB_API_KEY=... python ml/prepare_data.py
```

## Cột của `movies.parquet` (20 cột)

Bản trong dự án đã đổi 5 tên cột sang snake_case cho thống nhất với phần còn lại:
`movieId` → `movie_id`, `tmdbId` → `tmdb_id`, `imdbId` → `imdb_id`,
`keywords_text` → `keywords`, `cast_text` → `cast`. Thêm cột `adult = False`
(MovieLens không có cờ người lớn) để mã cũ không phải sửa.

| Cột | Kiểu | Ý nghĩa |
|---|---|---|
| `movie_id` | int64 | Khóa phim MovieLens, duy nhất (gốc: `movieId`) |
| `tmdb_id` | int64 | Mã TMDB từ `links.csv` (gốc: `tmdbId`) |
| `imdb_id` | Int64 | Mã IMDb, có thể rỗng (gốc: `imdbId`) |
| `title` | str | Tiêu đề gốc, còn năm: `Toy Story (1995)` |
| `year` | Int16 | Năm phát hành, rỗng 0,12% |
| `genres` | str | Thể loại MovieLens, cách nhau `\|` |
| `tmdb_genres` | str | Thể loại TMDB, cách nhau `\|` |
| `genres_all` | str | Hợp `genres` + `tmdb_genres`, bỏ trùng |
| `tags_text` | str | Tag người dùng gộp theo phim, cách nhau `" \| "`, rỗng 83,85% |
| `overview` | str | Tóm tắt TMDB, chữ thường, bỏ dấu câu, rỗng 1,17% |
| `keywords` | str | Từ khóa TMDB, rỗng 4,91% (gốc: `keywords_text`) |
| `director` | str | Đạo diễn, nhiều người cách `, `, rỗng 1,2% |
| `cast` | str | 5 diễn viên đầu, rỗng 1,46% (gốc: `cast_text`) |
| `runtime` | float64 | Phút, NaN 1,16% |
| `popularity` | float64 | Độ phổ biến TMDB, NaN 1,16% |
| `vote_average` | float64 | Điểm trung bình TMDB, NaN 1,17% |
| `vote_count` | Int32 | Số lượt bình chọn, NaN 1,17% |
| `poster_path` | str | Ảnh: `https://image.tmdb.org/t/p/w500{poster_path}`, rỗng 1,19% |
| `tmdb_matched` | bool | `False` = TMDB trả 404 (113 phim), vẫn giữ phim, metadata rỗng |

`runtime` từ 2 đến 583 phút. `year` từ 1902 đến 2018. `vote_average` từ 1,812 đến 8,876.

## Cột của `ratings_T1/T2/T3.parquet` (5 cột)

Lưu ý: các file rating trong dự án vẫn giữ bản chia 60/20/20 theo từng người dùng
của `ml/prepare_dev_data.py` (tên cột `user_id`, `movie_id`). Bản dữ liệu sạch bên ngoài
chia theo mốc thời gian toàn cục (33.608 / 33.608 / 33.607 dòng). Chưa thay vì các mô hình
v1–v4 đã huấn luyện trên bản chia cũ.

| Cột | Kiểu | Ý nghĩa |
|---|---|---|
| `userId` / `user_id` | int64 | Mã người dùng |
| `movieId` / `movie_id` | int64 | Khóa phim, luôn có trong `movies.parquet` |
| `rating` | float32 | Điểm 0,5–5,0, bước 0,5 |
| `timestamp` | int64 | Unix giây, UTC |
| `rated_at` | datetime64[ms, UTC] | Ngày giờ của `timestamp` |

## Cách chia T1/T2/T3

Mốc cắt toàn cục trên timestamp, không chia theo từng user:

- T1: `timestamp <= 1086966493` (1996-03-29 → 2004-06-11)
- T2: `1086966493 < timestamp <= 1340343642` (2004-06-13 → 2012-06-22)
- T3: `timestamp > 1340343642` (2012-06-22 → 2018-09-24)

Mốc luôn nằm ở biên một giá trị timestamp, nên `max(T1) < min(T2) < min(T3)`.

| Giai đoạn | Phim | User | Rating |
|---|---|---|---|
| T1 | 4.114 | 266 | 33.608 |
| T2 | 5.540 | 186 | 33.608 |
| T3 | 6.619 | 196 | 33.607 |

Số user mỗi giai đoạn thấp vì mỗi user chỉ hoạt động trong một quãng thời gian.
Đây là hệ quả của chia theo thời gian, không phải lỗi dữ liệu.

## Chênh lệch so với dữ liệu gốc

| Bước | Phim | User | Rating |
|---|---|---|---|
| Gốc MovieLens | 9.742 | 610 | 100.836 |
| Sau ghép + làm sạch phim | 9.734 | – | – |
| Rating sau làm sạch | 9.716 | 610 | 100.823 |

- 8 phim bị bỏ vì `links.csv` không có `tmdbId`, kéo theo 13 rating.
- Không có rating trùng cặp (userId, movieId), không có điểm ngoài khoảng, không có timestamp lỗi.
- 113 phim TMDB 404 vẫn được giữ vì còn rating của chúng.

## Kiểm tra nhanh

```bash
python -c "import pandas as pd; m=pd.read_parquet('ml/data/movies.parquet'); print(m.shape); print(m.dtypes)"
python -c "import pandas as pd; [print(t, pd.read_parquet(f'ml/data/ratings_{t}.parquet').shape) for t in ('T1','T2','T3')]"
python -c "import pandas as pd; m=pd.read_parquet('ml/data/movies.parquet'); r=pd.read_parquet('ml/data/ratings_T1.parquet'); print('movieId lạ:', (~r.movieId.isin(m.movieId)).sum())"
```
