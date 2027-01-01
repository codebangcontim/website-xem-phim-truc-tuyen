# BÁO CÁO CHỨC NĂNG TRANG QUẢN TRỊ CINEMATCH

**Hệ thống:** CineMatch – Website xem trailer và gợi ý phim cá nhân hoá  
**Khu vực:** Trang quản trị `/admin` (chạy trong backend FastAPI, giao diện SQLAdmin, tiếng Việt)  
**Ngày lập:** 31/12/2026

---

## 1. Giới thiệu chung

Trang quản trị CineMatch là nơi quản trị viên điều hành toàn bộ hệ thống trên trình duyệt, gồm:

- Quản lý kho phim: thêm, sửa, xoá, tìm kiếm, lọc, xem chi tiết, lưu nháp.
- Quản lý người dùng: thêm, sửa, đổi vai trò, khoá/mở, đặt lại mật khẩu.
- Xem thống kê tổng hợp về kho phim, người dùng và tương tác.
- Theo dõi và bấm huấn luyện lại mô hình gợi ý ở chế độ chạy nền.
- Tự quản lý tài khoản quản trị đang đăng nhập và đổi mật khẩu.

Trang `/admin` chỉ dành cho tài khoản có vai trò **Quản trị viên** và đang hoạt động. Nếu chưa đăng nhập, mọi đường dẫn đều chuyển về trang đăng nhập. Trang quản trị React cũ đã được bỏ; mọi chức năng quản trị tập trung tại `/admin`.

**Cấu trúc menu chính:**

| Mục trên menu | Đường dẫn | Chức năng chính |
|---|---|---|
| Thống kê | `/admin/stats` | Xem chỉ số tổng quan, top phim, phân bố hành vi, thể loại |
| Phim | `/admin/movie/list` | Quản lý kho phim và bản nháp |
| Người dùng | `/admin/user/list` | Quản lý tài khoản |
| Huấn luyện lại | `/admin/retrain` | Theo dõi tương tác và huấn luyện lại mô hình |
| Tài khoản | `/admin/account` | Thông tin cá nhân và đổi mật khẩu quản trị viên |
| Đăng xuất | `/admin/logout` | Kết thúc phiên đăng nhập |

---

## 2. Đăng nhập, bảo mật và phân quyền

- **Đăng nhập:** dùng tên đăng nhập và mật khẩu của tài khoản có vai trò Quản trị viên. Sai thông tin báo lỗi tiếng Việt, không tiết lộ tài khoản có tồn tại hay không.
- **Đăng xuất:** xoá phiên đăng nhập hiện tại.
- **Phiên đăng nhập:** lưu bằng cookie có ký bảo vệ; không thể tự sửa nội dung phiên từ trình duyệt.
- **Mật khẩu:** chỉ lưu dạng băm bcrypt trong CSDL; không hiển thị mật khẩu hay chuỗi băm ở danh sách, trang chi tiết, biểu mẫu, chức năng xuất dữ liệu.
- **Bảo đảm luôn có quản trị viên:** hệ thống tự tạo tài khoản quản trị đầu tiên khi CSDL chưa có ai. Với mọi thao tác sau đó, hệ thống **không cho xoá, không cho khoá và không cho hạ vai trò quản trị viên cuối cùng đang hoạt động**. Thao tác vi phạm bị chặn kèm thông báo giải thích.
- **Tự bảo vệ tài khoản:** quản trị viên đổi mật khẩu của chính mình tại trang Tài khoản; muốn đổi mật khẩu người khác thì dùng chức năng sửa người dùng.

---

## 3. Trang Thống kê (`/admin/stats`)

Trang mặc định sau khi vào `/admin/`. Chỉ hiển thị **số liệu tổng hợp**, không hiển thị ai đã xem hay thích phim nào.

**Dải chỉ số tổng quan (KPI):**
- Tổng số phim trong kho.
- Người dùng đã đăng ký.
- Lượt hiển thị / lượt tương tác.
- Phiên bản mô hình gợi ý đang dùng (kèm giải thích khi rê chuột).

