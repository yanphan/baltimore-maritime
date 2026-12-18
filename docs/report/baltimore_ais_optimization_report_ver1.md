# Báo cáo kết quả tối ưu điều phối và thứ tự tàu hàng khi luồng Baltimore bị chặn

Báo cáo trình bày cách dựng bài toán từ dữ liệu AIS, thuật toán di truyền (GA) đã dùng, kết quả và mức phụ thuộc của kết quả vào các tham số giả định. Mọi số liệu lấy từ các lượt chạy đã lưu trong `data/simulation/optimization/`.

<!-- cards -->
| Thông số | Giá trị |
| :--- | :--- |
| Thời điểm quyết định | 05:29 UTC, 26/03/2024 |
| Quy mô | 15 tàu, 1.979 lô quy đổi |
| Tất cả chờ | 1.792 lô trễ, 201,2 giờ trễ |
| Nghiệm của GA | 549 lô trễ, 54,5 giờ trễ |
| Mức giảm so với tất cả chờ | 69,36% số lô trễ |
| Trùng nghiệm chính xác | 20 trên 20 lần chạy |

## 1. Tóm tắt kết quả

Khi luồng vào cảng Baltimore bị chặn, mỗi tàu hoặc chờ luồng mở lại, hoặc chuyển sang cảng Virginia rồi chở hàng bằng đường bộ. Bài toán là chọn tàu nào chuyển và xếp thứ tự qua luồng cho các tàu còn lại, sao cho số lô hàng giao trễ ít nhất, sau đó là tổng số giờ trễ ít nhất.

| Câu hỏi | Kết quả | Mục |
| :--- | :--- | :--- |
| GA có tốt hơn các phương án cơ sở không? | Có, trong kịch bản gốc: 549 lô trễ, so với 898, 1.338 và 1.792 lô | 5 |
| Phần cải thiện đến từ đâu? | Từ cả việc chọn tàu chuyển cảng và thứ tự qua luồng; so với phương án ưu tiên theo g thì toàn bộ 349 lô đến từ thứ tự | 6 |
| Nghiệm của GA có phải tối ưu không? | Có, trong kịch bản này: bộ giải chính xác cho cùng giá trị | 7 |
| Kết quả có ổn định không? | 20 lần chạy với seed và cách khởi tạo khác nhau cho cùng giá trị mục tiêu | 7 |
| Kết quả có phụ thuộc giả định không? | Có, rất rõ: số lô trễ của GA thay đổi từ 0 đến 995 khi đổi từng tham số | 8 |

Vị trí, tốc độ và kích thước tàu lấy từ AIS. Năng lực luồng, giờ mở luồng, thời gian làm hàng và hạn giao là giả định. Vì vậy các con số dùng để so sánh phương án trong cùng kịch bản, không phải dự báo thiệt hại hay khuyến nghị điều hành.

## 2. Dữ liệu và tập tàu

Thời điểm quyết định t = 0 là 05:29 UTC ngày 26/03/2024, quanh lúc cầu Francis Scott Key sập. Dữ liệu là bảng `ais_clean` của mẫu 25 đến 27/03/2024. Tham số của tàu chỉ dùng điểm AIS tại hoặc trước t = 0. Trong 2 giờ trước đó có 79 tàu hàng phát tín hiệu trong khu vực.

Dữ liệu không có cảng đích, nên tập tàu hướng về Baltimore được suy ra theo quy tắc. Tàu đứng yên, tức tốc độ không quá 1 hải lý/giờ, được chọn khi nằm trong khu neo hoặc luồng Baltimore. Tàu đang chạy được chọn khi ở phía bắc vĩ độ 36,96 và có hướng đi từ 300 đến 360 độ hoặc từ 0 đến 45 độ. Tàu đã ở trong cảng bị loại vì không cần qua luồng để vào.

