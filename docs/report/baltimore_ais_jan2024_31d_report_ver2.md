# Báo cáo thực nghiệm hiệu năng trên dữ liệu AIS tháng 01/2024

Tài liệu trình bày kết quả đo Spark, DuckDB, MongoDB và Cassandra trên dữ liệu 1, 3, 7 và 31 ngày. Phiên bản này thay cho ver1, vốn chỉ có một lượt đo cho mỗi cấu hình. Mô tả dữ liệu và quy trình nằm trong [báo cáo triển khai](baltimore_ais_implementation_report_ver2.md).

<!-- cards -->
| Thông số | Giá trị |
| :--- | :--- |
| Dữ liệu lớn nhất | 221.847.844 dòng, 22,81 GB CSV |
| Spark 1, 2, 3 executor | 200,7, 143,9 và 143,1 giây |
| Spark sau cải tiến | 95,3 giây |
| DuckDB, đọc CSV | 56,5 giây |
| CPU chờ đĩa, 31 ngày | trung vị 0,2 đến 0,3% |

## 1. Điều kiện đo

Máy đo là laptop Intel Core i5-12450H, gồm 4 nhân hiệu năng cao và 4 nhân tiết kiệm điện, 12 luồng, 15,73 GB RAM. Máy ảo Docker có 7,622 GiB RAM và 2 GiB swap. Mỗi executor dùng 2 nhân và 1.536 MB bộ nhớ heap. MongoDB và Cassandra được tắt khi đo Spark và DuckDB.

Mỗi cấu hình có một lượt làm nóng không tính vào kết quả và ít nhất 3 lượt đo. Thứ tự các cấu hình được luân phiên giữa các vòng để giảm ảnh hưởng của nhiệt độ và bộ nhớ đệm. Thời gian báo cáo là trung vị, kèm giá trị nhỏ nhất và lớn nhất. Với 3 hoặc 4 lượt, số mẫu quá nhỏ để kiểm định thống kê, nên hai cấu hình có khoảng đo chồng nhau được xem là chưa phân biệt được.

Với mỗi tập dữ liệu, mọi lượt Spark có cùng số dòng và cùng mã tổng kiểm của đầu ra.

| Tập | Số dòng vào | Điểm sạch | Hành trình | Sự kiện |
| :--- | ---: | ---: | ---: | ---: |
| 1 ngày | 7.293.408 | 36.961 | 75 | 249 |
| 3 ngày | 21.873.664 | 122.160 | 100 | 641 |
| 7 ngày | 50.873.091 | 285.540 | 148 | 1.557 |
| 31 ngày | 221.847.844 | 1.291.343 | 854 | 7.903 |

## 2. Số executor và thời gian chạy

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

Với 1 ngày dữ liệu, một executor cho thời gian thấp nhất. Với 7 và 31 ngày, executor thứ hai rút ngắn thời gian rõ rệt, còn khoảng đo của 2 và 3 executor chồng lên nhau. Ở tập 3 ngày, 1 và 3 executor cũng có khoảng đo chồng nhau.

## 3. Thời gian theo bước và tài nguyên

Bảng dưới là trung vị từng bước trên 31 ngày, tính bằng giây.

| Bước | 1 executor | 2 executor | 3 executor |
| :--- | ---: | ---: | ---: |
| Đếm dòng đầu vào | 35,4 | 27,9 | 27,4 |
| Đọc, lọc, khử trùng | 119,6 | 86,9 | 76,1 |
| Tách hành trình và sự kiện | 7,5 | 7,6 | 9,3 |
| Ghi Parquet | 38,1 | 23,0 | 30,4 |

Phiên bản trước cho rằng executor thứ ba không có ích vì ổ đĩa của DataNode duy nhất bị nghẽn. Số đo mới không ủng hộ giả thuyết này ở bước đọc. Ở bước đọc, lọc và khử trùng, task dùng CPU 96 đến 97% thời gian chạy, tính theo trung vị của từng cấu hình. Trong cả lượt chạy, trung vị tỷ lệ CPU của máy ảo chờ đĩa là 0,2 đến 0,3%, lượt cao nhất là 0,7%, dù mỗi lượt đọc khoảng 40 GiB từ đĩa.

Điều quan sát được là tổng thời gian CPU của bước này tăng từ 227 giây với 1 executor lên 328 giây với 2 executor và 425 giây với 3 executor, trong khi lượng dữ liệu không đổi. Mỗi nhân vì vậy làm việc chậm đi khi có nhiều nhân cùng chạy. Siêu phân luồng, nhân tiết kiệm điện, xung nhịp giảm khi tải cao và băng thông bộ nhớ đều là lời giải thích có thể, nhưng chưa được đo riêng.