**Các bảng và biểu đồ:**
- **Top 10 phim được xem / tương tác nhiều nhất:** tổng tương tác, lượt xem (xem + xem hết), lượt thích, điểm đánh giá trung bình. Bấm tên phim để mở trang chi tiết phim.
- **Phân bố theo hành vi:** hiển thị, nhấn vào, xem chi tiết, bấm phát, xem, xem hết, thích, thêm vào danh sách, bỏ qua, không quan tâm, không thích, xem ngắn dưới 10 giây… kèm số lượng và tỷ lệ %.
- **Phân bố theo loại tín hiệu và lọc nhiễu:** tín hiệu dương mạnh/yếu, trung tính, tín hiệu âm, nhiễu (xem dưới 10 giây); giải thích tín hiệu âm bị loại khỏi gợi ý và phiên xem ngắn bị ghi nhiễu để không làm lệch sở thích.
- **Top 10 thể loại phổ biến nhất:** số phim và tỷ lệ %, tên thể loại hiển thị tiếng Việt (dữ liệu gốc tiếng Anh được giữ nguyên trong CSDL).

---

## 4. Quản lý phim (`/admin/movie`)

### 4.1. Danh sách phim

- Hiển thị 50 phim mỗi trang, sắp xếp mặc định theo mã phim giảm dần.
- **Tìm kiếm** theo: tiêu đề, đạo diễn, diễn viên, từ khoá, thể loại.
- **Bộ lọc:**
  - Năm phát hành: đúng năm / sau năm / trước năm.
  - Điểm đánh giá: bằng / cao hơn / thấp hơn.
  - Thời lượng: bằng / dài hơn / ngắn hơn (phút).
  - Phim người lớn: có / không.
  - Khớp TMDB: có / không.
- **Sắp xếp** theo mã phim, tiêu đề, năm, điểm đánh giá, số phiếu, độ phổ biến, thời lượng, ngày tạo.
- **Xem chi tiết** đầy đủ từng phim (thông tin cơ bản, thể loại, từ khoá, ảnh, trailer, mã TMDB/IMDb, thời gian tạo/cập nhật).
- **Xuất dữ liệu** danh sách phim (CSV/JSON).
- **Xoá mục đã chọn** (hỗ trợ chọn nhiều phim cùng lúc).
- Hiển thị **thời gian theo giờ Việt Nam**, thể loại đã dịch sang tiếng Việt; các cột kỹ thuật được đổi tên dễ hiểu.

### 4.2. Thêm phim mới

Biểu mẫu được gom thành 3 nhóm, mỗi ô có ghi chú ngắn:

1. **Thông tin cơ bản:** mã phim (tự điền theo mã lớn nhất + 1, khoá không cho sửa), tiêu đề (bắt buộc), năm, thể loại, thời lượng, điểm trung bình, phim người lớn, tóm tắt, đạo diễn, diễn viên.
   - **Thể loại** chọn bằng ô tick nhiều lựa chọn, nhãn tiếng Việt (Hành động, Phiêu lưu, Hoạt hình, Hài, Chính kịch, Khoa học viễn tưởng, Kinh dị…), khi lưu vẫn ghi mã chuẩn tiếng Anh (`Action|Sci-Fi`).
   - Có ô **"Thêm thể loại mới"** ngay dưới: nhập một hoặc nhiều thể loại mới cách nhau bằng dấu phẩy; thể loại mới được lưu cùng phim và lần sau tự có ô tick để chọn cho phim khác. Nhập tên tiếng Việt trùng thể loại chuẩn sẽ tự đổi về mã chuẩn, không tạo trùng lặp.
2. **Ảnh poster & trailer:**
   - **Đường dẫn ảnh:** dán link ảnh đầy đủ hoặc đường dẫn TMDB dạng `/abc.jpg`; để trống thì hệ thống tự tìm poster theo tên phim.
   - **Mã trailer YouTube:** dán link YouTube hoặc mã video 11 ký tự; hệ thống tự rút về mã chuẩn. Để trống thì trang phim chỉ có nút tìm trailer trên YouTube.
3. **Thông tin thêm (không bắt buộc):** từ khoá (giúp gợi ý và tìm kiếm theo nội dung tốt hơn), độ phổ biến, số phiếu, mã TMDB, mã IMDb.

**Tự xử lý của hệ thống khi lưu:**
- Tự đồng bộ "Thể loại (gộp)" theo thể loại đã chọn.
- Tự đánh dấu **"Khớp TMDB"** nếu có nhập mã TMDB.
- Đánh dấu phim là **"Phim thêm từ quản trị"** → phim tự xuất hiện ở hàng **"Phim mới thêm gần đây"** trên trang chủ người dùng.
- Thêm phim vào kho gợi ý (chỉ mục nội dung TF-IDF) và nạp lại kho phim cho bộ khuyến nghị, không cần khởi động lại server.
- Lưu thật thành công thì bản nháp tương ứng (nếu có) tự bị xoá.

### 4.3. Sửa phim

