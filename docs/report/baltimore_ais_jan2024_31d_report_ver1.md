# Báo cáo thực nghiệm trọn bộ 31 ngày tháng 01/2024 (so sánh 1, 2 và 3 executor)

Tài liệu này cập nhật đầy đủ kết quả đo thực tế cho cả ba cấu hình 1, 2 và 3 executor (mỗi cấu hình gồm 1 lượt làm nóng riêng và 1 lượt đo chính thức) trên trọn bộ 31 ngày dữ liệu AIS tháng 01 năm 2024 (`2024-01-01` đến `2024-01-31`, tổng 221.847.844 bản ghi đầu vào). Phiên bản HTML độc lập gồm năm biểu đồ SVG nội tuyến được lưu tại `docs/report/baltimore_ais_jan2024_31d_report_ver2.html`.

## 1. Kết quả so sánh 1, 2 và 3 executor trên 31 ngày

Đầu ra của cả ba cấu hình khớp nhau hoàn toàn với 1.291.343 điểm AIS sạch, 854 đoạn hành trình và 8.752 sự kiện. Tăng từ 1 lên 2 executor giúp giảm mạnh thời gian chạy từ 240,688 giây xuống 164,745 giây (speedup 1,46x, hiệu suất song song 73,0%); tăng tiếp lên 3 executor giảm thêm xuống 159,906 giây (speedup 1,51x, giảm 33,6% thời gian so với 1 executor).

| Cấu hình | Executor thực tế | Làm nóng (s) | Đo chính thức (s) | Tốc độ (dòng/s) | Speedup | Hiệu suất |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| 1 executor (2 nhân) | 1 | 287,460 | 240,688 | 921.722,16 | 1,00x | 100,0% |
| 2 executor (4 nhân) | 2 | 174,572 | 164,745 | 1.346.610,78 | 1,46x | 73,0% |
| 3 executor (6 nhân) | 3 | 182,316 | 159,906 | 1.387.367,55 | 1,51x | 50,2% |

## 2. Phân rã thời gian từ Spark Event Log và so sánh NoSQL

Khi tăng từ 1 lên 2 executor, thời gian đọc CSV + lọc + khử trùng giảm từ 153.545 ms xuống 105.015 ms và ghi Parquet giảm từ 75.967 ms xuống 48.499 ms. Ở mức 3 executor, ghi Parquet tiếp tục giảm xuống 31.589 ms nhưng đọc CSV nhích lên 112.473 ms do tranh chấp I/O của một DataNode HDFS duy nhất và tràn luồng sang nhân E-core.

Trên tập kết quả 31 ngày (1.291.343 điểm sạch, 8.752 sự kiện), Apache Parquet qua Spark ấm đạt trung vị Q1/Q2 là 274,59 ms và 240,17 ms; MongoDB 7.0.37 nạp trong 39,427 giây (163,49 MB), đạt trung vị Q1/Q2 là 2,55 ms và 0,65 ms; Cassandra 4.1.12 nạp trong 189,925 giây (78.962.626 byte live), đạt trung vị Q1/Q2 là 4,31 ms và 2,53 ms.
