# Thành viên A — Trụ cột 3: Tổng hợp theo cụm

Tài liệu này gom toàn bộ việc của **Thành viên A** (Trụ cột 3: *Cải thiện nhờ quan sát người dùng tương tác*) thành **7 cụm**. Mỗi cụm là một khối độc lập: có mục đích, file phụ trách, hàm công khai và lệnh kiểm thử riêng. Người khác chỉ cần đọc cụm mình cần.

Thứ tự phụ thuộc: **Cụm 0 → Cụm 1 → Cụm 2 → Cụm 3 → Cụm 4 → Cụm 5 → Cụm 6**.
Cụm 1–3 là A2, cụm 4 là A3, cụm 5 là A4, cụm 6 là A5.

---

## Bảng nhìn nhanh

| Cụm | Mã task | Việc | File chính | Kiểm thử |
| :--- | :--- | :--- | :--- | :--- |
| 0 | A1 | Kho phim sạch 20 cột | `ml/data/movies.parquet` | đọc được bằng `ml.content.load_movies()` |
| 1 | A2.1 | CSDL `impressions` + `interactions` | `backend/db/` | `python -m backend.db.verify_a2` → 31/31 |
| 2 | A2.2 | Bảng trọng số + lọc nhiễu + suy giảm | `ml/config/signal_weights.json`, `ml/signals.py` | dùng trong cụm 1, 3, 5 |
| 3 | A2.3 | Ghi sự kiện + 3 API | `backend/db/events.py`, `backend/api/events.py` | `python -m backend.db.verify_api_a2` → 28/28 |
| 4 | A3 | TF-IDF + Cosine, `tfidf.pkl` | `ml/content.py`, `models/tfidf.pkl` | `python -m ml.verify_a3` → 43/43 |
| 5 | A4 | `build_profile()` dựng hồ sơ | `ml/profile.py` | `python -m ml.verify_a4_a5` → 49/49 |
| 6 | A5 | Cập nhật hồ sơ tức thời + API hồ sơ | `ml/profile.py`, `backend/api/profile.py` | như cụm 5 |

---

## Cụm 0 — Dữ liệu nền (A1)

**Mục đích:** một kho phim duy nhất cho cả nhóm. Mọi cụm sau đọc từ đây, không đọc file riêng.

| Nội dung | Giá trị |
| :--- | :--- |
| File | `ml/data/movies.parquet` — 9.734 phim × 20 cột |
| Cột đã đổi sang snake_case | `movie_id`, `tmdb_id`, `imdb_id`, `keywords`, `cast` |
| Cột dùng cho TF-IDF | `genres_all`, `keywords`, `overview`, `director`, `cast`, `tags_text`, `title` |
| Độ phủ | genres 100%, keywords 95,1%, overview 98,8%, director 98,8%, cast 98,5% |
| File phụ | `ml/data/README.md`, `ml/data/stats.csv` (mô tả và thống kê dữ liệu) |

**Lưu ý:** không sửa trực tiếp `movies.parquet`. Muốn thêm/sửa/xoá phim thì dùng `ml.content.add_or_update_movie()` / `remove_movie()` (cụm 4).

---

## Cụm 1 — CSDL sự kiện (A2.1)

**Mục đích:** lưu *cái gì đã hiển thị* và *người dùng đã làm gì*. Nhờ vậy biết được cả phim người dùng **thấy mà bỏ qua** — đó cũng là tín hiệu.

### Hai bảng

| Bảng | Lưu gì | Cột đáng chú ý |
| :--- | :--- | :--- |
| `impressions` | Một lượt hiển thị danh sách phim | `items` (JSON: `movie_id`, `position`, `score`, `is_exploration`, `reason`), `item_count`, `surface`, `request_id`, `model_version`, `policy`, `context` |
| `interactions` | Một hành vi: Ngữ cảnh – Hành động – Kết quả | `impression_id` (FK), `movie_id`, `action`, `result`, `context`, `watch_seconds`, `watch_ratio`, `rating`, `position`, `signal_type`, `signal_weight`, `exclude_from_recommendation`, `occurred_at` |

