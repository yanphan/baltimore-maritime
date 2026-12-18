# Báo cáo triển khai hệ thống phân tích dữ liệu AIS khu vực Baltimore – Virginia

Tài liệu mô tả hệ thống đã xây dựng, dữ liệu đã dùng, cách kiểm chứng và các kết quả chính. Số liệu hiệu năng chi tiết nằm trong [báo cáo thực nghiệm 31 ngày](baltimore_ais_jan2024_31d_report_ver2.md). Phiên bản này thay cho ver1, vốn dựa trên 7 ngày dữ liệu và một cách tính lần dừng đã được sửa.

<!-- cards -->
| Thông số | Giá trị |
| :--- | :--- |
| Dữ liệu đầu vào | 221.847.844 dòng, 31 ngày |
| Dữ liệu giữ lại | 1.291.343 điểm (0,58%) |
| Kết quả tái tạo | 854 hành trình, 7.903 sự kiện |
| Spark 3 executor sau cải tiến | 95,3 giây, giảm 28% |
| DuckDB trên cùng máy | 56,5 giây |

## 1. Bối cảnh và mục tiêu

Dữ liệu AIS ghi lại vị trí và tốc độ do tàu tự phát, nên cho phép quan sát hoạt động của tàu hàng mà không cần số liệu nội bộ của cảng. Đề tài dùng dữ liệu này để dựng lại hành trình tàu hàng giữa Baltimore và Virginia, đồng thời đánh giá các công cụ dữ liệu lớn trên cùng một bài toán.

Hệ thống được đánh giá theo bốn câu hỏi. Kết quả xử lý có đúng không, xét bằng cách tính lại độc lập từ dữ liệu gốc. Thêm executor có rút ngắn thời gian không. Spark có lợi hơn một công cụ chạy trên máy đơn ở quy mô này không. Sau khi xử lý, nên đọc kết quả từ Parquet hay từ một cơ sở dữ liệu NoSQL.

Phần tối ưu thứ tự tàu qua luồng mới ở mức mô phỏng ba chính sách đơn giản với tham số giả định, trình bày ở mục 6. Bài toán tối ưu thứ tự đầy đủ chưa được giải.

## 2. Dữ liệu

