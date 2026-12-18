# Báo cáo kết quả chạy thử nghiệm hệ thống phân tích dữ liệu AIS cảng Baltimore

Tài liệu này ghi nhận toàn bộ kết quả thực nghiệm đã chạy và đo đạc trực tiếp trên cụm Docker tại một máy chủ vật lý (`12th Gen Intel(R) Core(TM) i5-12450H`, 8 nhân vật lý, 12 luồng, 15,73 GB RAM) với bộ dữ liệu AIS 7 ngày từ `2024-01-01` đến `2024-01-07`.

## 1. Kết quả nạp dữ liệu lên HDFS và xử lý Apache Spark

Toàn bộ bảy tệp `.csv.zst` trong `data/raw` đã được giải nén tạm thời và nạp thành công lên HDFS tại `/ais/raw/date=<ngày>/` với tổng dung lượng CSV giải nén khoảng 4,99 GB. Trên cụm Spark Standalone gồm 1 Master, 3 Worker (mỗi Worker 2 nhân, 2 GB RAM) và History Server, đầu ra của các cấu hình 1, 2 và 3 executor đều khớp nhau hoàn toàn về số dòng sạch, số hành trình và số sự kiện.

| Tập dữ liệu | Cấu hình executor | Số dòng vào | Số dòng sạch | Số hành trình | Số sự kiện | Thời gian trung vị (giây) | Tốc độ (dòng/giây) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| 1 ngày (`2024-01-01`) | 1 executor (2 nhân) | 7.293.408 | 36.961 | 75 | 256 | 19,969 | 365.242,34 |
| 1 ngày (`2024-01-01`) | 2 executor (4 nhân) | 7.293.408 | 36.961 | 75 | 256 | 21,502 | 339.192,10 |
| 1 ngày (`2024-01-01`) | 3 executor (6 nhân) | 7.293.408 | 36.961 | 75 | 256 | 23,307 | 312.930,67 |
| 3 ngày (`01` đến `03/01`) | 1 executor (2 nhân) | 21.873.664 | 122.160 | 100 | 691 | 34,038 | 642.632,67 |
| 3 ngày (`01` đến `03/01`) | 2 executor (4 nhân) | 21.873.664 | 122.160 | 100 | 691 | 27,964 | 782.221,00 |
| 3 ngày (`01` đến `03/01`) | 3 executor (6 nhân) | 21.873.664 | 122.160 | 100 | 691 | 30,036 | 728.254,30 |
| 7 ngày (`01` đến `07/01`) | 3 executor (6 nhân) | 50.873.091 | 285.540 | 148 | 1.677 | 56,084 (1 lượt đo) | 907.082,60 |

Trên tập dữ liệu nhỏ 1 ngày, cấu hình 1 executor cho thời gian trung vị nhanh nhất vì chi phí khởi tạo và điều phối shuffle giữa nhiều executor vượt quá phần lợi ích song song. Khi tăng lên 3 ngày (21,87 triệu dòng), cấu hình 2 executor rút ngắn thời gian từ 34,038 giây xuống 27,964 giây. Với trọn bộ 7 ngày (50,87 triệu dòng), cấu hình 3 executor hoàn thành trong 56,084 giây.

Đối chiếu một hành trình tàu thật với mã `mmsi` là `246519000` qua `src/processing/audit_trajectory.py` ghi nhận 716 điểm AIS gốc trong ngày đầu tiên, 1.891 điểm sạch trong 7 ngày và 45 sự kiện được Spark trích xuất vào tệp `data/simulation/trajectory_audit.json`.

## 2. Kết quả so sánh Apache Parquet, MongoDB và Cassandra

Cùng bộ dữ liệu 7 ngày sau xử lý gồm 285.540 điểm AIS sạch và 1.677 sự kiện đã được dùng để đối chiếu truy vấn giữa mốc chuẩn Apache Parquet (qua một phiên Spark ấm), MongoDB 7.0.37 và Cassandra 4.1.12. Thời gian chuẩn bị dữ liệu từ Parquet là 1,544 giây. Kết quả đếm số bản ghi trả về của cả hai truy vấn Q1 (lấy hành trình một `mmsi` trong một ngày) và Q2 (lấy sự kiện một vùng trong một ngày) khớp 100% giữa các hệ thống.

| Hệ thống lưu trữ | Thời gian nạp (giây) | Dung lượng lưu trữ | Q1 trung vị (ms) | Q1 P95 (ms) | Q2 trung vị (ms) | Q2 P95 (ms) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| Apache Parquet (Spark ấm) | Mốc đọc HDFS | Dữ liệu HDFS | 200,10 | 241,76 | 137,27 | 173,30 |
| MongoDB 7.0.37 | 6,153 | 19,11 MB | 1,94 | 3,33 | 0,49 | 0,97 |
| Cassandra 4.1.12 | 145,774 | 12.274.879 byte (`ais_points_by_mmsi_day`) | 3,85 | 6,46 | 1,93 | 2,82 |

## 3. Dịch vụ đang chạy và lệnh tái lập

Dashboard Streamlit đã khởi động thành công và trả về trạng thái `ok` tại địa chỉ `http://localhost:8501`, cùng các giao diện giám sát gồm Spark Master UI (`http://localhost:8080`), Spark History Server (`http://localhost:18080`) và HDFS NameNode (`http://localhost:9870`). Toàn bộ lệnh tái lập từng giai đoạn đã được ghi đầy đủ trong `README.md`.