### File

| File | Vai trò |
| :--- | :--- |
| `backend/db/database.py` | Đọc `DATABASE_URL` từ `.env`; `Base`, `get_db()`, `session_scope()`; tự bật khóa ngoại cho SQLite |
| `backend/db/models.py` | ORM `Impression`, `Interaction`; JSONB trên PostgreSQL, TEXT trên SQLite; BIGINT tự tăng; 7 chỉ mục |
| `backend/db/init_db.py` | Tạo bảng còn thiếu (`python -m backend.db.init_db`) |
| `backend/db/verify_a2.py` | Kiểm thử tầng CSDL |

### Quy ước quan trọng

- `movie_id` là **khóa mềm** sang `movies.parquet`, không có khóa ngoại cứng.
- `signal_weight` lưu **lúc ghi, chưa nhân suy giảm**. Suy giảm chỉ áp khi dựng hồ sơ (cụm 5).
- Chạy được cả **PostgreSQL** và **SQLite** chỉ bằng cách đổi `DATABASE_URL`. Không ghi cứng mật khẩu.

```bash
# SQLite cục bộ
python -m backend.db.init_db
# PostgreSQL (đặt DATABASE_URL trong .env)
python -m backend.db.init_db
python -m backend.db.verify_a2
```

---

## Cụm 2 — Quy tắc tín hiệu (A2.2)

**Mục đích:** biến một hành vi thô thành **một con số có dấu**. Sửa chính sách thì sửa JSON, không sửa mã.

### Ba quy tắc bắt buộc

| Quy tắc | Điều kiện | Kết quả |
| :--- | :--- | :--- |
| Lọc nhiễu bấm nhầm | `watch_seconds < 10` | đổi hành vi thành `watch_short`, trọng số **0.0** |
| Tín hiệu âm | `not_interested`, `dislike`, `rating <= 2.5` | trọng số **âm** + `exclude_from_recommendation = True` |
| Suy giảm thời gian | mọi tín hiệu | `0.5 ** (số_ngày / 30)` (`half_life_days = 30`) |

### Bảng trọng số (`ml/config/signal_weights.json`)

| Hành vi | Trọng số | Loại |
| :--- | ---: | :--- |
| `impression` | 0.0 | neutral (chỉ ghi nhận) |
| `click` | 0.3 | weak |
| `detail_view` | 0.5 | weak |
| `play` | 0.8 | strong |
| `watch` | 1.0 | strong |
| `complete` | 1.2 | strong |
| `like` | 1.5 | strong |
| `add_to_list` | 0.8 | strong |
| `skip` | −0.3 | negative (chưa loại trừ) |
| `not_interested` | −1.5 | negative + loại trừ |
| `dislike` | −2.0 | negative + loại trừ |
| `rating` | `(rating − 3.0) / 2.0` | âm nếu `<= 2.5`, mạnh nếu `>= 4.0` |

### Hàm công khai (`ml/signals.py`)

| Hàm | Dùng để |
| :--- | :--- |
| `classify_signal(action, watch_seconds, rating)` | trả `SignalDecision` (action, signal_type, weight, exclude, reason) |
| `time_decay_factor(occurred_at, now)` | hệ số suy giảm |
| `effective_weight(weight, occurred_at, now)` | trọng số × suy giảm |
| `aggregate_movie_weights(rows, now)` | gộp tín hiệu theo phim → `({movie_id: tổng}, {movie_id loại trừ})` |
| `load_signal_weights(reload=True)` | nạp lại JSON sau khi sửa |

**Ví dụ:**
```python
from ml.signals import classify_signal
classify_signal("watch", watch_seconds=5)     # weight 0.0, type "noise"
classify_signal("not_interested")             # weight -1.5, exclude True
classify_signal("rating", rating=2.0)         # weight -0.5, exclude True
```

