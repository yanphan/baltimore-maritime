# Báo cáo minh họa hành trình tàu từ mẫu AIS ngày 25 đến 27/03/2024

Tài liệu dùng mẫu ba ngày quanh thời điểm cầu Francis Scott Key sập để minh họa một hành trình tàu hàng. Phiên bản này thay cho ver1. Các kết luận về hiệu năng trong ver1 được thay bằng [báo cáo thực nghiệm tháng 01/2024](baltimore_ais_jan2024_31d_report_ver2.md), vì đợt đo tháng 03 dùng mã xử lý cũ và chưa được đo lại.

<!-- cards -->
| Thông số | Giá trị |
| :--- | :--- |
| Quy mô mẫu | 3.137.433 dòng, 3 ngày |
| Dữ liệu giữ lại | 128.966 điểm, 109 tàu |
| Tàu minh họa | MMSI 636092898, 1.049 điểm |
| Thời gian theo dõi | 43,23 giờ |
| Lần dừng từ 15 phút | 13 lần |

## 1. Dữ liệu và phạm vi sử dụng

Mẫu gồm ba ngày 25, 26 và 27/03/2024, tổng 304,0 MB CSV và 3.137.433 dòng. Mẫu giữ toàn bộ bản ghi trong khung Baltimore – Virginia và lấy một phần mười bản ghi ngoài khung. Vì tỷ lệ lấy mẫu khác nhau giữa hai vùng, tổng số dòng của mẫu không phản ánh lưu lượng thật.

Ba ngày quanh sự cố, không có giai đoạn so sánh cùng phạm vi thu thập, không đủ để kết luận lưu lượng thay đổi do sự cố. Mẫu chỉ được dùng để xem một hành trình cụ thể.

## 2. Hành trình của tàu MMSI 636092898

Trong khung nghiên cứu có 1.049 điểm của tàu này, từ 04:46:15 ngày 26/03 đến 23:59:56 ngày 27/03 theo giờ UTC, tức 43,23 giờ. Khoảng cách trung vị giữa hai điểm là 179 giây và khoảng dài nhất là 541 giây, nên toàn bộ là một hành trình liên tục theo ngưỡng 60 phút.

| Phân bổ thời gian | Giờ | Tỷ lệ |
| :--- | ---: | ---: |
| Tốc độ không quá 1 hải lý/giờ | 35,59 | 82,3% |
| Tốc độ trên 1 hải lý/giờ | 7,64 | 17,7% |
| Ngoài các vùng đã khai báo | 40,06 | 92,7% |
| Cửa vào Virginia | 1,03 | 2,4% |
| Cảng Virginia | 2,14 | 4,9% |

Tàu ở tốc độ thấp trong phần lớn thời gian. Phiên bản trước gọi khoảng này là dừng hoặc neo đậu; dữ liệu AIS chỉ cho biết tốc độ, không xác nhận trạng thái neo hay cập bến.

Áp dụng ngưỡng 15 phút đang dùng trong hệ thống, tàu có 13 lần dừng với tổng 33,17 giờ. Lần dài nhất bắt đầu lúc 20:04 ngày 26/03 ngoài các vùng đã khai báo và kéo dài 21,49 giờ. Lần cuối cùng ở cảng Virginia bắt đầu lúc 23:01 ngày 27/03 và vẫn tiếp diễn khi dữ liệu kết thúc, nên thời gian thật có thể dài hơn 58,8 phút đã ghi nhận.

## 3. Số đo hiệu năng cũ

Bảng dưới giữ lại để tham khảo. Các lượt này chạy ngày 15/12/2026 với mã xử lý cũ, chưa luân phiên thứ tự cấu hình và không ghi tài nguyên.

| Executor | Trung vị 3 lượt (s) | Khoảng đo (s) |
| ---: | ---: | ---: |
| 1 | 20,804 | 20,362 đến 21,666 |
| 2 | 21,128 | 19,652 đến 22,079 |
| 3 | 25,763 | 25,493 đến 28,224 |

Thêm executor không rút ngắn thời gian trên mẫu nhỏ này, cùng xu hướng với tập 1 ngày của tháng 01. Thời gian chạy với mã xử lý hiện tại: chưa đo. Số sự kiện theo ngưỡng dừng 15 phút cho cả mẫu: chưa tính lại.

## 4. Thay đổi so với ver1

| Nội dung trong ver1 | Phiên bản này |
| :--- | :--- |
| Cấu hình 3 executor chậm hơn do nghẽn băng thông đĩa của DataNode | Rút lại; đợt đo tháng 03 không ghi tài nguyên, và số đo tháng 01 không ủng hộ ở bước đọc |
| Tàu neo đậu trong cảng Virginia 2,14 giờ | Tàu ở trong vùng cảng Virginia 2,14 giờ, trạng thái neo chưa xác nhận được |
| So sánh MongoDB, Cassandra và Parquet trên 7 ngày | Thay bằng phép đo trên 31 ngày ở báo cáo tháng 01 |

## 5. Nguồn số liệu

Số liệu hành trình được tính lại từ `data/interim/mar_sample_parquet`. Số đo hiệu năng cũ nằm trong `data/simulation/spark_benchmarks/mar_sample_e*.json`; các tệp này có trước khi dự án chuyển sang lưu mỗi lượt một thư mục trong `data/simulation/runs/`. Bản đồ hành trình đã vẽ trước đây nằm trong [tệp hành trình ver1](baltimore_ais_mar25_27_vessel_track_ver1.html); các điểm dừng trên bản đồ đó theo quy tắc cũ, chưa áp dụng ngưỡng 15 phút.
