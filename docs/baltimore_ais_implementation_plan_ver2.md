# Kế hoạch triển khai hệ thống phân tích dữ liệu AIS, benchmark Spark, so sánh NoSQL và dashboard điều phối cảng Baltimore

Tài liệu này là kế hoạch thực hiện chi tiết cho đồ án môn Dữ liệu lớn từ dữ liệu AIS gốc đến dashboard tương tác. Mọi thông số về phần cứng máy chủ, các Docker image đã tải và dữ liệu mẫu trong `data/raw` đều được kiểm tra trực tiếp trên workspace; toàn bộ số liệu thực nghiệm chưa chạy được ghi rõ ở trạng thái chưa đo. Phiên bản 2 thay Streamlit bằng FastAPI và Plotly.js cho phần dashboard; các phần khác giữ nguyên nội dung của phiên bản 1.

## 1. Mục tiêu và bốn câu hỏi thực nghiệm

Mục tiêu của đề tài là xây dựng một quy trình hoàn chỉnh, có khả năng tái lập từ tệp AIS nén gốc đến lưu trữ phân tán trên HDFS, xử lý song song bằng Apache Spark, đánh giá hiệu năng theo số lượng executor, so sánh truy vấn giữa Apache Parquet, MongoDB và Cassandra, và trực quan hóa trên dashboard viết bằng FastAPI và Plotly.js. Thứ tự ưu tiên triển khai đặt trọng tâm vào việc hoàn thành trước cụm HDFS, luồng xử lý Spark, bộ benchmark và dashboard hiệu năng; ví dụ minh họa quyết định chuyển cảng Baltimore sang Virginia được tích hợp ngay sau khi các thành phần nền tảng vận hành ổn định.

Bốn câu hỏi thực nghiệm mà hệ thống cần trả lời bằng số liệu đo được gồm: thứ nhất, Apache Spark biến đổi các điểm AIS rời rạc thành hành trình và sự kiện tàu như thế nào; thứ hai, trên cùng một khối lượng dữ liệu, cấu hình 1, 2 và 3 executor xử lý mất bao lâu, giai đoạn nào tốn thời gian nhất và nguyên nhân; thứ ba, MongoDB và Cassandra khác nhau như thế nào khi nạp cùng tập dữ liệu và phục vụ cùng bộ truy vấn; thứ tư, kết quả xử lý AIS có thể dùng như thế nào để minh họa quyết định chờ tại Baltimore hoặc chuyển sang cảng thay thế tại Virginia.

## 2. Hiện trạng workspace và ràng buộc phần cứng thực tế

Qua kiểm tra trực tiếp môi trường tại thời điểm lập kế hoạch, toàn bộ dự án đang nằm trên một máy chủ vật lý chạy Windows với bộ vi xử lý `12th Gen Intel(R) Core(TM) i5-12450H` (8 nhân vật lý, 12 luồng xử lý) và dung lượng bộ nhớ RAM 15,73 GB. Trong thư mục dự án, các thư mục `configs`, `docker`, `scripts` và `src` (`ingestion`, `processing`, `modeling`, `simulation`, `visualization`) mới dừng ở mức khung rỗng, chưa có tệp `AGENTS.md`.

Về dữ liệu đầu vào, thư mục `data/raw` đã có sẵn bảy tệp dữ liệu AIS nén theo ngày từ `ais-2024-01-01.csv.zst` đến `ais-2024-01-07.csv.zst`, đủ phục vụ cả kịch bản benchmark một ngày và ba ngày mà không cần tải thêm. Hai tệp đầu tiên đã được kiểm tra trực tiếp trước đó với 7.293.408 bản ghi ở ngày 01 và 7.292.731 bản ghi ở ngày 02, gồm 17 cột chữ thường (`mmsi`, `base_date_time`, `longitude`, `latitude`, `sog`, `cog`, `heading`, `vessel_name`, `imo`, `call_sign`, `vessel_type`, `status`, `length`, `width`, `draft`, `cargo`, `transceiver`). Toàn bộ năm Docker image theo cấu hình chốt cũng đã được tải sẵn về máy cục bộ.

Do toàn bộ cụm phân tán chạy trên một máy vật lý có 15,73 GB RAM, kế hoạch phân bổ tài nguyên cần tách biệt theo từng giai đoạn bằng Docker Compose profiles. Khi chạy benchmark mở rộng 1, 2 và 3 executor của Apache Spark, các dịch vụ NoSQL (MongoDB và Cassandra) sẽ tạm dừng để dành bộ nhớ cho HDFS và Spark. Mỗi executor được cố định cấu hình 2 nhân xử lý và khoảng 1,5 GB đến 2 GB RAM nhằm bảo đảm cấu hình 3 executor không gây tràn bộ nhớ hoặc đẩy dữ liệu ra bộ nhớ ảo trên đĩa.