- Giữ nguyên mã phim, không cho đổi mã khi sửa.
- Hiển thị sẵn các thể loại đã lưu thành ô tick; sửa thể loại thì "Thể loại (gộp)" cập nhật theo; nếu không đổi thể loại thì dữ liệu gộp gốc (gồm thể loại TMDB) được giữ nguyên.
- Các ô kỹ thuật (thể loại gộp, thể loại TMDB, thẻ, khớp TMDB) không bắt người dùng nhập; hệ thống tự xử lý.
- Lưu xong cập nhật ngay chỉ mục gợi ý và kho phim; thay đổi hiển thị trên website người dùng (tên, mô tả, ảnh, trailer, thể loại…).

### 4.4. Xoá phim

- Xoá phim khỏi CSDL, gỡ khỏi chỉ mục nội dung TF-IDF và nạp lại kho phim cho bộ khuyến nghị để phim không còn được gợi ý.
- Có hộp thoại xác nhận trước khi xoá; thao tác xoá không thể hoàn tác.
- Nếu bước đồng bộ chỉ mục gặp lỗi, lỗi chỉ được ghi log, không làm hỏng thao tác lưu/xoá chính.

### 4.5. Lưu nháp phim

- Nút **"Lưu nháp"** ở form thêm/sửa phim: lưu tạm thông tin (kể cả thể loại, thể loại mới, ảnh, trailer, từ khoá…) mà **không** đưa phim vào kho, không hiện trên website.
- Trang danh sách phim có nút **"Bản nháp"** kèm số lượng; bấm vào xem danh sách bản nháp để **tiếp tục nhập** hoặc **xoá nháp**. Mỗi phim chỉ giữ một bản nháp; lưu lại thì ghi đè bản cũ.
- Khi bấm quay lại danh sách phim từ form thêm phim, có hộp thoại hỏi: ở lại nhập tiếp, không lưu và quay lại, hoặc lưu nháp rồi quay lại. Bộ lọc đang dùng được giữ nguyên.
- Mở lại bản nháp sẽ tự điền sẵn các ô đã nhập, kể cả các ô tick thể loại. Lưu thật thành công thì nháp tự xoá.

### 4.6. "Khớp TMDB" là gì?

- TMDB là kho dữ liệu phim bên ngoài dùng để bổ sung thông tin (tóm tắt, ảnh, diễn viên, từ khoá…). **"Khớp TMDB"** là cờ cho biết phim đã lấy được dữ liệu từ TMDB hay chưa.
- Cờ này **không ảnh hưởng** đến gợi ý, tìm kiếm, hiển thị phim hay phân quyền. Nó chỉ phục vụ kiểm tra chất lượng dữ liệu (lọc phim chưa khớp để bổ sung thông tin).
- Với phim thêm mới, hệ thống tự đánh dấu: có nhập mã TMDB → "Có", để trống → "Không". Người dùng không phải nhập tay.

---

## 5. Quản lý người dùng (`/admin/user`)

### 5.1. Danh sách người dùng

- Hiển thị 50 tài khoản mỗi trang: mã người dùng, tên đăng nhập, email, họ tên, vai trò, trạng thái hoạt động, ngày tạo.
- **Tìm kiếm** theo tên đăng nhập, email, họ tên.
- **Bộ lọc:** vai trò (Người dùng / Quản trị viên), trạng thái (đang hoạt động / đã khoá), ngày tạo (đúng ngày / sau ngày / trước ngày).
- **Che bớt thông tin ở danh sách:** email hiển thị dạng `ngu***@gmail.com`, họ tên dạng `Nguyễn ***`. Dữ liệu trong CSDL vẫn lưu đầy đủ; trang chi tiết và form sửa hiển thị đầy đủ để quản trị viên làm việc.
- **Xuất dữ liệu** danh sách người dùng (CSV/JSON), không gồm mật khẩu băm.
- **Xoá tài khoản** (có xác nhận; bị chặn nếu là quản trị viên hoạt động cuối cùng).

### 5.2. Thêm người dùng

- Nhập tên đăng nhập, email, họ tên, vai trò, trạng thái hoạt động, mật khẩu và nhập lại mật khẩu.
- **Mật khẩu bắt buộc** khi tạo mới: tối thiểu 6 ký tự, tối đa 128 ký tự; nhập lại phải khớp.
- Có nút **hiện/ẩn mật khẩu** ở mọi ô mật khẩu để kiểm tra trước khi lưu.
- Nút **"Quay lại danh sách người dùng"**; không có lưu nháp ở phần người dùng; có ghi chú thông tin chưa lưu sẽ không được giữ lại.
- Lưu xong quay về danh sách người dùng kèm thông báo **"Đã thêm người dùng mới thành công."**

