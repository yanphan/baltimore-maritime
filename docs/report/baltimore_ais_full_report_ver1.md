# Báo cáo tổng hợp: phân tích dữ liệu AIS tàu hàng Baltimore – Virginia và đánh giá công cụ xử lý dữ liệu lớn

Báo cáo trình bày toàn bộ công việc đã làm, cách đo, kết quả kèm biểu đồ và các giới hạn của đề tài. Mọi số liệu được tính từ log và dữ liệu đã lưu trong kho mã nguồn; phần nào chưa đo được ghi rõ là chưa đo.

<!-- cards -->
| Thông số | Giá trị |
| :--- | :--- |
| Dữ liệu đầu vào | 221.847.844 dòng, 31 ngày, 22,81 GB CSV |
| Dữ liệu giữ lại | 1.291.343 điểm (0,58%), 391 tàu |
| Kết quả tái tạo | 854 hành trình, 7.903 sự kiện |
| Spark, 1 và 3 executor | 200,7 và 143,1 giây |
| Spark sau cải tiến | 95,3 giây, giảm 28% |
| DuckDB trên cùng máy | 56,5 giây |
| Số lượt chạy đã lưu | 123 lượt, gồm 93 lượt đo và 30 lượt làm nóng |

## 1. Tóm tắt kết quả

Hệ thống đọc 31 tệp AIS tháng 01/2024 của NOAA, lọc lấy tàu hàng trong khu vực Baltimore – Virginia, dựng lại hành trình, suy ra các lần dừng rồi phục vụ qua một dashboard. Trên nền đó, đề tài đo và so sánh Spark, DuckDB, MongoDB, Cassandra và Parquet. Bảng dưới trả lời các câu hỏi chính.

| Câu hỏi | Kết quả | Mục |
| :--- | :--- | :--- |
| Vì sao chỉ giữ 0,58% số dòng? | 220.553.928 dòng nằm ngoài khu vực hoặc không phải tàu hàng; chỉ 2.573 dòng bị bỏ vì lỗi | 6 |
| Kết quả xử lý có đúng không? | Bốn tàu tính lại độc lập đều khớp; DuckDB cho đầu ra giống Spark ở từng dòng | 6 |
| Thêm executor có nhanh hơn không? | Executor thứ hai có ích từ 7 ngày dữ liệu; executor thứ ba không cho cải thiện phân biệt được | 8 |
| Ổ đĩa có phải điểm nghẽn không? | Số đo không ủng hộ ở bước đọc: CPU chỉ chờ đĩa 0,2 đến 0,3% thời gian | 9 |
| Spark có lợi hơn máy đơn không? | Chưa, ở quy mô này: DuckDB nhanh hơn từ 2,5 đến 14,3 lần ở phần ETL | 10 |
| Spark còn cải thiện được không? | Có, giảm 28% thời gian trên 31 ngày mà đầu ra không đổi | 11 |
| Nên phục vụ dữ liệu từ đâu? | Parquet đọc bằng DuckDB: chậm hơn MongoDB khoảng 1 ms, không cần nạp | 12 |
| Dữ liệu cho biết gì về tàu hàng? | Cảng Baltimore thường có 14 tàu hàng trong mỗi giờ; lần dừng ở đây có trung vị 21,5 giờ | 13 |

Khi soạn báo cáo này, đề tài phát hiện thêm năm khoảng thời gian mà nguồn dữ liệu gần như không có bản ghi nào trong khu vực. Chúng gây ra 387 trong 463 lần hành trình bị cắt, nên số hành trình và thời gian dừng cần được đọc thận trọng. Chi tiết ở mục 6.

## 2. Bối cảnh, mục tiêu và phạm vi

Tàu biển phát tín hiệu AIS gồm vị trí, tốc độ và thông tin định danh. Dữ liệu này công khai, nên cho phép quan sát hoạt động của tàu hàng mà không cần số liệu nội bộ của cảng. Khu vực Baltimore được chọn vì cầu Francis Scott Key sập ngày 26/03/2024 làm nảy sinh câu hỏi tàu hàng nên chờ hay chuyển sang cảng khác.

Đề tài có hai mục tiêu. Mục tiêu thứ nhất là xây dựng quy trình biến dữ liệu AIS thô thành hành trình, lần dừng và số tàu theo giờ. Mục tiêu thứ hai là dùng chính bài toán này để đánh giá công cụ dữ liệu lớn bằng số đo lặp lại được.

Phạm vi được giới hạn như sau. Tháng 01/2024 dùng để đo khả năng xử lý và mô tả tàu hàng. Mẫu ba ngày 25 đến 27/03/2024 chỉ minh họa một hành trình quanh thời điểm cầu sập. Hai khoảng này không đủ để kết luận lưu lượng thay đổi trước và sau sự cố. Báo cáo này chỉ trình bày mô phỏng ba chính sách với tham số giả định; phần tối ưu thứ tự tàu qua luồng nằm ở [báo cáo kết quả tối ưu](baltimore_ais_optimization_report_ver1.md).

## 3. Công việc đã thực hiện

Phiên bản đầu của dự án chạy được nhưng có nhiều điểm yếu: không có đối chứng máy đơn, mỗi cấu hình 31 ngày chỉ đo một lượt, không giải thích được tỷ lệ 0,58%, ngưỡng dừng 15 phút có trong cấu hình nhưng không được dùng, và không ghi tài nguyên. Công việc cải thiện được chia thành tám giai đoạn.

| Giai đoạn | Việc đã làm | Kết quả |
| :--- | :--- | :--- |
| 0. Lưu log | Mỗi lượt chạy có thư mục riêng chứa cấu hình, số đo, log, tài nguyên và mã tổng kiểm | 123 lượt tra cứu được |
| 1. Chất lượng dữ liệu | Đối chiếu MD5 với NOAA, đếm dòng qua từng bước lọc, sửa khử trùng và lần dừng, kiểm chứng bốn tàu | Lần dừng giảm từ 2.192 xuống 1.343 |
| 2. Đo Spark | 4 tập dữ liệu, 3 mức executor, mỗi ô 3 lượt, thứ tự luân phiên | 36 lượt đo |
| 3. Đối chứng máy đơn | Viết lại toàn bộ quy trình bằng DuckDB, cùng 6 nhân, container giới hạn 4,5 GiB RAM | 24 lượt đo, đầu ra giống Spark |
| 4. Cải tiến Spark | Bỏ lượt đọc chỉ để đếm dòng, ghi mỗi ngày một tệp Parquet | 21 lượt đo, giảm 28% |
| 5. NoSQL và Parquet | Đo hai truy vấn, mỗi loại 100 lần, trên bốn cách lưu và đọc | 12 lượt đo, kết quả trả về giống nhau |
| 6. Notebook, dashboard | Tách thành ba notebook, dựng lại dashboard theo một câu hỏi cụ thể | Chạy từ kết quả đã lưu |
| 7. Tài liệu | Viết lại báo cáo, README và đối chiếu số liệu với log | Ba báo cáo phiên bản 2 |