## 3. Kiến trúc hạ tầng Docker Compose và bảng thành phần

Hạ tầng được tổ chức trong `docker/docker-compose.yml` sử dụng đúng năm image đã chốt, kết nối qua một mạng nội bộ chung và gắn volume bền vững cho dữ liệu HDFS, event log của Spark, cơ sở dữ liệu NoSQL và kết quả benchmark. Số lượng executor thực tế tham gia từng lần chạy sẽ được xác nhận trực tiếp từ giao diện Spark UI và tệp event log lưu trên HDFS.

| Thành phần | Image Docker sử dụng | Vai trò và ghi chú cấu hình | Trạng thái hiện tại |
| :--- | :--- | :--- | :--- |
| HDFS NameNode và DataNode | `apache/hadoop:3.4.2` | Lưu trữ tệp AIS gốc, các bảng Parquet đầu ra và thư mục `/spark-events` | Image đã tải sẵn (3,51 GB) |
| Spark Master, 3 Spark Worker, Spark History Server và `spark-submit` | `apache/spark:3.5.8-scala2.12-java17-python3-ubuntu` | Dùng chung một image cho toàn bộ cụm Spark; điều chỉnh số executor (1, 2, 3) qua tham số `spark-submit` | Image đã tải sẵn (1,85 GB) |
| MongoDB | `mongo:7.0.37` | Lưu điểm AIS sạch và sự kiện hành trình để benchmark truy vấn tài liệu | Image đã tải sẵn (1,19 GB) |
| Cassandra | `cassandra:4.1.12` | Nạp cùng tập điểm AIS và sự kiện để đối chiếu với MongoDB | Image đã tải sẵn (504 MB) |
| Python ứng dụng và dashboard | `python:3.11.15-slim-bookworm` | Cài sẵn `pyarrow==20.0.0`, `pymongo==4.13.2`, `cassandra-driver==3.29.2`, `pandas==2.2.3`, `fastapi==0.115.12`, `uvicorn==0.34.0`, `plotly==6.1.2`, `zstandard==0.23.0` | Image đã tải sẵn (198 MB) |

## 4. Quy trình xử lý dữ liệu AIS và kiểm chứng hành trình thật

Quy trình xử lý dữ liệu AIS được cấu hình tập trung tại `configs/pipeline.yaml` (chứa khung tọa độ bao phủ khu vực Baltimore đến Virginia, quy tắc lọc `vessel_type` từ 70 đến 79, ngưỡng tốc độ dừng, ngưỡng thời gian mất tín hiệu để tách đoạn hành trình và tọa độ đa giác các vùng địa lý). Mã nguồn được chia thành hai phần: `src/ingestion` phụ trách giải nén `.csv.zst` và đưa tệp CSV theo ngày lên HDFS, còn `src/processing` thực hiện toàn bộ logic PySpark.

Khi chạy trên Apache Spark, hệ thống đọc tệp CSV từ HDFS với lược đồ 17 cột khai báo tường minh để tránh tốn thời gian suy diễn kiểu dữ liệu. Dữ liệu sau đó được chuẩn hóa thời gian sang chuẩn UTC, loại bỏ các bản ghi trùng lặp theo cặp `(mmsi, base_date_time)` và loại bỏ tọa độ sai lệch ngoài phạm vi hợp lệ. Tiếp theo, hệ thống áp dụng bộ lọc không gian theo khung tọa độ Baltimore–Virginia và lọc nhóm tàu hàng có mã `vessel_type` từ 70 đến 79.

Để biến các điểm rời rạc thành hành trình, Spark gom nhóm dữ liệu theo `mmsi`, sắp xếp theo thời gian liên tục qua nhiều ngày và tính khoảng thời gian gián đoạn giữa hai tín hiệu liên tiếp; khi khoảng trống vượt ngưỡng cấu hình, hệ thống tách thành đoạn hành trình mới. Cuối cùng, dựa trên vùng địa lý và tốc độ `sog`, hệ thống nhận diện thời điểm tàu đi vào vùng, dừng neo và rời vùng. Những hành trình bị cắt ngang hoặc thiếu dữ liệu để xác định vùng tiếp theo được gán nhãn trạng thái `chua_xac_dinh`. Kết quả được ghi thành ba bảng Apache Parquet trên HDFS gồm bảng điểm AIS sạch, bảng hành trình và bảng sự kiện. Sau khi chạy thành công dữ liệu một ngày đầu tiên, nhóm sẽ chọn ít nhất một hành trình tàu thật để đối chiếu trực tiếp giữa các điểm AIS gốc, đường đi trên bản đồ và danh sách sự kiện do Spark trích xuất.

## 5. Kế hoạch benchmark Apache Spark với 1, 2 và 3 executor

