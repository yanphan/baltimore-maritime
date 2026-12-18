# Báo cáo phân tích thời gian và hiệu năng hệ thống AIS cảng Baltimore

Tài liệu này bổ sung phân tích định lượng chi tiết về thời gian chạy, tăng tốc (speedup), hiệu suất song song, phân rã thời gian theo giai đoạn Spark, phân bổ thời gian di chuyển và dừng neo của tàu thật `MMSI 636092898`, cùng thời gian nạp và độ trễ truy vấn NoSQL. Phiên bản HTML độc lập gồm sáu biểu đồ SVG nội tuyến được lưu tại `docs/report/baltimore_ais_mar25_27_benchmark_ver3.html`.

## 1. Phân tích thời gian chạy, Speedup và hiệu suất song song

Ở tất cả các cấu hình, lượt làm nóng (`warmup`) chậm hơn trung vị các lượt đo chính thức khoảng 1 đến 1,6 giây do quá trình khởi tạo JVM và làm ấm bộ đệm HDFS. Trên tập mẫu 304 MB (25–27/03/2024) và tập 1 ngày (713 MB), tăng từ 1 lên 2 và 3 executor không giúp giảm thời gian chạy (speedup trên mẫu tháng 03 là 0,98x và 0,81x) vì chi phí khởi tạo container và đồng bộ shuffle vượt quá lợi ích song song. Khi dữ liệu tăng lên 2,14 GB (3 ngày tháng 01/2024), cấu hình 2 executor rút ngắn thời gian trung vị từ 34,038 giây xuống 27,964 giây (speedup 1,22x, hiệu suất 60,9%), trước khi tăng nhẹ lên 30,036 giây ở 3 executor do nghẽn băng thông đĩa của một DataNode duy nhất trên cùng máy chủ vật lý.

## 2. Phân rã thời gian theo giai đoạn và Timeline Executor

Từ Spark event log của mẫu tháng 03/2024, tổng thời gian các stage tăng từ 16.629 ms (1 executor) lên 17.224 ms (2 executor) và 22.839 ms (3 executor). Ở cấu hình 3 executor (`app-20261215030708-0040`), khâu đọc CSV, lọc và khử trùng lặp chiếm 10.481 ms (45,9% thời gian stage, ghi 6,17 MB shuffle tại Stage 3), khâu ghi Parquet chiếm 7.329 ms (32,1%) và khâu tính toán hành trình, sự kiện chiếm 5.029 ms (22,0%); khoảng 2,9 giây còn lại trong tổng 25,763 giây là chi phí điều phối DAG trên Driver.

## 3. Phân tích thời gian hành trình tàu MMSI 636092898

Trong 43,23 giờ theo dõi hợp lệ từ `2024-03-26 04:46:15` đến `2024-03-27 23:59:56` (chu kỳ phát tín hiệu trung vị 179 giây mỗi điểm), tàu `MMSI 636092898` dành 35,59 giờ ở trạng thái dừng hoặc neo đậu (82,3%) và 7,64 giờ di chuyển (17,7%). Theo vùng địa lý, tàu ở vùng ngoài khơi 40,06 giờ (92,7%), qua vùng tiếp cận Virginia 1,03 giờ (2,4%) và neo đậu trong vùng cảng Virginia 2,14 giờ (4,9%).

## 4. Phân tích thời gian chuẩn bị, nạp và độ trễ truy vấn NoSQL

Trên tập 7 ngày sau xử lý (285.540 điểm sạch, 1.677 sự kiện), thời gian chuẩn bị dữ liệu là 1,544 giây. MongoDB 7.0.37 nạp trong 6,153 giây (~46.680 bản ghi/giây nhờ ghi theo lô 5.000 tài liệu), nhanh hơn 23,7 lần so với Cassandra 4.1.12 (145,774 giây, ~1.970 bản ghi/giây do ghi đồng bộ từng dòng). Về truy vấn, MongoDB đạt trung vị Q1/Q2 là 1,94 ms và 0,49 ms (nhanh hơn mốc Spark Parquet 103 lần và 280 lần), còn Cassandra đạt 3,85 ms và 1,93 ms (nhanh hơn 52 lần và 71 lần).