---

## Cụm 3 — Ghi sự kiện và API (A2.3)

**Mục đích:** giao diện HTTP cho frontend (Thành viên B) gửi sự kiện. Router chỉ lo HTTP; quy tắc nằm ở cụm 2.

### Ba endpoint

| Method + đường dẫn | Việc | Trả về |
| :--- | :--- | :--- |
| `POST /api/events` | ghi một lượt hiển thị danh sách phim | `impression_id`, `item_count`, `items`, `created_at` |
| `POST /api/feedback` | ghi một hành vi, tự phân loại tín hiệu | `interaction_id`, `signal_type`, `signal_weight`, `exclude_from_recommendation` |
| `GET /api/events/{impression_id}` | đọc lại lượt hiển thị | như `POST /api/events` |

**Mã lỗi:** 404 khi `impression_id` không tồn tại; 422 khi thiếu cả `user_id` và `session_key`, hoặc khi `action = "rating"` mà thiếu `rating`; 503 khi không ghi được CSDL.

### File

| File | Vai trò |
| :--- | :--- |
| `backend/db/events.py` | `record_impression()`, `record_interaction()`, `load_signal_rows()`, `load_exclusion_set()` — dùng lại được từ script, không chỉ từ API |
| `backend/api/events.py` | Router; sau khi commit feedback gọi `_refresh_profile()` (cụm 6) |
| `backend/schemas/events.py` | `ImpressionCreate`, `FeedbackCreate`, hai response; danh sách `action` hợp lệ |
| `backend/db/verify_api_a2.py` | Kiểm thử API bằng `TestClient` trên SQLite |

**Ví dụ gọi:**
```bash
curl -X POST http://127.0.0.1:8000/api/events -H "Content-Type: application/json" \
  -d '{"user_id": 1, "surface": "home", "items": [{"movie_id": 1}, {"movie_id": 2}]}'

curl -X POST http://127.0.0.1:8000/api/feedback -H "Content-Type: application/json" \
  -d '{"user_id": 1, "movie_id": 1, "action": "watch", "watch_seconds": 300}'
```

---

## Cụm 4 — Lọc theo nội dung: TF-IDF + Cosine (A3)

**Mục đích:** trả lời "phim này giống phim nào" và cấp đặc trưng `content_score` cho mô hình xếp hạng.

### Hai hàm cho người khác dùng

| Hàm | Cho ai | Việc |
| :--- | :--- | :--- |
| `similar(movie_id, k=10)` | Thành viên B (trang "Phim tương tự"), A8 | trả `[{movie_id, title, genres, score}]`, sắp giảm dần. Phim không có → `[]` |
| `content_score(user, movies)` | Thành viên C (đặc trưng LightGBM) | `numpy` mảng điểm trong `[-1, 1]`; `0.0` khi thiếu dữ liệu, không bao giờ `NaN` |

`user` nhận 3 dạng: `user_id` (int), vector `numpy`/`list`, hoặc object có `preference_vector`.

### Hàm quản trị chỉ mục (cho A8 / SQLAdmin)

| Hàm | Việc |
| :--- | :--- |
| `build_index(movies=None, save=True)` | dựng lại chỉ mục và lưu `models/tfidf.pkl` |
| `load_index()` / `get_index()` | nạp artefact (dùng chung, nạp một lần) |
| `add_or_update_movie(movie)` | thêm/sửa một phim rồi lưu lại artefact |
| `remove_movie(movie_id)` | xoá phim khỏi chỉ mục |
| `load_movies(reload=True)` | đọc bảng phim, tự nạp lại khi file đổi |

### Cách dựng văn bản

Mỗi trường lặp theo trọng số: `genres` 3, `keywords` 2, `director` 2, `cast` 1, `tags` 1, `title` 1, `overview` 1. Tên nhiều từ nối bằng `_` (`sci_fi`, `tom_hanks`) để không bị tách rời.