Quy tắc cho 15 tàu, gồm 12 tàu đang neo và 3 tàu đang chạy là ARAGONBORG, RCC CLASSIC và MSC ALINA. Dữ liệu sau t = 0 cho thấy cả ba tàu đang chạy đều có mặt ở một vùng của Baltimore, phù hợp với quy tắc. Với 12 tàu neo, ý định vào cảng chưa kiểm chứng được.

[Biểu đồ: Hình 1. Vị trí và số lô quy đổi của 15 tàu](../figures/optimization_report_ver1.html#fleet)

| Tàu | Dài (m) | Rộng (m) | Mớn nước (m) | Tới Baltimore (giờ) | Tới Virginia (giờ) | Số lô quy đổi | Mở luồng (giờ) | Qua luồng (giờ) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| ONE OCEAN | 229 | 32 | 6,5 | 0,00 | 12,11 | 67 | 36 | 1,5 |
| ARAGONBORG | 142 | 21 | 9,5 | 13,70 | 1,84 | 40 | 42 | 1,0 |
| BONAS | 188 | 32 | 7,1 | 0,00 | 12,12 | 60 | 36 | 1,0 |
| STAR MAJESTY | 190 | 32 | 7,0 | 0,00 | 12,33 | 60 | 36 | 1,0 |
| CSL TARANTAU | 220 | 30 | 9,0 | 0,00 | 12,05 | 84 | 42 | 1,5 |
| CSL KAJIKA | 229 | 32 | 7,8 | 0,00 | 12,30 | 81 | 36 | 1,5 |
| JUPITER | 225 | 32 | 14,5 | 0,00 | 12,09 | 148 | 48 | 2,0 |
| RCC CLASSIC | 200 | 32 | 8,7 | 5,96 | 3,71 | 79 | 42 | 1,0 |
| HL GLADSTONE | 292 | 45 | 11,9 | 0,00 | 12,17 | 222 | 48 | 2,0 |
| CSSC ROTTERDAM | 255 | 43 | 8,5 | 0,00 | 12,50 | 132 | 42 | 2,0 |
| BULK SPENCER | 290 | 45 | 14,3 | 0,00 | 12,19 | 265 | 48 | 2,0 |
| GCL GODAVARI | 255 | 43 | 14,4 | 0,00 | 16,59 | 224 | 48 | 2,0 |
| MSC ALINA | 300 | 48 | 12,3 | 0,64 | 11,11 | 251 | 48 | 2,0 |
| ARMIA KRAJOWA | 180 | 30 | 8,5 | 0,00 | 12,38 | 65 | 42 | 1,0 |
| STAR TRIUMPH | 289 | 45 | 10,9 | 0,00 | 12,27 | 201 | 42 | 2,0 |

Cả 15 tàu đều có đủ kích thước và mớn nước, và đều đủ điều kiện vào Virginia. Có 11 tàu neo không chạy lần nào trong phần dữ liệu trước t = 0, nên thời gian tới Virginia của chúng dùng vận tốc trung bình 10,0 hải lý/giờ, tính từ bốn tàu còn lại.

## 3. Mô hình và tham số

Mô hình theo tài liệu `docs/optimization_model.md`. Mỗi nghiệm gồm quyết định chuyển cảng của từng tàu và một thứ tự ưu tiên. Bộ giải mã sửa các vi phạm hạn ngạch ở Virginia, cho các tàu còn lại lần lượt qua luồng, rồi tính giờ giao hàng. Tàu chỉ vào luồng khi đã tới nơi, luồng đã mở cho mớn nước của nó, tàu trước đã ra khỏi luồng và khung giờ còn suất.

Hai nghiệm được so theo thứ tự ưu tiên: nghiệm khả thi đứng trước nghiệm bất khả thi, sau đó là số lô trễ thấp hơn, cuối cùng là tổng giờ trễ thấp hơn. Không dùng trọng số để gộp hai mục tiêu.

| Tham số | Giá trị | Nguồn |
| :--- | :--- | :--- |
| Hạn giao | 54 giờ sau khi tới vùng chờ | Giả định trong tài liệu mô hình |
| Số lô chuẩn của một tàu | 120 lô | Giả định trong tài liệu mô hình |
| Mớn nước tối đa vào Virginia | 15 m | Giả định trong tài liệu mô hình |
| Tổng suất tiếp nhận của Virginia | 10 tàu | Giả định trong tài liệu mô hình |
| Đường bộ từ Virginia | 6 giờ | Giả định trong tài liệu mô hình |
| Mở luồng cho mớn nước trên 11,5 m | 48 giờ | Giả định trong tài liệu mô hình |
| Mở luồng cho mớn nước đến 8 m và đến 11,5 m | 36 và 42 giờ | Đặt khi triển khai |
| Kỳ mô phỏng và khung thời gian | 120 giờ, mỗi khung 6 giờ | Đặt khi triển khai |
| Năng lực luồng Baltimore | 2 tàu mỗi khung | Đặt khi triển khai |
| Năng lực tiếp nhận của Virginia theo khung | 3 tàu mỗi khung | Đặt khi triển khai |
| Thời gian chiếm luồng | 1, 1,5 hoặc 2 giờ theo chiều dài và mớn nước | Đặt khi triển khai |
| Làm hàng tại mỗi cảng | 8 giờ | Đặt khi triển khai |
| Đường bộ từ Baltimore | 2 giờ | Đặt khi triển khai |

Các giá trị đặt khi triển khai chưa được đối chiếu với số liệu của cảng hay cơ quan hàng hải. Mục 8 xem xét kết quả thay đổi thế nào khi năm nhóm tham số thay đổi.

## 4. Thuật toán và cách chạy

GA tìm trên vectơ 30 số thực trong khoảng từ 0 đến 1. Nửa đầu quyết định chuyển cảng theo ngưỡng 0,5, nửa sau được sắp xếp để thành thứ tự ưu tiên. Chọn bố mẹ theo giải đấu, lai ghép một điểm và đột biến đặt lại ngẫu nhiên được giữ từ chương trình `ga.py` ban đầu. Phần bổ sung là giữ nguyên cá thể tốt nhất qua mỗi thế hệ và gán seed cho từng lần chạy để lặp lại được kết quả.

| Thiết lập | Giá trị |
| :--- | :--- |
| Kích thước quần thể | 50 cá thể |
| Số thế hệ | 1.000 |
| Xác suất đột biến mỗi phần tử | 0,1 |
| Cỡ giải đấu | 3 |
| Số cá thể giữ nguyên | 1 |
| Số lần chấm điểm mỗi lần chạy | 50.050 |
| Số lần chạy | 10 seed có ba phương án cơ sở trong quần thể đầu, 10 seed khởi tạo ngẫu nhiên |

Ba phương án cơ sở để so sánh là tất cả chờ theo thứ tự đến, chuyển cảng theo thứ tự đến, và ưu tiên theo chỉ số g. Chỉ số g là số lô nhân với số giờ trễ dự kiến nếu tàu qua luồng ngay khi sẵn sàng. Phương án ưu tiên theo g dùng chỉ số này cho cả việc chọn tàu chuyển và thứ tự qua luồng. Cả bốn phương án dùng cùng bộ giải mã, cùng dữ liệu và cùng ràng buộc.

## 5. Kết quả so sánh

[Biểu đồ: Hình 2. Số lô trễ và tổng giờ trễ của bốn phương án](../figures/optimization_report_ver1.html#compare)

| Phương án | Tàu chuyển cảng | Tàu giao trễ | Số lô trễ | Tổng giờ trễ | GA giảm số lô trễ |
| :--- | ---: | ---: | ---: | ---: | ---: |
| Tất cả chờ | 0 | 12 | 1.792 | 201,2 | 1.243 (69,36%) |
| Chuyển theo thứ tự đến | 6 | 8 | 1.338 | 102,0 | 789 (58,97%) |
| Ưu tiên theo g | 6 | 9 | 898 | 152,0 | 349 (38,86%) |
| GA | 6 | 6 | 549 | 54,5 | |

GA cho giá trị thấp nhất ở cả hai chỉ số. Hai phương án chuyển cảng còn lại đánh đổi lẫn nhau: ưu tiên theo g có ít lô trễ hơn, còn chuyển theo thứ tự đến có ít giờ trễ hơn. Phương án theo g chuyển các tàu nhiều hàng, nhưng xếp JUPITER lên đầu hàng đợi dù tàu này chắc chắn trễ, nên các tàu còn kịp hạn phải lùi lại và cả chín tàu ở lại đều trễ.

## 6. Lịch điều phối chi tiết

### Tàu chuyển sang Virginia

GA chuyển sáu tàu: ARAGONBORG, RCC CLASSIC, MSC ALINA, HL GLADSTONE, BULK SPENCER và GCL GODAVARI. Cả sáu đều giao trước hạn. Số tàu chuyển dừng ở 6 do hạn ngạch theo khung, không phải do tổng hạn ngạch 10 tàu. Có 12 tàu cùng tới Virginia trong khung từ giờ thứ 12 đến 18, trong khi khung này chỉ nhận 3 tàu. Ba tàu được chọn trong khung là ba tàu có nhiều lô quy đổi nhất.

### Tàu chờ qua luồng Baltimore

| Thứ tự | Tàu | Số lô | Vào luồng (giờ) | Giao hàng (giờ) | Hạn giao (giờ) | Trễ (giờ) |
| ---: | :--- | ---: | ---: | ---: | ---: | ---: |
| 1 | CSL KAJIKA | 81 | 36,0 | 47,5 | 54,0 | 0 |
| 2 | ONE OCEAN | 67 | 37,5 | 49,0 | 54,0 | 0 |
| 3 | STAR TRIUMPH | 201 | 42,0 | 54,0 | 54,0 | 0 |
| 4 | CSL TARANTAU | 84 | 44,0 | 55,5 | 54,0 | 1,5 |
| 5 | STAR MAJESTY | 60 | 48,0 | 59,0 | 54,0 | 5,0 |
| 6 | CSSC ROTTERDAM | 132 | 49,0 | 61,0 | 54,0 | 7,0 |
| 7 | ARMIA KRAJOWA | 65 | 54,0 | 65,0 | 54,0 | 11,0 |
| 8 | JUPITER | 148 | 55,0 | 67,0 | 54,0 | 13,0 |
| 9 | BONAS | 60 | 60,0 | 71,0 | 54,0 | 17,0 |

STAR TRIUMPH giao đúng giờ thứ 54, tức không còn thời gian dự phòng. Nếu tàu này chậm thêm dù rất ít, 201 lô của nó sẽ tính là trễ. Lịch vì thế nhạy với sai lệch nhỏ, và mô hình hiện chưa tính đến bất định này.

[Biểu đồ: Hình 3. Lịch của GA và của phương án ưu tiên theo g](../figures/optimization_report_ver1.html#schedule)

### Vai trò của thứ tự qua luồng

Phương án ưu tiên theo g chuyển đúng sáu tàu giống GA. Chênh lệch 349 lô giữa hai phương án vì vậy đến hoàn toàn từ thứ tự qua luồng. Để tách hai loại quyết định, bộ giải chính xác giữ nguyên tàu được chuyển của từng phương án và tìm thứ tự qua luồng tốt nhất.

[Biểu đồ: Hình 4. Số lô trễ trước và sau khi chỉ xếp lại hàng đợi](../figures/optimization_report_ver1.html#split)

| Cách chọn tàu chuyển | Thứ tự gốc: lô trễ | Thứ tự gốc: giờ trễ | Thứ tự tốt nhất: lô trễ | Thứ tự tốt nhất: giờ trễ |
| :--- | ---: | ---: | ---: | ---: |
| Tất cả chờ | 1.792 | 201,2 | 1.511 | 199,9 |
| Chuyển theo thứ tự đến | 1.338 | 102,0 | 1.140 | 77,0 |
| Ưu tiên theo g | 898 | 152,0 | 549 | 54,5 |

Chỉ xếp lại hàng đợi mà không chuyển tàu nào thì số lô trễ giảm 281 lô. Muốn đạt 549 lô cần cả hai: chọn đúng tàu để chuyển và xếp đúng thứ tự cho các tàu ở lại.

## 7. Kiểm chứng và độ ổn định

Nghiệm của GA được đối chiếu với một bộ giải chính xác dùng quy hoạch động trên các tập con của 15 tàu. Phần tính lịch của bộ giải này được viết riêng, không dùng lại bộ giải mã của GA. Bộ giải cho giá trị tối ưu 549 lô và 54,5 giờ, trùng với GA, và cũng chọn sáu tàu chuyển cảng như trên.

[Biểu đồ: Hình 5. Quá trình hội tụ trong 50 thế hệ đầu](../figures/optimization_report_ver1.html#convergence)

| Chỉ số | Có phương án cơ sở | Khởi tạo ngẫu nhiên |
| :--- | ---: | ---: |
| Số seed đạt giá trị tối ưu | 10 trên 10 | 10 trên 10 |
| Thế hệ tìm ra nghiệm, trung vị | 9 | 11,5 |
| Thế hệ tìm ra nghiệm, nhỏ nhất đến lớn nhất | 4 đến 48 | 6 đến 20 |
| Thời gian mỗi lần chạy, trung vị (giây) | 3,66 | 3,71 |

Với bộ dữ liệu này, 1.000 thế hệ là nhiều hơn mức cần thiết. Chưa thấy lợi ích rõ ràng của việc đưa phương án cơ sở vào quần thể đầu, vì hai nhóm đều đạt tối ưu và khoảng số thế hệ chồng lên nhau.

Giá trị mục tiêu giống nhau nhưng lịch thì không duy nhất. Mười seed của lượt chính chọn cùng sáu tàu chuyển cảng nhưng cho mười thứ tự qua luồng khác nhau. Bảng ở mục 6 là nghiệm của seed 1, một trong nhiều lịch có cùng giá trị.

Bộ test của dự án so bộ giải chính xác với cách duyệt toàn bộ nghiệm trên 25 bài toán ngẫu nhiên 5 tàu, so GA trên 3 bài toán như vậy, và kiểm tra các ràng buộc trên 200 nghiệm ngẫu nhiên.

## 8. Độ nhạy với tham số giả định

Mỗi lần chỉ một tham số thay đổi, các tham số khác giữ giá trị gốc. Có 20 kịch bản khác nhau, tính cả kịch bản gốc. Mỗi kịch bản chạy GA với 3 seed và đối chiếu với bộ giải chính xác. GA đạt giá trị tối ưu ở cả 3 seed trong mọi kịch bản.

[Biểu đồ: Hình 6. Số lô giao trễ khi thay đổi từng tham số](../figures/optimization_report_ver1.html#sensitivity)

| Tham số | Giá trị | Tất cả chờ | Theo thứ tự đến | Ưu tiên theo g | GA | GA: giờ trễ |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| Kịch bản gốc | | 1.792 | 1.338 | 898 | 549 | 54,5 |
| Tàu qua luồng mỗi khung (gốc 2) | 1 | bất khả thi | 1.338 | 898 | 616 | 164,0 |
| | 3 | 1.708 | 1.338 | 898 | 489 | 24,0 |
| | 4 | 1.708 | 1.338 | 898 | 429 | 14,5 |
| Tàu Virginia nhận mỗi khung (gốc 3) | 1 | 1.792 | 1.378 | 1.423 | 995 | 109,5 |
| | 2 | 1.792 | 1.338 | 1.120 | 771 | 73,5 |
| | 4 | 1.792 | 1.257 | 563 | 401 | 36,5 |
| | 5 | 1.792 | 1.257 | 479 | 269 | 23,5 |
| Dời giờ mở luồng (gốc 0) | −12 | 1.257 | 755 | 755 | 60 | 5,0 |
| | −6 | 1.627 | 1.109 | 1.109 | 269 | 23,5 |
| | +6 | 1.912 | 1.422 | 898 | 778 | 97,5 |
| | +12 | 1.979 | 1.422 | 898 | 898 | 150,0 |
| | +24 | 1.979 | 1.422 | 898 | 898 | 258,0 |
| Hạn giao, giờ (gốc 54) | 48 | 1.912 | 1.422 | 898 | 778 | 97,5 |
| | 60 | 1.627 | 1.109 | 1.109 | 269 | 23,5 |
| | 66 | 1.257 | 755 | 755 | 60 | 5,0 |
| | 72 | 860 | 266 | 266 | 0 | 0,0 |
| Giờ làm hàng ở cả hai cảng (gốc 8) | 4 | 1.708 | 1.257 | 898 | 417 | 32,5 |
| | 12 | 1.852 | 1.422 | 898 | 750 | 81,5 |
| | 16 | 1.979 | 1.422 | 898 | 898 | 114,0 |

Khi luồng chỉ cho 1 tàu mỗi khung, phương án tất cả chờ không xếp hết tàu trong 120 giờ nên không có số lô trễ để so sánh.

Lợi thế của GA không giống nhau ở mọi kịch bản. Khi luồng mở muộn thêm từ 12 giờ, hoặc làm hàng mất 16 giờ, GA chỉ bằng phương án ưu tiên theo g về số lô trễ. Lúc đó mọi tàu ở lại đều trễ, nên thứ tự qua luồng chỉ còn ảnh hưởng tới số giờ trễ. Ngược lại, khi hạn giao dài hơn hoặc luồng mở sớm hơn, có thêm tàu kịp hạn và GA giảm được nhiều hơn.

Năng lực theo khung của Virginia có ảnh hưởng lớn: từ 1 lên 5 tàu mỗi khung, số lô trễ của GA giảm từ 995 còn 269. Đây là tham số nên có số liệu thực trước tiên, cùng với giờ mở luồng và hạn giao.

## 9. Đối chiếu với diễn biến trong dữ liệu

Dữ liệu còn khoảng 42,5 giờ sau t = 0. Trong thời gian đó, không tàu nào đang ở ngoài cảng lúc t = 0 xuất hiện trong vùng cảng Baltimore. Bảng dưới là điểm AIS cuối của sáu tàu GA chuyển đi và của JUPITER, tàu duy nhất trong nhóm ở lại đã rời khu neo.

| Tàu | Quyết định của GA | Vĩ độ của điểm cuối | Thời điểm (UTC) |
| :--- | :--- | ---: | :--- |
| MSC ALINA | Chuyển Virginia | 36,83 | 26/03, 23:33 |
| GCL GODAVARI | Chuyển Virginia | 36,80 | 27/03, 05:37 |
| HL GLADSTONE | Chuyển Virginia | 37,90 | 27/03, 23:59 |
| BULK SPENCER | Chuyển Virginia | 38,92 | 27/03, 23:58 |
| ARAGONBORG | Chuyển Virginia | 38,96 | 27/03, 23:59 |
| RCC CLASSIC | Chuyển Virginia | 39,45 | 27/03, 00:10 |
| JUPITER | Chờ ở Baltimore | 36,77 | 26/03, 23:29 |

Ba trong sáu tàu được GA chuyển đi đã chạy về phía nam, và JUPITER cũng đi về phía nam dù mô hình để tàu này chờ. Tám tàu còn lại vẫn ở khu neo. AIS không cho biết lý do hay cảng đích, nên bảng này chỉ là quan sát, không xác nhận cũng không bác bỏ mô hình.

## 10. Hạn chế

| Hạn chế | Ảnh hưởng |
| :--- | :--- |
| Nhiều tham số vận hành là giả định | Giá trị tuyệt đối của số lô và giờ trễ không dùng để dự báo |
| Tập tàu suy ra từ vị trí và hướng đi | Có thể chọn nhầm hoặc bỏ sót tàu; các tàu neo gần cửa vịnh không được đưa vào |
| Số lô quy đổi theo kích thước tàu | Không phản ánh loại hàng và lượng hàng thực tế |
| Khoảng cách tính thẳng trên mặt cầu | Không theo đường chạy trong vịnh, nên thời gian tới cảng có thể bị đánh giá thấp |
| 11 tàu dùng vận tốc trung bình | Thời gian tới Virginia của chúng gần như bằng nhau, nên cùng dồn vào một khung giờ |
| Mọi thời gian là giá trị cố định | Lịch không có dự phòng, như trường hợp STAR TRIUMPH |
| Mớn nước do tàu tự khai | Sai số ảnh hưởng tới giờ mở luồng và điều kiện vào Virginia |
| Chỉ có 15 tàu tại một thời điểm | Chất lượng GA khi có nhiều tàu hơn là chưa đo |

Ở quy mô 15 tàu, bộ giải chính xác đã đủ dùng. Kết quả vì vậy cho thấy GA hoạt động đúng, chưa chứng minh GA cần thiết. Lợi ích của thuật toán gần đúng, nếu có, chỉ thể hiện khi số tàu vượt mức bộ giải chính xác xử lý được.

## 11. Kết luận và hướng tiếp theo

Trong kịch bản gốc, GA giảm số lô giao trễ từ 1.792 còn 549 so với để tất cả tàu chờ, và đạt đúng giá trị tối ưu. So với phương án ưu tiên theo g, phần cải thiện đến từ thứ tự qua luồng. Khi mọi tàu ở lại đều không thể kịp hạn, lợi thế về số lô biến mất và chỉ còn ở số giờ trễ.

| Việc nên làm | Lý do |
| :--- | :--- |
| Thay giả định bằng số liệu của cảng và cơ quan hàng hải | Kết quả thay đổi mạnh theo năng lực tiếp nhận, giờ mở luồng và hạn giao |
| Thử với nhiều tàu hơn và nhiều thời điểm | Đánh giá GA ở quy mô bộ giải chính xác không xử lý được |
| Thêm thời gian dự phòng hoặc mô phỏng ngẫu nhiên | Lịch hiện tại nhạy với chậm trễ nhỏ |
| So với thuật toán metaheuristic khác | Khung chấm điểm đã tách khỏi thuật toán tìm kiếm |

## 12. Phụ lục: tệp kết quả và cách chạy lại

| Nội dung | Vị trí trong `data/simulation/optimization/` |
| :--- | :--- |
| Lượt chính, có phương án cơ sở | `bridge_20240326_ga_r1/` |
| Lượt khởi tạo ngẫu nhiên | `bridge_20240326_ga_random_start_r1/` |
| Độ nhạy và nghiệm chính xác | `bridge_20240326_sensitivity_r1/` |

| Việc | Lệnh chạy trong image `docker-app`, tại thư mục gốc của dự án |
| :--- | :--- |
| Chạy GA từ dữ liệu AIS | `python -m src.optimization.run --run-id <tên lượt> --seeds 10` |
| Chạy lại từ bộ tàu đã lưu | Thêm `--instance data/simulation/optimization/bridge_20240326_ga_r1/instance.json` |
| Khởi tạo ngẫu nhiên | Thêm `--no-baseline-start` |
| Độ nhạy và nghiệm chính xác | `python -m src.optimization.sensitivity --instance <instance.json> --run-id <tên lượt>` |
| Vẽ lại biểu đồ | `python -m src.visualization.plot_optimization` |
| Dựng lại báo cáo HTML | `python -m src.visualization.build_report` |