Các điểm yếu ban đầu được xử lý như sau.

| Điểm yếu | Cách xử lý |
| :--- | :--- |
| Chưa chứng minh được vì sao cần Spark | Đo DuckDB trên cùng máy và báo cáo cả khi kết quả bất lợi cho Spark |
| Kết quả 31 ngày chỉ có một lượt đo | Ít nhất 3 lượt, kèm khoảng đo và lượt làm nóng |
| Kết luận nghẽn đĩa không có số đo | Ghi bộ đếm CPU, đĩa và swap của máy ảo; kết luận cũ được rút lại |
| Khử trùng có thể cho kết quả khác nhau giữa các lượt | Dùng thứ tự sắp xếp cố định khi chọn dòng giữ lại |
| So sánh NoSQL với Parquet nằm sẵn trong RAM | Đọc Parquet từ tệp ở từng truy vấn, đối chiếu nội dung từng dòng |
| Dashboard không trả lời câu hỏi nào cụ thể | Đi từ số tàu theo giờ đến danh sách tàu, rồi đến hành trình và lần dừng |

## 4. Dữ liệu

Dữ liệu là các tệp AIS theo ngày do NOAA công bố tại danh mục [csv2024](https://noaaocm.blob.core.windows.net/ais/csv2/csv2024/index.html). Bộ chính gồm 31 tệp từ 01/01/2024 đến 31/01/2024, dung lượng 6,04 GB khi nén và 22,81 GB khi giải nén. Mã MD5 của cả 31 tệp trùng với giá trị trên máy chủ NOAA.

[Biểu đồ: Hình 1. Số dòng dữ liệu thô theo ngày](../figures/full_report_ver1.html#rows_per_day)

Số dòng mỗi ngày khá ổn định, trừ ngày 14/01 chỉ có 5,74 triệu dòng. Tệp của ngày này khớp MD5 với NOAA, nên mức thấp nằm ở nguồn chứ không phải do tải thiếu; nguyên nhân chưa xác định.

Mỗi dòng có 17 thuộc tính.

| Thuộc tính | Nhóm | Ý nghĩa | Đơn vị |
| :--- | :--- | :--- | :--- |
| `mmsi` | Định danh | Mã nhận dạng trạm phát của tàu | |
| `imo` | Định danh | Số IMO của thân tàu | |
| `vessel_name` | Định danh | Tên tàu | |
| `call_sign` | Định danh | Hô hiệu vô tuyến | |
| `base_date_time` | Thời gian | Thời điểm phát tin | UTC |
| `longitude` | Vị trí | Kinh độ | độ |
| `latitude` | Vị trí | Vĩ độ | độ |
| `sog` | Chuyển động | Tốc độ so với mặt đất | hải lý/giờ |
| `cog` | Chuyển động | Hướng di chuyển so với mặt đất | độ |
| `heading` | Chuyển động | Hướng mũi tàu | độ |
| `status` | Phân loại | Mã trạng thái hành hải do tàu khai | |
| `vessel_type` | Phân loại | Mã loại tàu, 70 đến 79 là tàu hàng | |
| `cargo` | Phân loại | Mã loại hàng | |
| `transceiver` | Phân loại | Lớp thiết bị phát | |
| `length` | Kích thước | Chiều dài tàu | m |
| `width` | Kích thước | Chiều rộng tàu | m |
| `draft` | Kích thước | Mớn nước do tàu khai | m |

[Biểu đồ: Hình 2. Tỷ lệ khuyết theo cột trên 221.847.844 dòng thô](../figures/full_report_ver1.html#missing)

Các cột dùng để dựng hành trình gồm mã tàu, thời gian và tọa độ đều đầy đủ. Cột tốc độ khuyết 0,21%; điểm thiếu tốc độ được giữ lại nhưng không tính là đang dừng. Các cột khuyết nhiều như số IMO, hướng mũi tàu và trạng thái hành hải không tham gia vào quy tắc xử lý.

Để đo theo quy mô, 31 ngày được chia thành bốn tập lồng nhau. Mọi lượt Spark trên cùng một tập cho cùng số dòng và cùng mã tổng kiểm.

| Tập | Số dòng vào | Điểm sạch | Hành trình | Sự kiện |
| :--- | ---: | ---: | ---: | ---: |
| 1 ngày | 7.293.408 | 36.961 | 75 | 249 |
| 3 ngày | 21.873.664 | 122.160 | 100 | 641 |
| 7 ngày | 50.873.091 | 285.540 | 148 | 1.557 |
| 31 ngày | 221.847.844 | 1.291.343 | 854 | 7.903 |

## 5. Kiến trúc và quy trình xử lý

<!-- pipeline -->

Toàn bộ hệ thống chạy bằng Docker trên một laptop. Ba worker của Spark cùng nằm trên một máy vật lý, nên đây không phải cụm nhiều máy thật.

| Thành phần | Phiên bản | Cấu hình |
| :--- | :--- | :--- |
| Máy vật lý | Intel Core i5-12450H | 8 nhân (4 hiệu năng cao, 4 tiết kiệm điện), 12 luồng, 15,73 GB RAM |
| Máy ảo Docker | WSL2 | 7,622 GiB RAM, 2 GiB swap |
| HDFS | 3.4.2 | 1 NameNode, 1 DataNode |
| Spark | 3.5.8 | 1 master, 3 worker, mỗi worker 2 nhân và 2 GB RAM |
| DuckDB | 1.5.6 | 6 luồng, container giới hạn 4,5 GiB RAM, `memory_limit=3GB` |
| MongoDB | 7.0.37 | 1 nút |
| Cassandra | 4.1.12 | 1 nút |
| Dashboard | FastAPI, Plotly.js | Đọc Parquet bằng DuckDB |

### Các bước xử lý

| Bước | Quy tắc | Mã nguồn |
| :--- | :--- | :--- |
| Nạp | Giải nén từng tệp và ghi lên HDFS theo ngày | `src/ingestion/upload_hdfs.py` |
| Lọc lỗi | Bỏ dòng thiếu MMSI, thời gian lỗi, tọa độ sai, tốc độ ngoài khoảng 0 đến 50 hải lý/giờ | `src/processing/ais_etl.py` |
| Lọc phạm vi | Giữ vĩ độ 36,75 đến 39,45, kinh độ -76,75 đến -75,60 và loại tàu 70 đến 79 | `src/processing/ais_etl.py` |
| Khử trùng | Mỗi cặp tàu và thời gian giữ một dòng, chọn theo thứ tự cố định | `src/processing/ais_etl.py` |
| Tách hành trình | Bắt đầu hành trình mới khi một tàu không có điểm nào quá 60 phút | `src/processing/ais_etl.py` |
| Suy ra sự kiện | Vào vùng, rời vùng và dừng | `src/processing/ais_etl.py` |
| Ghi kết quả | Ba bảng Parquet, chia thư mục theo ngày | `src/processing/ais_etl.py` |

Một lần dừng được ghi nhận khi các điểm liên tiếp trong cùng hành trình có tốc độ không quá 1 hải lý/giờ và kéo dài ít nhất 15 phút. Đây là suy luận từ tốc độ, không xác nhận tàu đang neo hay cập bến.

Năm vùng hình chữ nhật do đề tài tự đặt trong `configs/pipeline.json`, không phải ranh giới pháp lý. Điểm không thuộc vùng nào được gọi là ngoài các vùng.

| Vùng | Vĩ độ | Kinh độ |
| :--- | :--- | :--- |
| Cảng Baltimore | 39,20 đến 39,29 | -76,62 đến -76,50 |
| Luồng Baltimore | 39,00 đến 39,20 | -76,55 đến -76,35 |
| Khu neo Baltimore | 38,80 đến 39,00 | -76,48 đến -76,28 |
| Cảng Virginia | 36,82 đến 36,96 | -76,38 đến -76,25 |
| Cửa vào Virginia | 36,96 đến 37,15 | -76,35 đến -75,95 |

[Biểu đồ: Hình 3. Mật độ điểm AIS của tàu hàng trong 31 ngày và các vùng đã khai báo; hình không vẽ đường bờ biển](../figures/full_report_ver1.html#density)

Các tuyến chạy tàu hiện rõ từ chính dữ liệu. Phần đậm ngoài khung nét đứt, nhất là ở phía bắc cửa vào Virginia, cho thấy năm vùng chưa bao hết những nơi tàu tập trung lâu. Vì vậy nhiều lần dừng ở mục 13 được xếp vào nhóm ngoài các vùng.

## 6. Chất lượng dữ liệu và kiểm chứng

### Số dòng qua từng bước lọc

[Biểu đồ: Hình 4. Số dòng còn lại sau mỗi bước lọc](../figures/full_report_ver1.html#funnel)

Trong 220.556.501 dòng bị bỏ, 2.573 dòng là dòng lỗi, gồm 2.397 dòng có tốc độ ngoài khoảng và 176 dòng trùng. Phần còn lại là 213.142.075 dòng ngoài khung tọa độ và 7.411.853 dòng không phải tàu hàng. Tỷ lệ giữ lại thấp vì tệp gốc bao gồm nhiều vùng biển và nhiều loại tàu, không phải vì dữ liệu kém. Cả 176 dòng trùng có nội dung giống hệt dòng được giữ.

### Tính lại bốn tàu từ dữ liệu gốc

Bốn tàu đại diện cho bốn tình huống khó được tính lại bằng Python thuần, không dùng mã Spark, rồi so với đầu ra của Spark.

| MMSI | Tình huống | Điểm gốc | Điểm sạch | Đoạn hành trình | Lần dừng | Khớp Spark |
| :--- | :--- | ---: | ---: | ---: | ---: | :--- |
| 636020347 | Đi qua nửa đêm | 5.024 | 1.548 | 2 | 1 | Có |
| 367766220 | Mất tín hiệu trên 60 phút | 37.127 | 37.127 | 6 | 11 | Có |
| 357357000 | Sát ranh giới vùng | 6.909 | 5.657 | 4 | 5 | Có |
| 338902000 | Lần dừng dài nhất | 11.769 | 11.769 | 5 | 5 | Có |

[Biểu đồ: Hình 5. Điểm gốc, điểm sạch và lần dừng của bốn tàu đã kiểm chứng](../figures/full_report_ver1.html#audit)

Số điểm sạch, các đoạn hành trình, lần dừng và số lần đổi vùng đều trùng ở cả bốn tàu. Phép kiểm này chỉ bao phủ bốn trong 391 tàu. Bằng chứng rộng hơn đến từ bản cài đặt DuckDB: đầu ra giống Spark ở từng dòng và từng cột trên cả bốn tập dữ liệu, với số thực so đến 9 chữ số thập phân. Hai bản cài đặt dùng cùng quy tắc, nên phép so này phát hiện lỗi lập trình chứ không phát hiện quy tắc đặt sai.

### Khoảng trống trong nguồn dữ liệu

Có năm khoảng dài hơn 60 phút mà không tàu hàng nào trong khu vực có điểm AIS. Đếm lại trên tệp gốc của NOAA cho thấy số bản ghi của mọi loại tàu trong khu vực cũng giảm về gần 0 ở những giờ đó, nên khoảng trống nằm ở nguồn, không phải do quy trình xử lý.

| Khoảng trống (UTC) | Thời lượng (phút) | Lần hành trình bị cắt |
| :--- | ---: | ---: |
| 12/01, 10:01 đến 11:07 | 66,6 | 69 |
| 17/01, 18:43 đến 20:17 | 94,0 | 78 |
| 22/01, 06:00 đến 07:07 | 67,3 | 92 |
| 23/01, 06:00 đến 07:01 | 61,1 | 96 |
| 29/01, 06:00 đến 07:02 | 62,1 | 86 |

[Biểu đồ: Hình 6. Số dòng thô theo giờ trong khu vực ở năm ngày có khoảng trống](../figures/full_report_ver1.html#feed_gaps)

Một cặp điểm cách nhau quá 60 phút làm hành trình bị cắt. Trong 31 ngày có 463 lần cắt, và tổng số 854 hành trình chính là 391 tàu cộng 463 lần cắt. Có 387 lần cắt, tức 84%, chứa trọn ít nhất một trong năm khoảng trên. Ở 314 lần trong số đó, tàu có tốc độ không quá 1 hải lý/giờ ngay trước và ngay sau khoảng trống, nên nhiều khả năng một lần dừng liên tục đã bị tách làm hai.

Hệ quả là số hành trình và số lần dừng cao hơn thực tế, còn thời gian dừng và thời lượng hành trình ngắn hơn thực tế. Quy tắc xử lý chưa được sửa trong phiên bản này để mọi số đo hiệu năng vẫn dùng chung một đầu ra. Các ngày khác có những khoảng trống ngắn hơn, thường bắt đầu lúc 06:00 hoặc 20:00 UTC, nhưng không vượt ngưỡng 60 phút.

## 7. Phương pháp đo hiệu năng

Mỗi cấu hình có một lượt làm nóng không tính vào kết quả và ít nhất 3 lượt đo. Thứ tự các cấu hình được luân phiên giữa các vòng để giảm ảnh hưởng của nhiệt độ và bộ nhớ đệm. MongoDB và Cassandra được tắt khi đo Spark và DuckDB.

| Nhóm đo | Cấu hình | Lượt đo | Lượt làm nóng |
| :--- | :--- | ---: | ---: |
| Spark theo số executor | 4 tập, 3 mức executor | 36 | 12 |
| DuckDB | 4 tập, đọc CSV và đọc tệp nén | 24 | 8 |
| Cải tiến Spark | 2 tập, 3 phiên bản | 21 | 6 |
| Truy vấn | 4 cách lưu và đọc | 12 | 4 |
| Tổng | | 93 | 30 |

Thời gian báo cáo là trung vị, kèm giá trị nhỏ nhất và lớn nhất khi cần. Với 3 hoặc 4 lượt, số mẫu quá nhỏ để kiểm định thống kê. Hai cấu hình có khoảng đo chồng nhau được xem là chưa phân biệt được.

Tài nguyên được lấy mẫu khoảng 2 giây một lần từ từng container và từ bộ đếm của nhân Linux trong máy ảo. Thời gian đo của Spark bắt đầu sau khi phiên Spark đã khởi tạo; riêng việc khởi tạo mất thêm khoảng 2 đến 3 giây. Sau mỗi lượt, đầu ra được đọc lại để tính mã tổng kiểm, ngoài khoảng đo giờ.

## 8. Spark theo số executor

[Biểu đồ: Hình 7. Thời gian chạy của từng lượt đo theo số executor, đơn vị giây; vạch đen là trung vị](../figures/full_report_ver1.html#scaling)

| Tập | Executor | Trung vị (s) | Khoảng đo (s) | Tăng tốc | Hiệu suất song song |
| :--- | ---: | ---: | ---: | ---: | ---: |
| 1 ngày | 1 | 21,5 | 20,2 đến 21,7 | 1,00 | 100% |
| 1 ngày | 2 | 23,2 | 22,9 đến 24,9 | 0,93 | 46% |
| 1 ngày | 3 | 24,6 | 23,3 đến 25,0 | 0,87 | 29% |
| 3 ngày | 1 | 31,5 | 31,3 đến 34,8 | 1,00 | 100% |
| 3 ngày | 2 | 29,9 | 27,9 đến 31,2 | 1,05 | 53% |
| 3 ngày | 3 | 29,3 | 27,9 đến 32,7 | 1,07 | 36% |
| 7 ngày | 1 | 67,6 | 64,1 đến 69,5 | 1,00 | 100% |
| 7 ngày | 2 | 51,7 | 50,7 đến 54,6 | 1,31 | 65% |
| 7 ngày | 3 | 50,0 | 49,4 đến 52,1 | 1,35 | 45% |
| 31 ngày | 1 | 200,7 | 196,3 đến 201,9 | 1,00 | 100% |
| 31 ngày | 2 | 143,9 | 141,7 đến 162,9 | 1,39 | 70% |
| 31 ngày | 3 | 143,1 | 141,8 đến 144,0 | 1,40 | 47% |

Với 1 ngày dữ liệu, một executor cho thời gian thấp nhất. Với 7 và 31 ngày, executor thứ hai rút ngắn thời gian rõ rệt. Khoảng đo của 2 và 3 executor chồng lên nhau ở cả bốn tập, nên chưa có bằng chứng executor thứ ba có ích.

[Biểu đồ: Hình 8. Mức tăng tốc và hiệu suất song song](../figures/full_report_ver1.html#speedup)

[Biểu đồ: Hình 9. Thời gian từng bước theo số executor, trung vị; mỗi khung có thang đo riêng](../figures/full_report_ver1.html#steps)

Với 1 ngày dữ liệu, ba bước đếm, tách hành trình và ghi chiếm khoảng hai phần ba thời gian, và cả ba đều chậm đi khi thêm executor. Với 31 ngày, bước đọc, lọc và khử trùng chiếm hơn một nửa và là bước hưởng lợi nhiều nhất từ việc thêm nhân.

| Bước, 31 ngày (s) | 1 executor | 2 executor | 3 executor |
| :--- | ---: | ---: | ---: |
| Đếm dòng đầu vào | 35,4 | 27,9 | 27,4 |
| Đọc, lọc, khử trùng | 119,6 | 86,9 | 76,1 |
| Tách hành trình và sự kiện | 7,5 | 7,6 | 9,3 |
| Ghi Parquet | 38,1 | 23,0 | 30,4 |

## 9. Tài nguyên và điểm nghẽn

Phiên bản đầu của đề tài cho rằng executor thứ ba không có ích vì ổ đĩa của DataNode duy nhất bị nghẽn. Giả thuyết này được kiểm tra bằng số đo tài nguyên.

[Biểu đồ: Hình 10. CPU của máy ảo trong lượt đo thứ nhất trên 31 ngày](../figures/full_report_ver1.html#vm_cpu)

[Biểu đồ: Hình 11. Tốc độ đọc đĩa trong cùng các lượt đo](../figures/full_report_ver1.html#vm_disk)

Tốc độ đọc cao nhất xuất hiện ở bước đếm dòng. Sang bước đọc, lọc và khử trùng, tốc độ đọc thấp hơn nhiều, dù bước đếm vừa cho thấy ổ đĩa đọc được nhanh hơn. Cả lượt chạy, CPU chỉ chờ đĩa 0,2 đến 0,3% thời gian theo trung vị, lượt cao nhất là 0,7%. Ở bước đọc, task dùng CPU 96 đến 97% thời gian chạy. Các số đo này không ủng hộ giả thuyết nghẽn đĩa ở bước đọc.

[Biểu đồ: Hình 12. Tổng thời gian CPU của bước đọc, lọc, khử trùng trên 31 ngày](../figures/full_report_ver1.html#cpu_cost)

Điều quan sát được là cùng một khối việc tốn 227 giây CPU với 1 executor, 328 giây với 2 executor và 425 giây với 3 executor. Mỗi nhân vì vậy làm việc chậm đi khi nhiều nhân cùng chạy. Siêu phân luồng, nhân tiết kiệm điện, xung nhịp giảm khi tải cao và băng thông bộ nhớ đều là lời giải thích có thể, nhưng chưa được đo riêng.

[Biểu đồ: Hình 13. Lịch chạy task của một lượt 31 ngày với 3 executor](../figures/full_report_ver1.html#timeline)

Trong lượt này, sáu nhân gần như kín việc ở hai bước đầu. Ở bước ghi Parquet có nhiều khoảng trống giữa các task. Bước ghi cũng có đặc điểm khác ở cấp task: trung vị tỷ lệ dùng CPU chỉ từ 34 đến 54%. Nguyên nhân của phần chờ này chưa xác định.

| Trung vị mỗi lượt | Đọc đĩa (GiB) | CPU chờ đĩa | Swap ghi ra (MiB) | RAM đỉnh của cụm (GiB) | RAM trống thấp nhất (GiB) |
| :--- | ---: | ---: | ---: | ---: | ---: |
| 1 ngày, 3 executor | 0,0 | 0,1% | 0 | 4,7 | 2,4 |
| 3 ngày, 3 executor | 0,0 | 0,1% | 36 | 5,8 | 2,7 |
| 7 ngày, 3 executor | 11,1 | 3,1% | 535 | 6,1 | 3,3 |
| 31 ngày, 1 executor | 40,8 | 0,2% | 9 | 4,5 | 3,5 |
| 31 ngày, 2 executor | 40,3 | 0,3% | 8 | 5,6 | 2,4 |
| 31 ngày, 3 executor | 40,5 | 0,3% | 31 | 5,6 | 1,8 |

Tập 1 và 3 ngày được đọc gần như trọn vẹn từ bộ nhớ đệm, còn tập 31 ngày phải đọc từ đĩa. Tập 7 ngày có đẩy dữ liệu ra swap nhiều nhất. Vì vậy không nên so tốc độ đọc giữa các tập.

## 10. Đối chứng trên máy đơn bằng DuckDB

DuckDB chạy cùng quy tắc xử lý, với 6 luồng, trong container giới hạn 4,5 GiB RAM và `memory_limit=3GB` của riêng DuckDB. Spark có 3 executor, mỗi executor 1.536 MiB bộ nhớ heap, tổng 4,5 GiB. Driver của Spark và HDFS nằm ngoài mức này, nên điều kiện không bất lợi cho Spark. Đầu ra của cả 24 lượt đo DuckDB giống Spark.

[Biểu đồ: Hình 14. Thời gian của DuckDB và Spark theo số dòng đầu vào](../figures/duckdb_vs_spark_ver1.html)

| Tập | Spark, ETL (s) | DuckDB, CSV (s) | Tỷ lệ | Spark, cả nạp (s) | DuckDB, tệp nén (s) | Tỷ lệ |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 ngày | 24,6 | 1,7 | 14,3 | 35,2 | 5,6 | 6,3 |
| 3 ngày | 29,3 | 4,5 | 6,5 | 52,3 | 13,6 | 3,9 |
| 7 ngày | 50,0 | 10,6 | 4,7 | 97,8 | 33,8 | 2,9 |
| 31 ngày | 143,1 | 56,5 | 2,5 | 344,5 | 93,3 | 3,7 |

Cột Spark cả nạp cộng thời gian ETL với thời gian giải nén và nạp HDFS. Với 31 ngày, hai việc này mất 88,2 và 113,1 giây, mỗi việc đo một lượt. DuckDB đọc thẳng tệp nén nên không cần hai bước đó.

[Biểu đồ: Hình 15. Thời gian từng bước trên 31 ngày và tỷ lệ chênh lệch theo quy mô](../figures/full_report_ver1.html#duck_steps)

DuckDB nhanh hơn ở cả bốn kích thước. Tỷ lệ chênh lệch của phần ETL giảm từ 14,3 xuống 2,5 lần khi dữ liệu tăng, nhưng hai bên chưa bằng nhau trong phạm vi đã đo. Tính theo phần tăng thêm từ 7 lên 31 ngày, Spark mất thêm 93,2 giây còn DuckDB mất thêm 45,9 giây, nên số đo không cho thấy Spark sẽ vượt lên trên máy này nếu dữ liệu tăng tiếp.

RAM đỉnh của DuckDB ở 31 ngày là 3,35 GiB khi đọc CSV và 3,74 GiB khi đọc tệp nén. Kết quả chỉ áp dụng cho một laptop và dữ liệu vừa với ổ đĩa của nó. Dữ liệu vượt quá một máy và Spark trên nhiều máy thật: chưa đo.

## 11. Cải tiến quy trình Spark

Số đo theo bước cho thấy hai chỗ lãng phí. Bước đếm đọc lại toàn bộ CSV chỉ để biết số dòng, trong khi số này đã có trong tệp kê khai. Bước ghi tạo 837 tệp Parquet nhỏ cho 31 ngày. Hai thay đổi được thử lần lượt với 3 executor.

Thay đổi thứ nhất lấy số dòng từ tệp kê khai, sau khi đối chiếu dung lượng từng tệp trên HDFS. Thay đổi thứ hai lưu cache hành trình và sự kiện rồi ghi mỗi ngày một tệp, giảm số tệp xuống 96.

[Biểu đồ: Hình 16. Thời gian từng bước trước và sau cải tiến](../figures/spark_improvement_ver1.html)

[Biểu đồ: Hình 17. Từng lượt đo của ba phiên bản, đơn vị giây](../figures/full_report_ver1.html#improve_runs)

| Tập | Phiên bản | Trung vị (s) | Khoảng đo (s) | Số lượt | Giảm |
| :--- | :--- | ---: | ---: | ---: | ---: |
| 7 ngày | Gốc | 47,6 | 46,5 đến 51,0 | 3 | |
| 7 ngày | Bỏ bước đếm | 41,0 | 40,3 đến 44,0 | 3 | 14% |
| 7 ngày | Bỏ bước đếm, ghi gọn | 38,3 | 37,5 đến 38,9 | 3 | 19% |
| 31 ngày | Gốc | 133,3 | 123,4 đến 143,6 | 4 | |
| 31 ngày | Bỏ bước đếm | 113,6 | 107,6 đến 118,7 | 4 | 15% |
| 31 ngày | Bỏ bước đếm, ghi gọn | 95,3 | 91,7 đến 96,4 | 4 | 28% |

Bỏ bước đếm giảm lượng đọc đĩa ở tập 31 ngày từ 41,9 xuống 21,0 GiB. Thời gian tiết kiệm được ít hơn thời gian của chính bước đếm, vì bước đọc ngay sau đó chậm thêm 6,2 giây. Ghi gọn giảm bước ghi từ 27,4 xuống 7,5 giây và làm bước tách hành trình, sự kiện tăng 2,2 giây. Đầu ra của ba phiên bản giống nhau.

Sau cải tiến, Spark vẫn chậm hơn DuckDB đọc CSV trên cùng tập, 95,3 so với 56,5 giây. Bản gốc ở bảng này nhanh hơn 3 executor trong mục 8 vì được đo ở một đợt khác, nên chỉ nên so các phiên bản trong cùng một đợt đo.

## 12. Parquet, MongoDB và Cassandra

Phép so sánh dùng 1.291.343 điểm và 7.903 sự kiện. Truy vấn Q1 lấy hành trình của một tàu trong một ngày, Q2 lấy sự kiện của một vùng trong một ngày. Mỗi loại có 100 truy vấn khác nhau, đo 3 lượt, gửi lần lượt từ một tiến trình Python. Nội dung trả về giống nhau giữa bốn cách đọc ở mọi truy vấn.

[Biểu đồ: Hình 18. Độ trễ truy vấn, thời gian nạp và dung lượng](../figures/nosql_vs_parquet_ver1.html)

| Cách lưu và đọc | Nạp (s) | Dung lượng (MB) | Q1 trung vị (ms) | Q1 P95 (ms) | Q2 trung vị (ms) | Q2 P95 (ms) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| MongoDB 7.0.37 | 28,5 | 226,3 | 1,9 | 3,5 | 0,4 | 0,8 |
| Cassandra 4.1.12 | 136,2 | 84,3 | 2,5 | 4,4 | 1,0 | 2,6 |
| Parquet, DuckDB | không cần | 35,4 | 2,9 | 3,9 | 1,4 | 1,7 |
| Parquet, Spark | không cần | 35,4 | 162,4 | 261,4 | 116,9 | 147,4 |

MongoDB có độ trễ trung vị thấp nhất. Parquet đọc bằng DuckDB chậm hơn khoảng 1 ms, không cần bước nạp và chiếm ít dung lượng nhất, dù giữ đủ các cột trong khi hai cơ sở dữ liệu chỉ giữ cột cần truy vấn. Spark chậm hơn hẳn với loại truy vấn nhỏ này. Vì chênh lệch 1 ms không đáng kể với một người dùng, dashboard đọc thẳng Parquet.

Dữ liệu đã nằm trong bộ nhớ đệm khi đo. Độ trễ khi nhiều người truy vấn cùng lúc và khi bộ nhớ đệm trống: chưa đo. Thời gian nạp phụ thuộc vào cách ghi từ một tiến trình Python, nên không phải tốc độ nạp tối đa của hai cơ sở dữ liệu.

## 13. Phân tích tàu hàng tháng 01/2024

### Đội tàu

[Biểu đồ: Hình 19. Chiều dài và mã loại của 391 tàu hàng](../figures/full_report_ver1.html#fleet)

Trung vị chiều dài là 229 m, và 147 tàu dài từ 250 m trở lên. Tàu duy nhất trên 400 m khai chiều dài 477 m; đây là giá trị do tàu tự khai và chưa được đối chiếu. Phần lớn tàu khai mã 70, tức tàu hàng nói chung, nên mã loại tàu không đủ để phân biệt tàu container, tàu hàng rời hay tàu chở ô tô.

### Số tàu theo ngày và theo giờ

[Biểu đồ: Hình 20. Số tàu hàng khác nhau mỗi ngày theo vùng; mỗi khung có thang đo riêng](../figures/full_report_ver1.html#daily)

Khu neo Baltimore biến động mạnh nhất, từ 4 tàu ngày 16/01 lên 28 tàu ngày 27/01. Cảng Baltimore ổn định hơn, từ 14 đến 26 tàu mỗi ngày. Một tháng dữ liệu không đủ để nói đây là xu hướng hay biến động ngẫu nhiên. Một tàu đi qua nhiều vùng trong ngày được đếm ở từng vùng, nên không cộng các vùng lại để ra tổng số tàu.

[Biểu đồ: Hình 21. Số tàu hàng trong cảng Baltimore theo ngày và giờ](../figures/full_report_ver1.html#port_heat)

Trong mỗi giờ, cảng thường có 14 tàu hàng và cao nhất là 20 tàu. Màu thay đổi theo ngày rõ hơn theo giờ, tức chưa thấy một giờ cao điểm lặp lại hằng ngày. Các ô gần trắng ngày 12, 17, 22, 23 và 29/01 là khoảng trống của nguồn dữ liệu đã nêu ở mục 6, không phải lúc cảng vắng tàu.

### Lần dừng

[Biểu đồ: Hình 22. Thời gian của từng lần dừng theo vùng](../figures/full_report_ver1.html#stops)

| Vùng | Số lần dừng | Trung vị (giờ) | Từ phân vị 25 đến 75 (giờ) |
| :--- | ---: | ---: | ---: |
| Cảng Baltimore | 291 | 21,5 | 11,5 đến 41,9 |
| Luồng Baltimore | 10 | 69,6 | 24,6 đến 102,1 |
| Khu neo Baltimore | 132 | 11,2 | 2,7 đến 32,2 |
| Cảng Virginia | 290 | 15,7 | 9,1 đến 24,6 |
| Cửa vào Virginia | 11 | 9,5 | 4,9 đến 16,5 |
| Ngoài các vùng | 609 | 22,4 | 5,8 đến 58,1 |

Cảng Baltimore và cảng Virginia có số lần dừng gần bằng nhau, nhưng trung vị thời gian dừng ở Baltimore dài hơn. Luồng Baltimore và cửa vào Virginia chỉ có 10 và 11 lần dừng, quá ít để kết luận. Gần một nửa số lần dừng nằm ngoài năm vùng đã khai báo, đúng với các điểm đậm ngoài khung ở Hình 3.

Những lần dừng dài nhất đều gần 274 giờ, bắt đầu từ đầu ngày 01/01 và kết thúc khoảng 10:00 ngày 12/01, đúng lúc nguồn dữ liệu bị trống. Đây là giới hạn của dữ liệu chứ không phải thời điểm tàu rời bến, nên thời gian thật có thể dài hơn. Những cột chấm thẳng đứng trong hình cũng xuất hiện ở các thời lượng lặp lại giữa nhiều tàu, phù hợp với việc nhiều lần dừng bị cắt cùng lúc.

### Sự kiện và hành trình

[Biểu đồ: Hình 23. Số sự kiện theo loại và theo vùng](../figures/full_report_ver1.html#events)

Tổng 7.903 sự kiện gồm 3.707 lần vào vùng, 2.853 lần rời vùng và 1.343 lần dừng. Điểm đầu tiên của mỗi hành trình được tính là một lần vào vùng, còn điểm cuối không tính là rời vùng, nên số lần vào nhiều hơn số lần rời đúng bằng 854 hành trình.

[Biểu đồ: Hình 24. Vùng đầu, vùng cuối và thời lượng của 854 hành trình](../figures/full_report_ver1.html#moves)

Có 498 hành trình, tức 58%, bắt đầu và kết thúc ngoài các vùng. Khung tọa độ cắt tàu ở rìa và các vùng chỉ phủ khu vực cảng, nên dữ liệu chưa đủ để nói tàu đến từ đâu hay đi tiếp đến đâu. Một hành trình ở đây là một đoạn tín hiệu liên tục, không phải một chuyến hàng hoàn chỉnh. Các khoảng trống ở mục 6 cũng làm thời lượng hành trình ngắn đi.

### Ví dụ một hành trình

[Biểu đồ: Hình 25. Tàu KRAFTCA đi từ cửa vịnh lên cảng Baltimore ngày 20/01/2024](../figures/full_report_ver1.html#trip)

Tàu đi qua cửa vào Virginia lúc 02:19, vào khu neo Baltimore lúc 09:20, vào luồng lúc 10:04 và vào vùng cảng lúc 11:11. Lần dừng bắt đầu lúc 12:02 và kéo dài 42,0 giờ. Ví dụ này cho thấy các sự kiện vào vùng, rời vùng và dừng mô tả được một chuyến vào cảng.

## 14. Mô phỏng chờ hoặc chuyển cảng

Phần này so sánh việc chờ ở Baltimore với việc chuyển sang Virginia. Với tàu đến lúc $a$ và hạn giao $d$, thời điểm hoàn thành là $c = a + W$ nếu chờ và $c = a + D + R$ nếu chuyển, trong đó $W$ là thời gian chờ, $D$ là thời gian đi thêm và $R$ là thời gian vận chuyển bộ. Số giờ trễ là $\max(0, c - d)$. Số tàu được chuyển không vượt quá năng lực tiếp nhận $K$.

| Tham số giả định | Giá trị mặc định |
| :--- | ---: |
| Thời gian chờ $W$ | 48 giờ |
| Thời gian đi thêm $D$ | 14 giờ |
| Vận chuyển bộ $R$ | 6 giờ |
| Năng lực tiếp nhận $K$ | 10 tàu |
| Hạn giao sau khi đến | 54 giờ |
| Mớn nước tối đa để chuyển | 15 m |
| Số lô hàng mỗi tàu | 120 lô |

Ba chính sách là tất cả chờ, chuyển theo thứ tự đến và ưu tiên tàu dễ trễ hạn. Mô phỏng dùng mớn nước của 40 hành trình đầu tiên trong dữ liệu; thời điểm đến được giả định cách nhau 1,5 giờ.

[Biểu đồ: Hình 26. Số lô hàng trễ và tổng giờ trễ khi thời gian chờ thay đổi, kết quả mô phỏng với tham số giả định](../figures/full_report_ver1.html#simulation)

Với tham số mặc định, không phương án nào làm trễ hàng vì 48 giờ chờ vẫn ngắn hơn hạn 54 giờ. Khi thời gian chờ vượt 54 giờ, tất cả 4.800 lô đều trễ nếu chờ. Chuyển 10 tàu giảm còn 3.600 lô, chuyển 20 tàu còn 2.400 lô và chuyển 30 tàu còn 1.200 lô.

Hai chính sách chuyển cảng cho cùng kết quả ở mọi điểm đã thử, vì mọi tàu có cùng khoảng thời gian đến hạn và cùng số lô giả định. Muốn phân biệt hai chính sách cần hạn giao và số lô khác nhau giữa các tàu, là dữ liệu đề tài chưa có. Kết quả chỉ minh họa cách hoạt động của mô hình, không phải dự báo. Bài toán tối ưu thứ tự tàu qua luồng được giải riêng trong [báo cáo kết quả tối ưu](baltimore_ais_optimization_report_ver1.md).

## 15. Dashboard và notebook

Dashboard trả lời câu hỏi mỗi giờ có bao nhiêu tàu hàng trong một vùng và chúng đi đâu. Người dùng chọn ngày và vùng, bấm một cột giờ để xem danh sách tàu, rồi bấm tên tàu để xem hành trình trong ngày và các lần dừng. Giờ nào chạm vào khoảng trống của nguồn dữ liệu thì được tô nền và ghi "Thiếu dữ liệu AIS", để số 0 không bị đọc thành cảng vắng. Màn bản đồ phát lại vị trí tàu trong ngày, tô các tuyến tàu hay đi và đếm lượt đi giữa các vùng. Các màn còn lại hiển thị thời gian xử lý từng bước, biểu đồ hiệu năng, mô phỏng chuyển cảng và kết quả tối ưu điều phối.

![Hình 27. Màn hình chính của dashboard, cảng Baltimore ngày 01/01/2024](../figures/dashboard_ver1.png)

Ba notebook trong thư mục `notebooks/` đọc từ kết quả đã lưu và có ô cấu hình ở đầu trang để đổi tập dữ liệu, lượt đo, ngày hoặc vùng.

| Notebook | Nội dung |
| :--- | :--- |
| `01_ais_data_and_quality.ipynb` | Dữ liệu đầu vào, các bước lọc, kiểm chứng hành trình |
| `02_scaling_and_bottlenecks.ipynb` | Spark theo executor, tài nguyên, DuckDB, cải tiến |
| `03_ais_analysis_and_serving.ipynb` | Tàu theo giờ, lần dừng, NoSQL và Parquet |

## 16. Mẫu tháng 03/2024

Mẫu gồm ba ngày 25 đến 27/03/2024 với 3.137.433 dòng. Mẫu giữ toàn bộ bản ghi trong khung nghiên cứu và lấy một phần mười bản ghi ngoài khung, nên tổng số dòng không phản ánh lưu lượng thật. Sau khi lọc còn 128.966 điểm của 109 tàu.

[Biểu đồ: Hình 28. Hành trình và tốc độ của tàu 636092898 ngày 26 và 27/03/2024](../figures/full_report_ver1.html#march)

Trong khung nghiên cứu, tàu được theo dõi 43,23 giờ, từ 04:46 ngày 26/03 đến hết ngày 27/03. Tàu có tốc độ không quá 1 hải lý/giờ trong 35,59 giờ, tức 82,3% thời gian, và có 13 lần dừng từ 15 phút. Phần lớn thời gian tàu nằm ngoài các vùng đã khai báo, và chỉ vào cảng Virginia trong 2,14 giờ cuối. Một tàu không đủ để kết luận về ảnh hưởng của sự cố. Thời gian xử lý mẫu này với mã hiện tại: chưa đo.

## 17. Sự cố trong quá trình đo

| Sự cố | Xử lý | Ảnh hưởng đến kết quả |
| :--- | :--- | :--- |
| 3 tệp thô trên HDFS lỗi mã tổng kiểm | Nạp lại từ bản gốc đã khớp MD5, chạy lại lượt đo | Đầu ra sau đó giống các lượt khác |
| Máy gặp lỗi màn hình xanh giữa đợt đo cải tiến 31 ngày | Chạy lại lượt bị dở, thêm một vòng đo thứ tư | Nếu chỉ dùng các lượt trước khi sập, mức giảm là 26% thay vì 28% |
| 6 lượt 31 ngày chạy khi script đo có thay đổi chưa commit | Ghi nhận trong `meta.json` | Mã xử lý dữ liệu không đổi |
| DuckDB vượt trần RAM khi đọc 31 tệp nén với giới hạn 4 GB | Giảm giới hạn của DuckDB xuống 3 GB cho mọi lượt | Mọi lượt đo dùng cùng giới hạn |

Nguyên nhân của hai sự cố đầu chưa được xác định. Bản ghi gọn đạt 96,35 giây ở vòng 3 trước khi sập và 96,34 giây ở vòng 4 sau khi khởi động lại.

## 18. Hạn chế

Mọi số đo đến từ một laptop, nên không suy ra được hiệu năng của Spark trên cụm nhiều máy. Mỗi cấu hình chỉ có 3 hoặc 4 lượt đo, không đủ để kiểm định thống kê. Spark và DuckDB được đo ở hai khoảng thời gian khác nhau trong cùng một buổi.

Năm khoảng trống của nguồn dữ liệu làm tăng số hành trình và cắt ngắn nhiều lần dừng. Lần dừng đã bắt đầu trước ngày 01 hoặc chưa kết thúc vào ngày 31 cũng bị cắt. Năm vùng hình chữ nhật chưa bao hết nơi tàu tập trung, vì vậy 609 lần dừng không gắn được với vùng nào.

Trạng thái dừng chỉ được suy ra từ tốc độ. Chiều dài, mớn nước và loại tàu do tàu tự khai. Mô phỏng dùng thời gian chờ, hạn giao và số lô giả định. Dashboard cần Internet để tải thư viện Plotly.js và nền bản đồ.

## 19. Kết luận và hướng phát triển

Đề tài đã xây dựng được một quy trình xử lý 221.847.844 dòng AIS thành hành trình và sự kiện, với đầu ra trùng nhau giữa hai bản cài đặt độc lập. Mọi số đo hiệu năng trên dữ liệu tháng 01 đều có log để tra lại.

Với khối lượng và phần cứng này, số đo chưa cho thấy lợi ích về tốc độ khi dùng Spark. DuckDB xử lý cùng dữ liệu nhanh hơn 2,5 lần so với Spark 3 executor trước cải tiến. Giá trị của phần Spark trong đề tài nằm ở việc thực hành xử lý phân tán và hiểu được điểm nghẽn bằng số đo. Với nhu cầu đọc của dashboard một người dùng, Parquet và DuckDB là đủ.

| Hướng phát triển | Lý do |
| :--- | :--- |
| Nối hành trình và lần dừng qua khoảng trống của nguồn dữ liệu | 387 trong 463 lần cắt đến từ năm khoảng trống |
| Vẽ lại các vùng theo mật độ thực tế | 609 trong 1.343 lần dừng nằm ngoài các vùng |
| Thu thập tháng 02 đến tháng 05/2024 với cùng phạm vi | Cần để so sánh lưu lượng trước và sau khi cầu sập |
| Đo Spark trên nhiều máy thật hoặc dữ liệu vượt một máy | Trường hợp Spark có thể có lợi, hiện chưa đo |
| Đo truy vấn đồng thời và khi bộ nhớ đệm trống | Cần trước khi chọn nơi lưu cho nhiều người dùng |
| Thêm hạn giao và số lô thật, rồi giải bài toán thứ tự qua luồng | Phần tối ưu hiện chỉ là mô phỏng |

## 20. Tái lập kết quả

Các lệnh chạy tại thư mục gốc của dự án, sau khi đã đặt tệp AIS vào `data/raw/`. Hướng dẫn đầy đủ nằm trong `README.md`.

| Việc | Lệnh |
| :--- | :--- |
| Khởi động HDFS và Spark | `docker compose -f docker/docker-compose.yml --profile core up -d` |
| Đo Spark | `.\scripts\run_spark_benchmark.ps1 -Subset "1d","3d","7d","31d" -MeasuredRuns 3` |
| Đo DuckDB | `.\scripts\run_duckdb_benchmark.ps1 -Subset "1d","3d","7d","31d" -MeasuredRuns 3` |
| Đo cải tiến Spark | `.\scripts\run_spark_improvement.ps1 -Subset "7d","31d" -MeasuredRuns 3` |
| Đo NoSQL và Parquet | `.\scripts\run_nosql_benchmark.ps1 -MeasuredRuns 3` |
| Tìm khoảng trống của nguồn | `python -m src.processing.feed_gaps`, chạy trong image `docker-app` |
| Vẽ biểu đồ của báo cáo này | `python -m src.visualization.plot_report`, chạy trong image `docker-app` |
| Dựng báo cáo HTML | `python -m src.visualization.build_report` |

Mỗi lượt đo là một thư mục trong `data/simulation/runs/`, gồm cấu hình, phiên bản mã nguồn, log, số đo theo bước, tài nguyên và mã tổng kiểm đầu ra. Bảng `index.csv` trong cùng thư mục tổng hợp mọi lượt. Số liệu chất lượng dữ liệu nằm trong `data/simulation/quality/`.

## Phụ lục. Thời gian của từng lượt đo

Thời gian tính bằng giây, theo thứ tự vòng đo. Các lượt làm nóng không được liệt kê.

| Tập | Cấu hình | Từng lượt (s) | Trung vị (s) |
| :--- | :--- | :--- | ---: |
| 1 ngày | Spark, 1 executor, đợt đo ở mục 8 | 21,5; 20,2; 21,7 | 21,5 |
| 1 ngày | Spark, 2 executor, đợt đo ở mục 8 | 24,9; 22,9; 23,2 | 23,2 |
| 1 ngày | Spark, 3 executor, đợt đo ở mục 8 | 24,6; 25,0; 23,3 | 24,6 |
| 1 ngày | DuckDB, CSV | 1,7; 1,6; 1,7 | 1,7 |
| 1 ngày | DuckDB, tệp nén | 5,9; 5,6; 5,5 | 5,6 |
| 3 ngày | Spark, 1 executor, đợt đo ở mục 8 | 34,8; 31,3; 31,5 | 31,5 |
| 3 ngày | Spark, 2 executor, đợt đo ở mục 8 | 31,2; 29,9; 27,9 | 29,9 |
| 3 ngày | Spark, 3 executor, đợt đo ở mục 8 | 32,7; 29,3; 27,9 | 29,3 |
| 3 ngày | DuckDB, CSV | 4,7; 4,5; 4,5 | 4,5 |
| 3 ngày | DuckDB, tệp nén | 14,7; 13,6; 13,2 | 13,6 |
| 7 ngày | Spark, 1 executor, đợt đo ở mục 8 | 69,5; 64,1; 67,6 | 67,6 |
| 7 ngày | Spark, 2 executor, đợt đo ở mục 8 | 50,7; 54,6; 51,7 | 51,7 |
| 7 ngày | Spark, 3 executor, đợt đo ở mục 8 | 49,4; 52,1; 50,0 | 50,0 |
| 7 ngày | Spark, 3 executor, bản gốc ở mục 11 | 51,0; 47,6; 46,5 | 47,6 |
| 7 ngày | Spark, 3 executor, bỏ bước đếm | 44,0; 40,3; 41,0 | 41,0 |
| 7 ngày | Spark, 3 executor, bỏ bước đếm, ghi gọn | 38,3; 37,5; 38,9 | 38,3 |
| 7 ngày | DuckDB, CSV | 10,6; 10,4; 10,6 | 10,6 |
| 7 ngày | DuckDB, tệp nén | 30,7; 34,1; 33,8 | 33,8 |
| 31 ngày | Spark, 1 executor, đợt đo ở mục 8 | 201,9; 200,7; 196,3 | 200,7 |
| 31 ngày | Spark, 2 executor, đợt đo ở mục 8 | 141,7; 162,9; 143,9 | 143,9 |
| 31 ngày | Spark, 3 executor, đợt đo ở mục 8 | 143,1; 141,8; 144,0 | 143,1 |
| 31 ngày | Spark, 3 executor, bản gốc ở mục 11 | 132,1; 123,4; 143,6; 134,5 | 133,3 |
| 31 ngày | Spark, 3 executor, bỏ bước đếm | 107,6; 118,7; 111,1; 116,2 | 113,6 |
| 31 ngày | Spark, 3 executor, bỏ bước đếm, ghi gọn | 91,7; 94,3; 96,4; 96,3 | 95,3 |
| 31 ngày | DuckDB, CSV | 53,7; 57,2; 56,5 | 56,5 |
| 31 ngày | DuckDB, tệp nén | 93,3; 93,4; 88,4 | 93,3 |