**Artefact:** `models/tfidf.pkl` — 9.734 phim × 20.000 token, 14,8 MB, nạp 24 ms. Tự dựng lại khi `movies.parquet` mới hơn file pickle.

```bash
python -m ml.content      # dựng lại tfidf.pkl
python -m ml.verify_a3    # kiểm thử
```

**Kết quả thử:** Toy Story → Toy Story 2/3; Star Wars: A New Hope → Empire (0,53), Jedi (0,53); Godfather → Godfather II/III. Tốc độ: `content_score` 100 ứng viên 2,87 ms; `similar(1,10)` 5,04 ms.

---

## Cụm 5 — Dựng hồ sơ sở thích: `build_profile` (A4)

**Mục đích:** từ lịch sử tương tác, tạo ra một bản mô tả gu người dùng để cá nhân hoá gợi ý.

```python
build_profile(
    user_id=None, *, session_key=None, as_of=None,
    top_movies_limit=10, include_base_ratings=True,
    db_session=None, content_index=None,
) -> UserProfile
```

### Đầu vào

| Nguồn | Vai trò |
| :--- | :--- |
| `interactions` (cụm 1) | tín hiệu chính, đã có `signal_weight` |
| `ml/data/ratings_clean.parquet` | điểm sao nền 1996–2018, để người dùng cũ vẫn có hồ sơ ngay |
| `ml/content.py` (cụm 4) | vector TF-IDF của từng phim |

### Đầu ra (`UserProfile.to_dict()`)

| Trường | Nghĩa |
| :--- | :--- |
| `user_id`, `session_key` | danh tính (người dùng hoặc khách) |
| `has_profile` | `False` khi chưa có tín hiệu dương → frontend hiện "người dùng mới" |
| `interaction_count`, `noise_count` | số tương tác, số lượt bị coi là nhiễu (`watch_short`) |
| `preference_vector` | vector TF-IDF đã chuẩn hoá L2, chỉ trả khi `include_vector=true` |
| `preference_vector_size`, `preference_vector_norm` | kiểm tra nhanh vector (norm = 1.0) |
| `genre_affinities` | `[{genre, score}]`, sắp giảm dần, tối đa 20 |
| `top_influential_movies` | `[{movie_id, title, weight, direction, last_interaction_at}]` |
| `excluded_movie_ids` | phim cần loại khỏi gợi ý |
| `base_decay_anchor` | mốc suy giảm của điểm sao nền = lần chấm điểm cuối của chính người dùng |
| `source_counts`, `as_of`, `updated_at` | nguồn dữ liệu, mốc tính, lúc cập nhật |

### Quy ước

- Điểm sao nền suy giảm theo **lần chấm điểm cuối của người dùng**, không theo hôm nay. Nếu theo hôm nay thì mọi trọng số thành ~1e−25 và hồ sơ rỗng.
- `rating >= 4.0` → +1.0; `3.0–3.5` → +0.3; `<= 2.5` → −0.5.
- `preference_vector = None` khi chưa có tín hiệu dương. Không trả `NaN`.

---

## Cụm 6 — Cập nhật tức thời + API hồ sơ (A5)

**Mục đích:** người dùng bấm một cái là lần gợi ý sau đã khác. **Không** huấn luyện lại SVD/LightGBM.

### Cơ chế

1. `POST /api/feedback` ghi tương tác, commit.
2. Router gọi `refresh_profile(user_id)` (hoặc theo `session_key` cho khách).
3. Chỉ hồ sơ của **đúng người đó** được tính lại; cache cũ bị ghi đè.
4. Lỗi ở bước này không làm hỏng việc ghi sự kiện.

### Hàm (`ml/profile.py`)

