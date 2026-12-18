# PR: Xác thực người dùng và nối hồ sơ A6/A7

**Nhánh:** `feat/a-auth-a6-a7`

**Base:** `main`

## Mục tiêu

Thêm đăng ký/đăng nhập người dùng, giới hạn truy cập API theo danh tính, nối hồ sơ A4/A5 vào gợi ý, và bổ sung đánh giá A6/A7 cho vòng lặp cải thiện của Thành viên A.

## Nội dung

- Thêm xác thực JWT, băm mật khẩu bằng bcrypt, đăng ký/đăng nhập, thông tin tài khoản hiện tại và giới hạn thử đăng nhập sai.
- Bảo vệ API hồ sơ, sự kiện và gợi ý: tài khoản chỉ đọc/cập nhật hồ sơ của mình; khách dùng `session_key`; admin có quyền quản trị phù hợp.
- Nối hồ sơ và phim cần loại trừ vào `/api/recommend`; thêm `/me/profile` và `/chat/search`, đồng thời ghi nhận tương tác từ chat.
- Bảo vệ luồng quản trị: giới hạn đăng nhập sai và băm mật khẩu khi admin đặt mật khẩu mới cho tài khoản.
- Bổ sung A6: đường cong học theo số phim đã đánh giá, dùng T1/T2 làm lịch sử và T3 làm tập đánh giá; xuất CSV/JSON/PNG.
- Bổ sung A7: kịch bản trước/sau tương tác của tài khoản web mới, chạy với SQLite tạm và bản sao TF-IDF tạm.
- Cập nhật script kiểm chứng API/xác thực để không phụ thuộc PostgreSQL thật hoặc ghi đè `models/tfidf.pkl`.

## Kết quả A6

NDCG@10 (66 người nhóm 6–20, 204 người nhóm 21–50, 322 người nhóm trên 50):

| Số phim trong lịch sử | Content-Based | Hybrid v4 |
|---|---:|---:|
| 6–20 | 0.0142 | 0.0853 |
| 21–50 | 0.0186 | 0.1104 |
| Trên 50 | 0.0250 | 0.1265 |

Nhóm tối đa 5 phim không có mẫu trong bộ dữ liệu theo cách chia T1/T2/T3 hiện tại.

## Kiểm tra

```powershell
python -m backend.auth.verify_auth
python -m backend.verify_wave1
python -m backend.verify_a7_before_after
python -m ml.verify_a4_a5
python -m ml.verify_a3
python -m ml.eval_learning_curve_a6
```

- [ ] Các script xác thực và tích hợp API chạy đạt.
- [ ] Báo cáo A6/A7 được kiểm tra trước khi merge.
- [ ] Không đưa `.env` hoặc bí mật thật vào PR.

## Tệp kết quả

- `ml/reports/a6_learning_curve.csv`
- `ml/reports/a6_learning_curve.json`
- `ml/reports/a6_learning_curve.png`
- `ml/reports/a7_before_after.json`