### 5.3. Sửa người dùng

- Sửa thông tin, đổi vai trò, khoá/mở tài khoản (trạng thái "Đang hoạt động").
- Đặt lại mật khẩu: nhập mật khẩu mới hai lần; **để trống cả hai ô để giữ nguyên** mật khẩu cũ. Cùng quy tắc 6–128 ký tự và nhập lại phải khớp.
- Không cho hạ vai trò hoặc khoá quản trị viên đang hoạt động cuối cùng; thông báo lỗi tiếng Việt rõ ràng.
- Lưu xong thông báo **"Đã cập nhật thông tin người dùng thành công."**

### 5.4. Chính sách hiển thị dữ liệu cá nhân

- Quản trị viên chỉ xem thông tin tài khoản cần thiết để quản lý (tên đăng nhập, email, họ tên, vai trò, trạng thái, ngày tạo/cập nhật).
- **Không hiển thị lịch sử xem phim hay tương tác của từng người dùng.** Phần tương tác chỉ tổng hợp theo phim và hành động.
- Không hiển thị mật khẩu dưới mọi hình thức.

---

## 6. Trang Huấn luyện lại (`/admin/retrain`)

### 6.1. Theo dõi trạng thái mô hình

- Phiên bản mô hình đang dùng (hiện tại: **v4**).
- Trạng thái lần huấn luyện gần nhất: chưa chạy / đang chạy nền / hoàn tất đạt kiểm tra chất lượng / hoàn tất không đạt kiểm tra chất lượng / thất bại.
- Thời gian bắt đầu, thời gian kết thúc (giờ Việt Nam), phiên bản mới (nếu có), kết quả kiểm tra chất lượng và thông báo của hệ thống.

### 6.2. Theo dõi dữ liệu huấn luyện (tổng hợp)

- Tổng số tương tác; số tương tác hợp lệ để huấn luyện; mức tối thiểu cần thiết (**20 tương tác hợp lệ**); số tài khoản có tương tác.
- Thanh tiến độ và thông báo còn thiếu bao nhiêu tương tác hợp lệ để bật nút.
- Bảng **phim được tương tác nhiều nhất** (tổng tương tác, điểm đánh giá trung bình, có kiểm tra phim còn trong kho hay không).
- **Phân bố theo hành động** (thích, không thích, xem, xem hết, bỏ qua…).
- Ghi chú riêng tư: chỉ hiển thị số liệu tổng hợp theo phim và hành động; không hiển thị tên, email hay lịch sử xem của từng người dùng.

### 6.3. Điều khiển huấn luyện lại

- Nút **"Bắt đầu huấn luyện lại"** chỉ bật khi có đủ tối thiểu 20 tương tác hợp lệ; chưa đủ thì nút bị khoá và có thông báo cần thêm bao nhiêu.
- Khi bấm chạy, tác vụ chạy ở chế độ **nền** (không bắt người dùng chờ); mỗi lúc chỉ chạy một lần, bấm lần nữa khi đang chạy không tạo thêm tác vụ.
- Trang tự làm mới sau vài giây khi đang chạy để cập nhật trạng thái, không cần bấm lại.
- **Kiểm tra chất lượng trước khi áp dụng:** phiên bản mới chỉ được đưa vào sử dụng khi chất lượng gợi ý không kém phiên bản đang dùng; nếu không đạt thì giữ nguyên phiên bản cũ và báo rõ.
- Nút **"Hướng dẫn & quy trình"** mở bảng hướng dẫn gồm 3 phần: cách hoạt động, quy trình nên thực hiện, lưu ý và cảnh báo. Các chỉ số trong bảng tương tác có biểu tượng dấu hỏi để giải thích.

> **Số liệu tại thời điểm lập báo cáo:** CSDL thật có 4 lượt tương tác, trong đó **3/20 tương tác hợp lệ**, nên nút huấn luyện lại đang bị khoá chờ thêm dữ liệu.

---

## 7. Trang Tài khoản (`/admin/account`)

