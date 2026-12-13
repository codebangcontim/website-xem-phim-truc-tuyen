Web thể hiện phần thông minh như thế nào
Học máy chạy ngầm phía sau, người dùng không tự thấy được. Muốn người dùng (và giảng viên) nhìn thấy trí thông minh, giao diện phải làm rõ 3 điều:

Mỗi người thấy một nội dung khác nhau.
Hệ thống nói được vì sao đề xuất phim đó.
Người dùng vừa tương tác xong thì giao diện thay đổi theo.
Trong kế hoạch hiện tại, trí thông minh hiện ra ở 4 màn hình:

① Đăng ký: chọn phim ban đầu (Trụ cột 1, khởi động nguội)
Người dùng mới chọn 3–5 phim và vài thể loại. Ngay sau đó trang chủ đã có Top 10 riêng, không phải danh sách chung cho mọi người. Đây là lần đầu người dùng thấy hệ thống "hiểu" mình.

② Trang chủ: nơi thể hiện rõ nhất (Trụ cột 1)

┌──────────────────────────────────────────────────────────────────────┐
│ CineMatch          Tâm trạng: [Vui ▾]   Thời gian rảnh: [~ 90 phút ▾] │
├──────────────────────────────────────────────────────────────────────┤
│ TOP 10 DÀNH CHO BẠN                                                   │
│ [Poster] Gravity             [Poster] The Martian      [Poster] …     │
│ Vì bạn thích Interstellar    Bạn hay xem khoa học      ✦ KHÁM PHÁ     │
│                              viễn tưởng                Thử thể loại   │
│                                                        mới: tài liệu  │
├──────────────────────────────────────────────────────────────────────┤
│ VÌ BẠN THÍCH «INTERSTELLAR»   [Poster] [Poster] [Poster] [Poster] …   │
├──────────────────────────────────────────────────────────────────────┤
│ THỊNH HÀNH                    [Poster] [Poster] [Poster] [Poster] …   │
└──────────────────────────────────────────────────────────────────────┘
Mỗi phim có một dòng lý do, lấy từ đặc trưng đóng góp nhiều nhất trong LightGBM. Đây là dấu hiệu rõ nhất cho thấy hệ thống đang suy luận, không chọn ngẫu nhiên.
2 thẻ gắn nhãn "Khám phá", cho người dùng biết hệ thống đang chủ động giới thiệu phim mới lạ.
Đổi tâm trạng hoặc thời gian rảnh thì danh sách đổi ngay, kèm lý do kiểu "Dài 88 phút – vừa thời gian rảnh của bạn".
So hai tài khoản cạnh nhau, ví dụ một người thích phim hành động và một người thích phim tâm lý: hai trang chủ khác hẳn nhau.
③ Trang chi tiết phim (Trụ cột 1 và 3)
Mục "Phim tương tự" (TF-IDF + Cosine).
Các nút đánh giá sao, Thích, Thêm vào Yêu thích, Không quan tâm. Bấm xong hiện thông báo nhỏ "Đã cập nhật sở thích của bạn", để người dùng biết hành động của mình được hệ thống ghi nhận.
④ Quay lại trang chủ: thấy hệ thống vừa học (Trụ cột 3)
Danh sách và lý do đề xuất đã khác. Ví dụ: vừa chấm 5 sao 3 phim hài thì xuất hiện phim hài với lý do "Bạn vừa thích The Grand Budapest Hotel", còn phim vừa bấm "Không quan tâm" thì biến mất. Nên đánh dấu "Mới" trên các phim vừa vào danh sách để thay đổi dễ nhìn thấy. Đây là cảnh trước/sau trong video demo.

Hai chỗ trí thông minh chưa hiện ra trên web
Hai điểm này chưa có trong kế hoạch, nhưng mình nghĩ nên thêm:

Thiếu	Hiện tại nằm ở đâu	Đề xuất thêm
Trụ cột 3: người dùng không thấy hệ thống đã học được gì về mình	Chỉ có trong CSDL	Trang "Hồ sơ sở thích của bạn": biểu đồ thanh mức ưa thích từng thể loại, những phim gần đây ảnh hưởng nhiều nhất, nút xoá lịch sử. Chấm vài phim xong mở trang này là thấy cột thể loại thay đổi. Trang này cũng đáp ứng luôn phần quyền riêng tư.
Trụ cột 2: việc mô hình tốt lên theo thời gian chỉ có trong báo cáo và notebook	Script thực nghiệm	Trang "Hệ thống" (cho quản trị): phiên bản mô hình đang chạy, bảng các phiên bản kèm NDCG@10, biểu đồ v1→v4 từ thí nghiệm phát lại, lịch sử huấn luyện lại. Giảng viên nhìn thấy trụ cột 2 ngay trên web, không chỉ đọc trong báo cáo.