| Hàm | Việc |
| :--- | :--- |
| `get_profile(...)` | đọc cache, cũ hơn 300 s thì tính lại (`max_age_seconds`) |
| `refresh_profile(...)` | tính lại và ghi đè cache |
| `invalidate_profile(user_id=..., session_key=...)` | xoá cache |
| `merge_session_into_user(session_key, user_id)` | gộp khi khách đăng nhập |
| `clear_cache()`, `cache_size()`, `summary(profile)` | kiểm thử / ghi log |

**Khách chưa đăng nhập:** mọi hàm nhận `session_key` thay cho `user_id`. Hồ sơ gom các tương tác có cùng `session_key`.

### Ba endpoint

| Method + đường dẫn | Việc |
| :--- | :--- |
| `GET /api/profile/{user_id}` | hồ sơ người dùng (`top_movies_limit`, `include_vector`, `refresh`) |
| `GET /api/profile/session/{session_key}` | hồ sơ khách |
| `POST /api/profile/{user_id}/refresh` | tính lại ngay |

**Đã chạy thật:** `GET /api/profile/1` → 200 (114 ms lần đầu, 2,9 ms sau), 232 điểm sao nền, vector norm 1.0. Sau một feedback `not_interested` phim 110: 5 tương tác, 1 nhiễu, `excluded = [2, 3, 110]` — thay đổi thấy ngay.

---

## Giao diện cho người khác (đọc phần này là đủ để nối)

| Người dùng | Cần gọi | Ở đâu |
| :--- | :--- | :--- |
| **Thành viên B** (frontend) | `POST /api/events`, `POST /api/feedback` | `backend/api/events.py` |
| **Thành viên B** (trang Hồ sơ) | `GET /api/profile/{user_id}` | `backend/api/profile.py` |
| **Thành viên B** (trang Phim tương tự) | `similar(movie_id, k)` | `ml/content.py` |
| **Thành viên C** (LightGBM) | `content_score(user, movies)` | `ml/content.py` |
| **Thành viên C** (`/api/recommend`) | `get_profile(user_id)` → `preference_vector`, `excluded_movie_ids` | `ml/profile.py` |
| **A8 / SQLAdmin** | `add_or_update_movie()`, `remove_movie()` | `ml/content.py` |

### Thứ tự triển khai trên máy mới

```bash
# 1. Môi trường
python -m venv .venv
.venv/Scripts/pip install -r backend/requirements.txt      # hoặc requirements-ml.txt
cp .env.example .env                                        # rồi sửa DATABASE_URL

# 2. Cụm 1: tạo bảng
python -m backend.db.init_db

# 3. Cụm 4: dựng artefact nội dung
python -m ml.content

# 4. Kiểm thử từng cụm
python -m backend.db.verify_a2        # 31/31
python -m backend.db.verify_api_a2    # 28/28
python -m ml.verify_a3                # 43/43
python -m ml.verify_a4_a5             # 49/49

# 5. Chạy dịch vụ
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
# Swagger UI: http://127.0.0.1:8000/docs
```

---

## Còn lại (chưa làm)

1. **`/api/recommend` chưa dùng hồ sơ và `excluded_movie_ids`.** Việc nối thuộc A6/A7. Hiện `backend/api/recommend.py` vẫn chạy theo mô hình của Thành viên C.
2. **`content_score` chưa nối vào `ml/build_ranking_data.py`.** Nối vào sẽ phải huấn luyện lại v1–v4 và làm lệch số liệu báo cáo, nên để sau khi thống nhất.
3. **Cache hồ sơ nằm trong bộ nhớ tiến trình.** Chạy nhiều worker thì mỗi worker một cache; TTL 300 s là lưới an toàn. Cần thì chuyển sang Redis.
4. **Chưa commit.** Toàn bộ thay đổi còn ở working tree. `models/tfidf.pkl` (14,8 MB) chưa được Git theo dõi — cân nhắc thêm vào `.gitignore` hoặc dùng Git LFS.
5. **`ml/data/movies_movielens_only.parquet`** là bản phim cũ giữ để đối chiếu, xoá được.