Dữ liệu là các tệp AIS theo ngày do NOAA công bố tại danh mục [csv2024](https://noaaocm.blob.core.windows.net/ais/csv2/csv2024/index.html). Bộ chính gồm 31 tệp từ 2024-01-01 đến 2024-01-31, dung lượng 6,04 GB khi nén và 22,81 GB khi giải nén. Mã MD5 của cả 31 tệp trùng với giá trị trên máy chủ NOAA; dung lượng, số dòng và mã sha256 từng tệp được lưu trong `data/simulation/quality/raw_manifest.json`.

Tháng 01/2024 dùng để đo khả năng xử lý và mô tả tàu hàng. Mẫu ba ngày 25 đến 27/03/2024 chỉ dùng để minh họa hành trình quanh thời điểm cầu Francis Scott Key sập, xem [báo cáo mẫu tháng 03](baltimore_ais_mar25_27_benchmark_ver2.md). Hai khoảng này không đủ để kết luận lưu lượng thay đổi trước và sau sự cố.

Mỗi dòng có 17 thuộc tính. Tỷ lệ khuyết dưới đây tính trên toàn bộ 221.847.844 dòng thô.

| Thuộc tính | Nhóm | Ý nghĩa | Đơn vị | Khuyết |
| :--- | :--- | :--- | :--- | ---: |
| `mmsi` | Định danh | Mã nhận dạng trạm phát của tàu | | 0,00% |
| `imo` | Định danh | Số IMO của thân tàu | | 58,01% |
| `vessel_name` | Định danh | Tên tàu | | 0,11% |
| `call_sign` | Định danh | Hô hiệu vô tuyến | | 10,56% |
| `base_date_time` | Thời gian | Thời điểm phát tin | UTC | 0,00% |
| `longitude` | Vị trí | Kinh độ | độ | 0,00% |
| `latitude` | Vị trí | Vĩ độ | độ | 0,00% |
| `sog` | Chuyển động | Tốc độ so với mặt đất | hải lý/giờ | 0,21% |
| `cog` | Chuyển động | Hướng di chuyển so với mặt đất | độ | 16,04% |
| `heading` | Chuyển động | Hướng mũi tàu | độ | 51,06% |
| `status` | Phân loại | Mã trạng thái hành hải do tàu khai | | 31,67% |
| `vessel_type` | Phân loại | Mã loại tàu, 70 đến 79 là tàu hàng | | 0,52% |
| `cargo` | Phân loại | Mã loại hàng | | 28,67% |
| `transceiver` | Phân loại | Lớp thiết bị phát | | 0,00% |
| `length` | Kích thước | Chiều dài tàu | m | 1,86% |
| `width` | Kích thước | Chiều rộng tàu | m | 3,16% |
| `draft` | Kích thước | Mớn nước do tàu khai | m | 40,58% |

## 3. Kiến trúc và quy trình xử lý

Hệ thống chạy bằng Docker trên một laptop Intel Core i5-12450H (8 nhân, 12 luồng, 15,73 GB RAM). Máy ảo Docker được cấp 7,622 GiB RAM. Cụm gồm HDFS 3.4.2 với một NameNode và một DataNode, Spark 3.5.8 với một master và ba worker, mỗi worker 2 nhân và 2 GB RAM. MongoDB 7.0.37 và Cassandra 4.1.12 chạy mỗi loại một nút. Ba worker cùng nằm trên một máy vật lý, nên đây không phải cụm nhiều máy thật.

<!-- pipeline -->

| Bước | Mã nguồn | Đầu vào | Kỹ thuật | Đầu ra |
| :--- | :--- | :--- | :--- | :--- |
| Nạp | `src/ingestion/upload_hdfs.py` | Tệp `.csv.zst` theo ngày | Giải nén, ghi qua WebHDFS | CSV trên HDFS, `/ais/raw/date=<ngày>` |
| Lọc và khử trùng | `src/processing/ais_etl.py` | CSV | Lọc theo khung tọa độ, loại tàu, tốc độ; `row_number` theo cặp tàu và thời gian | `ais_clean` |
| Tách hành trình | `src/processing/ais_etl.py` | `ais_clean` | Hàm cửa sổ theo tàu, tách khi mất tín hiệu quá 60 phút | `trajectories` |
| Suy ra sự kiện | `src/processing/ais_etl.py` | Điểm đã gán hành trình | So vùng của điểm liền kề, gom điểm dừng liên tiếp | `events` |
| Phục vụ | `src/visualization/server.py` | Parquet chia theo ngày | DuckDB đọc thẳng phân vùng cần thiết | Dashboard |

Khung nghiên cứu nằm trong vĩ độ 36,75 đến 39,45 và kinh độ -76,75 đến -75,60. Bên trong có năm vùng hình chữ nhật: cảng Baltimore, luồng Baltimore, khu neo Baltimore, cảng Virginia và cửa vào Virginia. Các vùng này do đề tài tự đặt trong `configs/pipeline.json`, không phải ranh giới pháp lý.

Một lần dừng được ghi nhận khi các điểm liên tiếp trong cùng hành trình có tốc độ không quá 1 hải lý/giờ và kéo dài ít nhất 15 phút. Đây là suy luận từ tốc độ AIS, không xác nhận tàu đang neo hay cập bến.

## 4. Chất lượng dữ liệu và kiểm chứng

Hệ thống giữ lại 1.291.343 trên 221.847.844 dòng, tức 0,58%. Bảng dưới cho biết dòng bị bỏ ở bước nào.

| Bước lọc | Số dòng bỏ | Số dòng còn lại | Lý do |
| :--- | ---: | ---: | :--- |
| Thiếu MMSI, thời gian lỗi, tọa độ không hợp lệ | 0 | 221.847.844 | Lỗi |
| Tốc độ ngoài khoảng 0 đến 50 hải lý/giờ | 2.397 | 221.845.447 | Lỗi |
| Ngoài khung Baltimore – Virginia | 213.142.075 | 8.703.372 | Ngoài phạm vi |
| Không phải tàu hàng | 7.411.853 | 1.291.519 | Ngoài phạm vi |
| Trùng cặp tàu và thời gian | 176 | 1.291.343 | Lỗi |

Chỉ 2.573 dòng bị bỏ vì lỗi, còn 220.553.928 dòng nằm ngoài phạm vi nghiên cứu. Tỷ lệ giữ lại thấp vì tệp gốc bao gồm nhiều vùng biển và nhiều loại tàu. Cả 176 dòng trùng có nội dung giống hệt dòng được giữ.

Bốn tàu thuộc bốn tình huống khó được tính lại bằng Python thuần từ dữ liệu gốc, rồi so với đầu ra của Spark. Số điểm sạch, các đoạn hành trình, lần dừng và số lần đổi vùng đều trùng ở cả bốn tàu.

| MMSI | Tình huống | Điểm gốc | Điểm sạch | Lần dừng |
| :--- | :--- | ---: | ---: | ---: |
| 636020347 | Đi qua nửa đêm | 5.024 | 1.548 | 1 |
| 367766220 | Mất tín hiệu hơn 60 phút | 37.127 | 37.127 | 11 |
| 357357000 | Sát ranh giới vùng | 6.909 | 5.657 | 5 |
| 338902000 | Lần dừng dài nhất | 11.769 | 11.769 | 5 |

Phép kiểm này chỉ bao phủ bốn trong 391 tàu. Ngoài ra, một bản cài đặt độc lập của toàn bộ quy trình bằng DuckDB cho đầu ra giống Spark ở từng dòng trên cả bốn tập dữ liệu, với số thực so đến 9 chữ số thập phân.

## 5. Kết quả chính

Trên 31 ngày dữ liệu, thời gian ETL trung vị của Spark là 200,7 giây với 1 executor, 143,9 giây với 2 executor và 143,1 giây với 3 executor. Executor thứ ba không mang lại cải thiện phân biệt được với dao động giữa các lượt đo. Sau khi bỏ lượt đếm dòng và ghi ít tệp hơn, bản 3 executor giảm từ 133,3 xuống 95,3 giây trong cùng một đợt đo.

DuckDB trên cùng máy, cùng 6 nhân, xử lý xong trong 56,5 giây và nhanh hơn Spark ở cả bốn kích thước đã đo. Với khối lượng và phần cứng này, số đo chưa cho thấy lợi ích về tốc độ khi dùng Spark.

Khi đọc kết quả cho dashboard, Parquet qua DuckDB có độ trễ trung vị 2,9 ms cho truy vấn hành trình và 1,4 ms cho truy vấn sự kiện. MongoDB đạt 1,9 ms và 0,4 ms nhưng cần 28,5 giây nạp và 226,3 MB, so với 35,4 MB của Parquet. Vì chênh lệch khoảng 1 ms không đáng kể với một người dùng, dashboard đọc thẳng Parquet.

## 6. Ứng dụng

Dashboard trả lời câu hỏi mỗi giờ có bao nhiêu tàu hàng trong một vùng và chúng đi đâu. Người dùng chọn ngày và vùng, bấm một giờ để xem danh sách tàu, rồi bấm một tàu để xem hành trình trong ngày và các lần dừng. Ba notebook trong `notebooks/` trình bày phần dữ liệu, phần hiệu năng và phần phân tích, đọc từ kết quả đã lưu.

Phần mô phỏng so sánh việc chờ ở Baltimore với việc chuyển sang Virginia. Với tàu đến lúc $a$ và hạn giao $d$, thời điểm hoàn thành là $c = a + W$ nếu chờ và $c = a + D + R$ nếu chuyển, trong đó $W$ là thời gian chờ, $D$ là thời gian đi thêm và $R$ là thời gian vận chuyển bộ. Số giờ trễ là $\max(0, c - d)$. Số tàu được chuyển không vượt quá năng lực tiếp nhận $K$ và mỗi tàu chuyển phải có mớn nước phù hợp.

| Tham số giả định | Giá trị mặc định |
| :--- | ---: |
| Thời gian chờ $W$ | 48 giờ |
| Thời gian đi thêm $D$ | 14 giờ |
| Vận chuyển bộ $R$ | 6 giờ |
| Năng lực tiếp nhận $K$ | 10 tàu |
| Hạn giao sau khi đến | 54 giờ |
| Số lô hàng mỗi tàu | 120 lô |

Ba chính sách được so sánh là tất cả chờ, chuyển theo thứ tự đến và ưu tiên tàu dễ trễ hạn. Với 40 hành trình đầu tiên và tham số mặc định, cả ba đều không có lô hàng trễ. Khi thời gian chờ tăng lên 70 giờ, phương án tất cả chờ có 4.800 lô trễ, hai phương án còn lại có 3.600 lô. Hai phương án này bằng nhau vì mọi tàu có cùng khoảng thời gian đến hạn và cùng số lô giả định. Kết quả chỉ minh họa cách hoạt động của mô hình, không phải dự báo.

## 7. Hạn chế

Mọi số đo đến từ một laptop, nên không suy ra được hiệu năng của Spark trên cụm nhiều máy. Mỗi cấu hình chỉ có 3 hoặc 4 lượt đo, vì vậy báo cáo dùng trung vị và khoảng đo, không dùng kiểm định thống kê. Dữ liệu tháng 01 chỉ có tàu trong khung tọa độ, nên phần lớn hành trình bị cắt ở rìa và chưa biết tàu đi tiếp đến đâu. Lần dừng đã bắt đầu trước ngày 01 hoặc chưa kết thúc vào ngày 31 có thời gian thật dài hơn giá trị ghi nhận.

Trong thời gian đo, máy từng gặp lỗi màn hình xanh, và có 3 tệp trên HDFS bị hỏng phải nạp lại. Các lượt bị ảnh hưởng đã được chạy lại và đầu ra được đối chiếu. Nguyên nhân của hai sự cố chưa được xác định.

## 8. Thay đổi so với ver1

| Nội dung trong ver1 | Phiên bản này |
| :--- | :--- |
| Sự kiện dừng tính cho mọi lần tốc độ giảm thấp, kể cả rất ngắn | Chỉ tính lần dừng từ 15 phút; tổng sự kiện 31 ngày giảm từ 8.752 xuống 7.903 |
| Tập 7 ngày chỉ có một lượt đo với 3 executor | Mỗi cấu hình có ít nhất 3 lượt đo, thứ tự luân phiên |
| Parquet được đọc từ bộ nhớ của Spark sau khi lưu cache | Parquet được đọc từ tệp ở từng truy vấn |
| Đối chiếu NoSQL bằng số dòng trả về | Đối chiếu nội dung từng dòng |
| Dashboard ghi là Streamlit | Dashboard dùng FastAPI và Plotly.js |

## 9. Tái lập và nguồn số liệu

Các lệnh chạy theo thứ tự nằm trong `README.md`. Mỗi lượt đo có một thư mục riêng trong `data/simulation/runs/`, gồm thông tin phiên bản mã nguồn, log, số đo theo bước, tài nguyên và kết quả đối chiếu đầu ra. Bảng tổng hợp là `data/simulation/runs/index.csv`. Số liệu chất lượng dữ liệu nằm trong `data/simulation/quality/`.