Bước ghi Parquet có đặc điểm khác: trung vị tỷ lệ dùng CPU của task chỉ từ 34 đến 54%, và dao động nhiều giữa các lượt. Phần thời gian chờ còn lại chưa rõ nguyên nhân.

## 4. Đối chứng trên máy đơn bằng DuckDB

DuckDB 1.5.6 chạy cùng quy tắc xử lý, với 6 luồng, trong container giới hạn 4,5 GiB RAM và `memory_limit=3GB` của riêng DuckDB. Spark có 3 executor, mỗi executor 1.536 MiB bộ nhớ heap, tổng 4,5 GiB. Driver của Spark và HDFS nằm ngoài mức này. Đầu ra của cả 24 lượt đo DuckDB giống Spark ở từng dòng và từng cột, với số thực so đến 9 chữ số thập phân.

[Biểu đồ: thời gian của DuckDB và Spark theo số dòng đầu vào](../figures/duckdb_vs_spark_ver1.html)

| Tập | Spark, ETL (s) | DuckDB, CSV (s) | Tỷ lệ | Spark, cả nạp (s) | DuckDB, tệp nén (s) | Tỷ lệ |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 ngày | 24,6 | 1,7 | 14,3 | 35,2 | 5,6 | 6,3 |
| 3 ngày | 29,3 | 4,5 | 6,5 | 52,3 | 13,6 | 3,9 |
| 7 ngày | 50,0 | 10,6 | 4,7 | 97,8 | 33,8 | 2,9 |
| 31 ngày | 143,1 | 56,5 | 2,5 | 344,5 | 93,3 | 3,7 |

Cột Spark cả nạp cộng thời gian ETL với thời gian giải nén và nạp HDFS. Với 31 ngày, hai việc này mất 88,2 và 113,1 giây, mỗi việc đo một lượt.

DuckDB nhanh hơn ở cả bốn kích thước. Tỷ lệ chênh lệch của phần ETL giảm dần khi dữ liệu tăng, nhưng hai đường chưa giao nhau trong phạm vi đã đo. Kết quả này chỉ áp dụng cho một laptop và dữ liệu vừa với ổ đĩa của nó. Trường hợp dữ liệu vượt quá một máy chưa đo.

## 5. Cải tiến quy trình Spark

Hai thay đổi được thử với 3 executor. Thay đổi thứ nhất bỏ lượt đọc toàn bộ CSV chỉ để đếm dòng, vì số dòng đã có trong tệp kê khai và dung lượng từng tệp trên HDFS được đối chiếu trước khi dùng. Thay đổi thứ hai lưu cache hành trình và sự kiện, rồi ghi mỗi ngày một tệp Parquet.

[Biểu đồ: thời gian từng bước trước và sau cải tiến](../figures/spark_improvement_ver1.html)

| Tập | Phiên bản | Trung vị (s) | Khoảng đo (s) | Số lượt | Giảm |
| :--- | :--- | ---: | ---: | ---: | ---: |
| 7 ngày | Gốc | 47,6 | 46,5 đến 51,0 | 3 | |
| 7 ngày | Bỏ bước đếm | 41,0 | 40,3 đến 44,0 | 3 | 14% |
| 7 ngày | Bỏ bước đếm, ghi gọn | 38,3 | 37,5 đến 38,9 | 3 | 19% |
| 31 ngày | Gốc | 133,3 | 123,4 đến 143,6 | 4 | |
| 31 ngày | Bỏ bước đếm | 113,6 | 107,6 đến 118,7 | 4 | 15% |
| 31 ngày | Bỏ bước đếm, ghi gọn | 95,3 | 91,7 đến 96,4 | 4 | 28% |

Bỏ bước đếm giảm lượng đọc đĩa ở tập 31 ngày từ 41,9 xuống 21,0 GiB. Thời gian tiết kiệm được ít hơn thời gian của chính bước đếm, vì bước đọc ngay sau đó chậm thêm 6,2 giây. Ghi gọn giảm bước ghi từ 27,4 xuống 7,5 giây và làm bước tách hành trình, sự kiện tăng 2,2 giây. Đầu ra của ba phiên bản giống nhau.

Máy gặp lỗi màn hình xanh giữa đợt đo 31 ngày, nên một vòng đo thứ tư được thêm vào để kiểm tra. Bản ghi gọn đạt 96,35 giây ở vòng 3 trước khi sập và 96,34 giây ở vòng 4 sau khi khởi động lại, còn bản gốc chậm hơn sau khi khởi động lại. Nếu chỉ dùng các lượt trước khi sập, mức giảm là 26%.

Bản gốc ở bảng này nhanh hơn 3 executor trong mục 2 vì được đo ở một đợt khác. Chỉ nên so các phiên bản trong cùng một đợt đo.