Thử nghiệm benchmark Spark được thực hiện trên cùng một mã nguồn ETL, cùng tập tệp đầu vào (bắt đầu với dữ liệu một ngày, sau đó mở rộng sang dữ liệu ba ngày) và cùng cấu hình phân vùng dữ liệu cho cả ba mức 1, 2 và 3 executor. Tài nguyên cấp cho mỗi executor được giữ cố định xuyên suốt các lần chạy, đồng thời ghi nhận rõ tổng số nhân xử lý, tổng RAM cấp phát và số máy vật lý (1 máy).

Thời gian thực thi được đo chặt chẽ từ thời điểm Spark bắt đầu đọc tệp CSV trên HDFS cho đến khi ghi xong toàn bộ các bảng Parquet đầu ra. Mỗi cấu hình executor thực hiện một lượt chạy làm nóng riêng không tính vào kết quả, sau đó chạy lặp lại (dự kiến 3 lượt đo) để lấy giá trị trung vị. Nhật ký mỗi lượt chạy được lưu theo mã `run_id` vào tệp kết quả riêng, bao gồm cấu hình tài nguyên, số dòng đầu vào, số dòng đầu ra, thời gian hoàn thành, tốc độ xử lý (dòng mỗi giây), số task trên từng executor, thời gian thực thi và lượng dữ liệu shuffle theo từng stage, kèm đường dẫn event log trên HDFS để kiểm tra lại trên Spark History Server. Đầu ra của cả ba cấu hình 1, 2 và 3 executor được kiểm tra đối chiếu để bảo đảm tính tương đương. Hiện tại, toàn bộ các chỉ số đo hiệu năng Spark đều ở trạng thái chưa đo.

## 6. Kế hoạch lưu trữ nhật ký và so sánh Parquet, MongoDB, Cassandra

Hệ thống phân tách rõ hai loại dữ liệu phục vụ hai mục đích khác nhau: dữ liệu điểm AIS sạch và sự kiện hành trình được dùng để so sánh các hệ quản trị cơ sở dữ liệu, trong khi Spark event log trên HDFS được dùng để dựng biểu đồ timeline task theo từng executor và phân tích điểm nghẽn theo stage.

Để bảo đảm công bằng, cùng một bộ dữ liệu Parquet được xuất từ HDFS sang vùng lưu trữ trung gian, sau đó dùng Python nạp vào MongoDB và Cassandra với mã định danh ổn định (deterministic ID) nhằm cho phép chạy lại phép nạp nhiều lần mà vẫn kiểm soát chính xác số bản ghi, tránh trùng lặp. Trước khi so sánh hai cơ sở dữ liệu NoSQL, hệ thống sử dụng chính tập Parquet truy vấn qua một phiên Spark đang chạy sẵn làm mốc chuẩn (baseline). Toàn bộ quy trình tách riêng ba loại thời gian gồm thời gian chuẩn bị dữ liệu, thời gian nạp vào cơ sở dữ liệu và thời gian thực thi truy vấn.

| Hệ thống lưu trữ | Thiết kế bảng và chỉ mục phục vụ hai truy vấn | Chỉ số cần đo (trạng thái hiện tại: chưa đo) |
| :--- | :--- | :--- |
| Apache Parquet (qua Spark session) | Lưu phân vùng theo ngày trên HDFS làm mốc đối chiếu chuẩn | Thời gian truy vấn trung vị và P95 trên cùng tập yêu cầu |
| MongoDB 7.0.37 | Chỉ mục ghép `(mmsi, event_date, base_date_time)` cho truy vấn hành trình theo tàu; chỉ mục ghép `(zone_id, event_date, event_time)` cho truy vấn sự kiện theo vùng | Thời gian chuẩn bị, thời gian nạp, dung lượng lưu trữ, độ trễ trung vị và P95 |
| Cassandra 4.1.12 | Bảng `ais_points_by_mmsi_day` với khóa `PRIMARY KEY ((mmsi, event_date), base_date_time, point_id)` và bảng `events_by_zone_day` với khóa `PRIMARY KEY ((zone_id, event_date), event_time, event_id)` | Thời gian chuẩn bị, thời gian nạp, dung lượng lưu trữ, độ trễ trung vị và P95 |

Hai truy vấn chuẩn được chạy trên cùng một tập tham số đầu vào và kiểm tra tính tương đương của kết quả trả về giữa ba hệ thống: truy vấn thứ nhất là mở hành trình của một mã tàu `mmsi` trong một ngày và trả về danh sách điểm theo thứ tự thời gian; truy vấn thứ hai là liệt kê các sự kiện của một vùng địa lý trong một ngày.

## 7. Thiết kế dashboard FastAPI và ví dụ điều phối chuyển cảng Baltimore–Virginia