- Hiển thị thông tin của quản trị viên đang đăng nhập: tên đăng nhập, họ tên, email, vai trò, trạng thái, thời gian tạo và cập nhật gần nhất.
- Có liên kết sang mục Người dùng để sửa họ tên/email của chính mình.
- **Đổi mật khẩu:** nhập mật khẩu hiện tại, mật khẩu mới, nhập lại mật khẩu mới. Điều kiện: mật khẩu hiện tại phải đúng; mật khẩu mới dài 6–128 ký tự; khác mật khẩu hiện tại; nhập lại phải khớp. Lỗi hiển thị bằng tiếng Việt ngay trên trang.
- Đổi thành công quay lại trang Tài khoản kèm thông báo xanh **"Đã đổi mật khẩu. Hãy dùng mật khẩu mới ở lần đăng nhập sau."**
- Ô mật khẩu cũng có nút hiện/ẩn mật khẩu. Mật khẩu băm không bao giờ hiển thị.

---

## 8. Đồng bộ tự động với website người dùng

- **Thêm phim mới:** phim vào kho ngay, được thêm vào chỉ mục nội dung TF-IDF, nạp lại kho cho bộ khuyến nghị và tự hiện ở hàng **"Phim mới thêm gần đây"** trên trang chủ.
- **Sửa phim:** thông tin mới (tên, tóm tắt, thể loại, ảnh, trailer…) có hiệu lực ngay trên trang chủ, trang chi tiết và tìm kiếm; chỉ mục gợi ý được cập nhật.
- **Xoá phim:** phim biến mất khỏi kho, khỏi gợi ý và khỏi hàng phim mới.
- **Trạng thái người dùng:** vai trò và trạng thái hoạt động được dùng khi đăng nhập và phân quyền.
- **Ghi chú kỹ thuật:** việc thêm/sửa/xoá phim chỉ cập nhật chỉ mục nội dung và nạp lại kho gợi ý, **không** tự huấn luyện lại SVD/LightGBM; muốn huấn luyện lại phải dùng trang Huấn luyện lại và đạt kiểm tra chất lượng.

**Số liệu hiện tại (31/12/2026):** kho có **9.735 phim** (gồm phim mới thêm «Chị Chị Em Em»), mô hình đang dùng **v4**, 4 tương tác (3 hợp lệ).

---

## 9. Những điểm chưa có hoặc cần lưu ý

- **Ảnh poster** nhập bằng liên kết (link ảnh hoặc đường dẫn TMDB), chưa có chức năng tải ảnh trực tiếp từ máy tính lên.
- **Trailer** chỉ nhúng được từ YouTube (link hoặc mã video); nguồn khác chỉ có nút mở tìm kiếm.
- **Không xem lịch sử xem phim của từng người dùng** (theo yêu cầu riêng tư); chỉ xem số liệu tổng hợp.
- **Chưa có chức năng gửi email đặt lại mật khẩu**; quản trị viên đặt lại mật khẩu cho người dùng bằng chức năng sửa người dùng.
- **Phân quyền một cấp:** chỉ phân biệt Quản trị viên và Người dùng; chưa có nhiều mức quyền khác nhau.
- **Xoá phim/tài khoản không thể hoàn tác**, chỉ nên xoá khi đã chắc chắn.
- **Huấn luyện lại** cần tối thiểu 20 tương tác hợp lệ; khi chưa đủ dữ liệu, nút bị khoá (tính năng đúng thiết kế).
- **Xuất dữ liệu** người dùng không gồm mật khẩu băm; xuất dữ liệu phim là toàn bộ thông tin phim.

---

## 10. Kết luận

Trang quản trị `/admin` hiện đã bao phủ các công việc điều hành chính của CineMatch:

1. **Quản lý nội dung phim trọn vòng đời:** xem, tìm kiếm, lọc, thêm, sửa, xoá, lưu nháp, xuất dữ liệu, kèm ảnh poster, trailer YouTube, thể loại chọn sẵn tiếng Việt và thêm thể loại mới.
2. **Quản lý tài khoản an toàn:** thêm/sửa người dùng, đặt lại mật khẩu, khoá/mở, phân vai trò, che bớt thông tin cá nhân ở danh sách, không lộ mật khẩu, luôn bảo vệ quản trị viên cuối cùng.
3. **Theo dõi hệ thống bằng số liệu tổng hợp:** thống kê phim, người dùng, tương tác, hành vi, tín hiệu, thể loại, phiên bản mô hình.
4. **Vận hành mô hình gợi ý:** quan sát dữ liệu tương tác và huấn luyện lại chạy nền có kiểm tra chất lượng trước khi áp dụng.
5. **Tự quản lý tài khoản quản trị:** xem thông tin cá nhân và tự đổi mật khẩu an toàn.

Tất cả chức năng dùng giao diện tiếng Việt, có ghi chú hướng dẫn, thông báo thành công/lỗi rõ ràng và cập nhật dữ liệu website người dùng ngay sau khi lưu.