## 6. Parquet, MongoDB và Cassandra

Phép so sánh dùng 1.291.343 điểm và 7.903 sự kiện. Truy vấn Q1 lấy hành trình của một tàu trong một ngày, Q2 lấy sự kiện của một vùng trong một ngày. Mỗi loại có 100 truy vấn khác nhau, đo 3 lượt, gửi lần lượt từ một tiến trình Python. Nội dung trả về giống nhau giữa bốn cách đọc ở mọi truy vấn.

[Biểu đồ: độ trễ truy vấn, thời gian nạp và dung lượng](../figures/nosql_vs_parquet_ver1.html)

| Cách lưu và đọc | Nạp (s) | Dung lượng (MB) | Q1 trung vị (ms) | Q1 P95 (ms) | Q2 trung vị (ms) | Q2 P95 (ms) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| MongoDB 7.0.37 | 28,5 | 226,3 | 1,9 | 3,5 | 0,4 | 0,8 |
| Cassandra 4.1.12 | 136,2 | 84,3 | 2,5 | 4,4 | 1,0 | 2,6 |
| Parquet, DuckDB | không cần | 35,4 | 2,9 | 3,9 | 1,4 | 1,7 |
| Parquet, Spark | không cần | 35,4 | 162,4 | 261,4 | 116,9 | 147,4 |

MongoDB có độ trễ trung vị thấp nhất. Parquet đọc bằng DuckDB chậm hơn khoảng 1 ms, không cần bước nạp và chiếm ít dung lượng nhất, dù giữ đủ các cột trong khi hai cơ sở dữ liệu chỉ giữ cột cần truy vấn. Spark chậm hơn hẳn với loại truy vấn nhỏ này.

Dữ liệu đã nằm trong bộ nhớ đệm khi đo. Độ trễ khi nhiều người truy vấn cùng lúc và khi bộ nhớ đệm trống: chưa đo. Thời gian nạp phụ thuộc vào cách ghi từ một tiến trình Python, nên không phải tốc độ nạp tối đa của hai cơ sở dữ liệu.

## 7. Hạn chế

Ba worker Spark dùng chung một máy vật lý, nên kết quả không cho biết Spark mở rộng ra sao trên nhiều máy. Tập 1 và 3 ngày được đọc gần như trọn vẹn từ bộ nhớ đệm, còn tập 31 ngày phải đọc từ đĩa, vì vậy không nên so tốc độ đọc giữa các tập. Tập 7 ngày có đẩy dữ liệu ra swap. Spark và DuckDB được đo ở hai khoảng thời gian khác nhau trong cùng một buổi.

Một lượt 31 ngày với 2 executor phải chạy lại vì 3 tệp trên HDFS hỏng, sau khi nạp lại từ bản gốc đã đối chiếu với NOAA. Sáu lượt 31 ngày được ghi nhận là chạy khi script đo có thay đổi chưa commit; mã xử lý dữ liệu không đổi.

## 8. Thay đổi so với ver1

| Nội dung trong ver1 | Phiên bản này |
| :--- | :--- |
| 1, 2, 3 executor: 240,7, 164,7 và 159,9 giây, mỗi cấu hình một lượt | 200,7, 143,9 và 143,1 giây, trung vị ba lượt, mã xử lý đã sửa |
| Executor thứ ba kém hiệu quả do nghẽn đĩa của DataNode | Không được số đo ủng hộ ở bước đọc; mỗi nhân chậm đi khi thêm nhân |
| 8.752 sự kiện | 7.903 sự kiện sau khi áp dụng ngưỡng dừng 15 phút |
| Parquet qua Spark đọc từ cache: 274,59 và 240,17 ms | Đọc từ tệp: 162,4 và 116,9 ms, trên bộ truy vấn khác |
| Không có đối chứng máy đơn | Có DuckDB với đầu ra đối chiếu từng dòng |

Hai bộ số không nên so trực tiếp với nhau, vì mã xử lý, số lượt đo và bộ truy vấn đều đã thay đổi.

## 9. Nguồn số liệu

Mỗi lượt đo là một thư mục trong `data/simulation/runs/`. Lượt Spark ở mục 2 có tên dạng `31d_e3_r1`, DuckDB dạng `31d_duckdb_csv_r1`, cải tiến dạng `31d_e3_compact_r1`, và NoSQL dạng `31d_nosql_mongodb_r1`. Bảng `index.csv` trong cùng thư mục tổng hợp mọi lượt. Thời gian giải nén và nạp HDFS nằm trong `ingest_31d.json`. Các biểu đồ và phép tính có thể chạy lại từ `notebooks/02_scaling_and_bottlenecks.ipynb`.