Dashboard gồm phần máy chủ viết bằng FastAPI 0.115.12, chạy trên Uvicorn 0.34.0 và trả dữ liệu qua các đường dẫn `/api`, cùng một trang HTML vẽ biểu đồ bằng Plotly.js 2.35.2. Dashboard chạy ở địa chỉ `http://localhost:8000` và được tổ chức thành bốn màn hình chính tương ứng với bốn câu hỏi thực nghiệm của đồ án. Màn hình thứ nhất hiển thị bản đồ hành trình AIS, các điểm dừng neo và bảng nhật ký sự kiện của từng tàu, phục vụ đối chiếu trực quan kết quả xử lý của Spark. Màn hình thứ hai trực quan hóa hiệu năng cụm Spark gồm biểu đồ timeline task theo từng executor, biểu đồ so sánh thời gian chạy của 1, 2 và 3 executor, cùng biểu đồ thời gian và lượng shuffle theo từng stage. Màn hình thứ ba đặt cạnh nhau các chỉ số thời gian nạp, dung lượng chiếm dụng, độ trễ trung vị và P95 giữa Parquet, MongoDB và Cassandra trên cùng hai truy vấn.

Màn hình thứ tư trình bày kịch bản ứng dụng điều phối chuyển cảng với hai phương án là chờ tại cảng Baltimore hoặc chuyển hướng sang cảng Virginia. Trong kịch bản này, mỗi tàu chỉ nhận một phương án duy nhất; các tàu được chọn chuyển hướng phải đáp ứng điều kiện phù hợp và tổng số tàu chuyển phải nằm trong giới hạn năng lực tiếp nhận giả định của cảng Virginia. Hệ thống so sánh kết quả tại cùng điểm nhận hàng dựa trên hai chỉ số là số lô hàng giao trễ và tổng số giờ vượt hạn, đồng thời gắn nhãn rõ ràng các tham số mô phỏng giả định và giữ thiết kế mở để có thể thay thế hoặc thử nghiệm nhiều thuật toán tối ưu khác nhau.

## 8. Lộ trình triển khai theo từng giai đoạn và điểm còn mở

Quá trình triển khai được chia thành sáu bước tuần tự, sau mỗi bước đều có kiểm tra xác nhận trước khi chuyển tiếp và cập nhật lệnh tái lập vào `README.md`.

| Giai đoạn | Nội dung công việc chính | Tiêu chí hoàn thành | Trạng thái |
| :--- | :--- | :--- | :--- |
| Giai đoạn 0: Hạ tầng Docker | Viết `docker-compose.yml` cho HDFS, Spark (1 Master, 3 Worker, History Server), MongoDB, Cassandra và Python | HDFS đọc ghi được, Spark UI và History Server truy cập được | Kế hoạch |
| Giai đoạn 1: Luồng AIS thật 1 ngày | Viết `src/ingestion` và `src/processing`, chạy ETL 1 ngày lên HDFS Parquet | Đọc được Parquet đầu ra và kiểm chứng khớp 1 hành trình tàu thật | Kế hoạch |
| Giai đoạn 2: Benchmark Spark | Chạy đo 1, 2, 3 executor trên dữ liệu 1 ngày và 3 ngày (1 lượt làm nóng + các lượt đo) | Lưu đủ nhật ký `run_id`, event log HDFS và kiểm tra đầu ra tương đương | Kế hoạch |
| Giai đoạn 3: So sánh NoSQL | Thiết kế schema/index, nạp MongoDB và Cassandra bằng ID ổn định, chạy 2 truy vấn | Có đủ số liệu thời gian nạp, dung lượng, trung vị, P95 và mốc Parquet | Kế hoạch |
| Giai đoạn 4: Dashboard hiệu năng | Xây dựng 3 màn hình đầu của dashboard FastAPI (hành trình, Spark timeline, NoSQL) | Hiển thị đầy đủ biểu đồ từ số liệu thực nghiệm đã lưu | Kế hoạch |
| Giai đoạn 5: Ví dụ chuyển cảng | Tích hợp màn hình thứ tư về kịch bản chờ Baltimore hoặc chuyển Virginia và hoàn thiện `README.md` | So sánh được số lô trễ và giờ vượt hạn; đầy đủ lệnh tái lập | Kế hoạch |

Một số điểm cần lưu ý trước khi bắt đầu gồm việc kiểm tra giới hạn bộ nhớ cấp cho Docker Desktop / WSL2 trên Windows để bảo đảm chạy ổn định cấu hình 3 executor, chốt tọa độ đa giác chính xác cho vùng luồng Baltimore và cảng Virginia trong `configs/pipeline.yaml`, và xác nhận có cần bổ sung tệp `AGENTS.md` cho nhóm phát triển hay không.
