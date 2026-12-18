# baltimore-maritime-bigdata

**Đề tài:** Phân tích dữ liệu AIS và tối ưu thứ tự tàu hàng qua luồng tại cảng Baltimore.

## Cấu trúc dự án

- `configs/pipeline.json` — Cấu hình các tập dữ liệu (1, 3, 7, 31 ngày và mẫu tháng 03), HDFS, khung tọa độ Baltimore–Virginia, vùng geofence, tham số Spark, NoSQL và mô phỏng chuyển cảng.
- `docker/` — `docker-compose.yml`, `hadoop.env`, `Dockerfile.python` (HDFS 3.4.2, Spark 3.5.8, MongoDB 7.0.37, Cassandra 4.1.12, Python 3.11.15).
- `src/ingestion/upload_hdfs.py` — Giải nén `.csv.zst` tạm thời và nạp CSV theo ngày lên HDFS qua WebHDFS.
- `src/processing/ais_etl.py` — PySpark ETL làm sạch, lọc Baltimore–Virginia và `vessel_type` 70–79, tái tạo hành trình, sự kiện và ghi Parquet lên HDFS.
- `src/processing/duckdb_etl.py` & `compare_outputs.py` — Cùng quy tắc xử lý bằng DuckDB trên máy đơn và đối chiếu từng dòng với đầu ra Spark.
- `src/processing/filter_funnel.py` & `audit_vessels.py` — Đếm dòng bị loại ở từng bước lọc; tính lại hành trình của bốn tàu để kiểm chứng.
- `src/processing/build_run_index.py` — Dựng lại `data/simulation/runs/index.csv` từ các thư mục lượt đo.
- `src/processing/parse_spark_events.py` — Đọc Spark event log từ HDFS để lấy timeline task và thông số stage.
- `src/processing/export_raw_profile.py` — Đếm giá trị khuyết theo cột và trích điểm AIS gốc của các tàu đã kiểm chứng, phục vụ notebook 01.
- `src/processing/feed_gaps.py` — Tìm các khoảng trên 60 phút mà cả khu vực không có điểm AIS và đếm số hành trình bị cắt vì chúng.
- `src/modeling/query_workload.py` — Hai truy vấn dùng chung: chọn mẫu truy vấn, đo độ trễ và đối chiếu kết quả.
- `src/modeling/parquet_baseline.py` — Chạy hai truy vấn trên HDFS Parquet bằng một phiên Spark ấm.
- `src/modeling/nosql_benchmark.py` — Nạp dữ liệu vào MongoDB và Cassandra bằng ID ổn định, đo thời gian nạp, dung lượng, độ trễ trung vị và P95; đo cả DuckDB đọc thẳng Parquet.
- `src/simulation/diversion.py` — Mô phỏng quyết định chờ Baltimore hoặc chuyển Virginia với giao diện thuật toán tối ưu mở.
- `src/optimization/` — Bài toán trong `docs/optimization_model.md`: `model.py` (giải mã và chấm điểm nghiệm), `ga.py` (thuật toán di truyền), `run.py` (dựng bộ dữ liệu từ AIS, chạy nhiều seed, lưu kết quả), `exact.py` (nghiệm chính xác để đối chiếu), `sensitivity.py` (độ nhạy theo từng tham số). Báo cáo ở `docs/report/baltimore_ais_optimization_report_ver1.md`. Tham số ở `configs/optimization.json`.
- `src/visualization/server.py` & `static/index.html` — Dashboard FastAPI + Plotly.js (cổng 8000): chọn ngày và vùng, xem số tàu hàng theo giờ, giờ thiếu dữ liệu nguồn được tô nền và ghi rõ, bấm giờ ra danh sách tàu, bấm tàu ra hành trình và lần dừng. Tab Bản đồ luồng tàu phát lại vị trí tàu theo giờ, tô tuyến tàu hay đi và đếm lượt đi giữa các vùng (nền bản đồ cần Internet). Tab Thời gian xử lý hiện thời gian từng bước, tốc độ và RAM của Spark, DuckDB từ `data/simulation/runs/`; tab Tối ưu điều phối hiện kết quả GA từ `data/simulation/optimization/`. Đọc thẳng `data/interim/parquet_31d` bằng DuckDB.
- `src/visualization/plot_*.py` & `build_report.py` — Vẽ các biểu đồ trong `docs/figures/` và dựng báo cáo HTML từ Markdown.
- `scripts/` — Script PowerShell chạy các đợt đo: `run_spark_benchmark.ps1`, `run_duckdb_benchmark.ps1`, `run_spark_improvement.ps1`, `run_nosql_benchmark.ps1`.
- `docs/report/` — Báo cáo. Đọc `baltimore_ais_full_report_ver1` để xem toàn bộ công việc, kết quả và biểu đồ; các tệp `_ver2` trình bày riêng từng phần. Các tệp `_ver1` giữ lại để tra cứu, số liệu đã cũ.
- `notebooks/` — Ba notebook có output chạy sẵn, xem trực tiếp trên GitHub: `01_ais_data_and_quality.ipynb` (dữ liệu, lọc, kiểm chứng hành trình), `02_scaling_and_bottlenecks.ipynb` (Spark, tài nguyên, DuckDB), `03_ais_analysis_and_serving.ipynb` (tàu theo giờ, lần dừng, NoSQL và Parquet).
- `tests/` — `test_core_logic.py` và `test_optimization.py` (Python thuần, riêng test thuật toán di truyền cần NumPy), `test_spark_logic.py` (cần container Spark), `test_dashboard.py` (cần image `docker-app`).

## Yêu cầu môi trường

- Docker Desktop (hoặc Docker Engine) có Docker Compose v2. Cụm gồm HDFS, Spark (1 master, 3 worker, mỗi worker 2 nhân và 2 GB), MongoDB (giới hạn 2 GB) và Cassandra (giới hạn 2,5 GB), nên cần cấp cho Docker nhiều RAM. Mức tối thiểu chưa đo.
- Windows PowerShell để chạy các script `.ps1`. Trên Mac hoặc Linux, chạy trực tiếp các lệnh `docker compose` trong script.
- Dung lượng ổ đĩa trống: dữ liệu thô 31 ngày khoảng 6,3 GB, chưa tính HDFS và Parquet.

## Dữ liệu đầu vào

Thư mục `data/raw/` không được commit lên Git (xem `.gitignore`). Cần tự đặt các tệp AIS theo ngày với đúng tên `ais-YYYY-MM-DD.csv.zst` vào `data/raw/`:

- 7 ngày `ais-2024-01-01` đến `ais-2024-01-07` cho tập con `7d` (đủ để chạy toàn bộ các bước bên dưới).
- Tùy chọn: `ais-2024-01-08` đến `ais-2024-01-31` cho tập `31d`, và `ais-2024-03-25` đến `ais-2024-03-27` cho tập `mar_sample`.

Nguồn tải: dữ liệu AIS công khai theo ngày của NOAA, danh mục năm 2024 tại https://noaaocm.blob.core.windows.net/ais/csv2/csv2024/index.html. Mỗi tệp tải trực tiếp theo mẫu `https://noaaocm.blob.core.windows.net/ais/csv2/csv2024/ais-YYYY-MM-DD.csv.zst`. Đã đối chiếu tệp `ais-2024-01-01.csv.zst`: dung lượng trên máy chủ và trong `data/raw/` cùng là 196.492.824 byte.

Vai trò của từng tập dữ liệu:

- Tháng 01/2024 (`1d`, `3d`, `7d`, `31d`) dùng để đo khả năng xử lý.
- Mẫu 25 đến 27/03/2024 (`mar_sample`) dùng để minh họa hành trình quanh thời điểm cầu Francis Scott Key sập (26/03/2024). Ba ngày này không đủ để kết luận lưu lượng thay đổi trước và sau sự cố, vì chưa có các khoảng so sánh cùng phạm vi thu thập.

Sự kiện `stop` là lần dừng suy ra từ tốc độ AIS (SOG không quá 1 hải lý/giờ, kéo dài từ 15 phút), không phải neo đậu đã được xác nhận.

Kiểm tra chất lượng dữ liệu, kết quả ghi vào `data/simulation/quality/`:

```powershell
# Dung lượng, số dòng, sha256 và đối chiếu MD5 với NOAA
docker compose -f docker/docker-compose.yml --profile app run --rm --no-deps app python src/ingestion/build_manifest.py --check-remote
# Số dòng bị loại ở từng bước lọc
docker compose -f docker/docker-compose.yml --profile tools run --rm spark-submit /opt/spark/bin/spark-submit --master spark://spark-master:7077 src/processing/filter_funnel.py --subset 31d
# Tính lại hành trình của vài tàu từ dữ liệu thô và so với đầu ra Spark
docker compose -f docker/docker-compose.yml --profile tools run --rm spark-submit /opt/spark/bin/spark-submit --master spark://spark-master:7077 src/processing/audit_vessels.py --subset 31d --output-subdir 31d_e3
# Kiểm thử logic Spark
docker compose -f docker/docker-compose.yml --profile tools run --rm spark-submit /opt/spark/bin/spark-submit --master "local[2]" tests/test_spark_logic.py
```

## Chạy nhanh từ đầu (Windows PowerShell)

Chạy tại thư mục gốc của dự án.

```powershell
# 1. Khởi động HDFS + Spark
docker compose -f docker/docker-compose.yml --profile core up -d

# 2. Build image Python và nạp 7 ngày dữ liệu lên HDFS
docker compose -f docker/docker-compose.yml --profile app build app
docker compose -f docker/docker-compose.yml --profile app run --rm --no-deps app python src/ingestion/upload_hdfs.py --subset 7d

# 3. Chạy Spark ETL và benchmark 1, 2, 3 executor
.\scripts\run_spark_benchmark.ps1 -Subset 7d -MeasuredRuns 3
# Bước 4 cần đầu ra 31 ngày: nạp đủ 31 ngày lên HDFS (cần có sẵn 31 tệp trong data/raw/) rồi chạy bản cải tiến
docker compose -f docker/docker-compose.yml --profile app run --rm --no-deps app python src/ingestion/upload_hdfs.py --subset 31d
.\scripts\run_spark_improvement.ps1 -Subset "31d" -MeasuredRuns 3

# 4. Khởi động MongoDB, Cassandra và chạy benchmark NoSQL
docker compose -f docker/docker-compose.yml --profile nosql up -d
.\scripts\run_nosql_benchmark.ps1

# 5. Mở Dashboard
docker compose -f docker/docker-compose.yml --profile app up -d app
```

Địa chỉ giao diện:

- `http://localhost:8000` Dashboard
- `http://localhost:8080` Spark Master UI
- `http://localhost:18080` Spark History Server
- `http://localhost:9870` HDFS NameNode

Kiểm tra trạng thái và dừng cụm:

```powershell
docker ps -a --format "table {{.Names}}\t{{.Status}}"
docker compose -f docker/docker-compose.yml --profile core --profile nosql --profile app stop
```

Lệnh `stop` giữ nguyên volume. Không dùng `down -v` nếu muốn giữ dữ liệu HDFS, MongoDB và Cassandra.

## Chi tiết từng giai đoạn

### 1. Khởi động cụm HDFS + Spark
```powershell
docker compose -f docker/docker-compose.yml --profile core up -d
```

### 2. Build image Python và nạp dữ liệu AIS lên HDFS
```powershell
docker compose -f docker/docker-compose.yml --profile app build app
docker compose -f docker/docker-compose.yml --profile app run --rm --no-deps app python src/ingestion/upload_hdfs.py --subset 7d
```

### 3. Chạy thử Spark ETL và benchmark 1, 2, 3 executor
```powershell
.\scripts\run_spark_benchmark.ps1 -Subset 1d -MeasuredRuns 3
.\scripts\run_spark_benchmark.ps1 -Subset 3d -MeasuredRuns 3
.\scripts\run_spark_benchmark.ps1 -Subset 7d -MeasuredRuns 3
```
Script nhận `-Subset` là `1d`, `3d`, `7d`, `31d`, và cần nạp đúng tập con tương ứng lên HDFS ở bước 2 trước. Chạy nhiều tập một lần thì phải có dấu nháy: `-Subset "1d","3d","7d","31d"`. Nếu bị gián đoạn, thêm `-Resume` để bỏ qua các lượt đã xong. Script tự tắt MongoDB và Cassandra khi đo rồi bật lại. Log và số đo của từng lượt nằm ở `data/simulation/runs/<run_id>/`, bảng tổng hợp ở `data/simulation/runs/index.csv`.

Đối chứng máy đơn bằng DuckDB, cùng 6 nhân với Spark 3 executor. Cần có sẵn đầu ra `<tập>_e3` của Spark để đối chiếu, và khoảng 23 GB đĩa trống cho CSV giải nén trong volume `ais_duckdb_work`.

| Bên | Giới hạn RAM khi đo |
| :--- | :--- |
| DuckDB | Container giới hạn 4,5 GiB (`--memory 4608m`, không thêm swap); trong đó DuckDB đặt `memory_limit=3GB` |
| Spark | 3 executor, mỗi executor 1.536 MiB bộ nhớ heap (`executor_memory` trong `configs/pipeline.json`), tổng 4,5 GiB. Driver và HDFS nằm ngoài mức này |

```powershell
.\scripts\run_duckdb_benchmark.ps1 -Subset "1d","3d","7d","31d" -MeasuredRuns 3
python src/visualization/plot_engines.py
```
Biểu đồ so sánh nằm ở `docs/figures/duckdb_vs_spark_ver1.html`.

So sánh Spark trước và sau cải tiến (bỏ lượt quét CSV chỉ để đếm dòng, ghi mỗi ngày một tệp Parquet):
```powershell
.\scripts\run_spark_improvement.ps1 -Subset "7d","31d" -MeasuredRuns 3
python -m src.visualization.plot_improvement
```
Biểu đồ nằm ở `docs/figures/spark_improvement_ver1.html`. Chạy riêng bản cải tiến bằng `ais_etl.py --variant compact`.

### 4. Khởi động MongoDB & Cassandra và chạy benchmark NoSQL
```powershell
docker compose -f docker/docker-compose.yml --profile nosql up -d
.\scripts\run_nosql_benchmark.ps1
python -m src.visualization.plot_nosql
```
Script cần đầu ra `/ais/processed/31d_e3_compact` trên HDFS, do `run_spark_improvement.ps1 -Subset "31d"` tạo ra. Dữ liệu được nạp vào cơ sở dữ liệu riêng `ais_bench`, bị xóa và tạo lại ở mỗi lượt. Kết quả từng lượt nằm ở `data/simulation/runs/31d_nosql_*`, biểu đồ ở `docs/figures/nosql_vs_parquet_ver1.html`.

### 5. Mở Dashboard
```powershell
docker compose -f docker/docker-compose.yml --profile app up -d app
```

### Ma trận benchmark và cấu trúc `runs/`

Toàn bộ số đo trong báo cáo đến từ bốn lệnh dưới đây, chạy lần lượt, không chạy cùng lúc với việc nặng khác. Cần nạp sẵn tập 31 ngày lên HDFS (`upload_hdfs.py --subset 31d`).
```powershell
.\scripts\run_spark_benchmark.ps1 -Subset "1d","3d","7d","31d" -MeasuredRuns 3
.\scripts\run_duckdb_benchmark.ps1 -Subset "1d","3d","7d","31d" -MeasuredRuns 3
.\scripts\run_spark_improvement.ps1 -Subset "7d","31d" -MeasuredRuns 3
.\scripts\run_nosql_benchmark.ps1 -MeasuredRuns 3
```
Script dừng lại nếu thư mục của lượt đo đã tồn tại. Thêm `-Resume` để bỏ qua các lượt đã xong, hoặc `-Tag <tên>` để đo một bộ mới mà không đụng bộ cũ.

Mỗi lượt là một thư mục `data/simulation/runs/<run_id>/`, ví dụ `31d_e3_r1`, `31d_duckdb_csv_r1`, `31d_e3_compact_r1`, `31d_nosql_mongodb_r1`. Lượt làm nóng có hậu tố `_warmup` và không tính vào kết quả.

| Tệp | Nội dung |
| :--- | :--- |
| `meta.json` | Cấu hình, phiên bản git, image, tài nguyên máy ảo, lệnh đã chạy, thời điểm, mã thoát |
| `metrics.json` | Thời gian tổng và từng bước, số dòng; với NoSQL là thời gian nạp, dung lượng, độ trễ từng truy vấn |
| `output_check.json` | Mã tổng kiểm hoặc kết quả đối chiếu đầu ra (Spark và DuckDB) |
| `eventlog.json` | Stage và task rút từ Spark event log (chỉ Spark ETL) |
| `resources.csv`, `vm.csv` | Tài nguyên từng container và bộ đếm CPU, đĩa, swap của máy ảo, khoảng 2 giây một mẫu |
| `stdout.log` | Log của lượt chạy |

`index.csv` tổng hợp mọi lượt, tạo lại bằng `python src/processing/build_run_index.py`. Ô trống nghĩa là chưa đo, không phải bằng 0.

### Tối ưu điều phối tàu bằng thuật toán di truyền

Bộ dữ liệu lấy từ `data/interim/mar_sample_parquet` tại 05:29 UTC ngày 26/03/2024, gồm các tàu đang chờ hoặc đang chạy về Baltimore. Kết quả ghi vào `data/simulation/optimization/<run_id>/`, không ghi đè lượt cũ:
```powershell
docker run --rm -v "${PWD}:/workspace" -w /workspace docker-app python -m src.optimization.run --run-id <tên lượt> --seeds 10
```
Thêm `--no-baseline-start` để khởi tạo hoàn toàn ngẫu nhiên, hoặc `--instance <đường dẫn instance.json>` để chạy lại đúng bộ tàu và kịch bản đã lưu mà không cần đọc AIS. Khi dùng `--instance`, phần `scenario` trong `configs/optimization.json` bị bỏ qua.

| Tệp | Nội dung |
| :--- | :--- |
| `meta.json` | Tham số thuật toán, thời điểm, phiên bản git, mã băm của mã nguồn, phiên bản Python và NumPy |
| `instance.json` | Kịch bản, tham số từng tàu và giá trị AIS gốc dùng để tính |
| `metrics.json` | Nghiệm tốt nhất, ba phương án cơ sở, mức giảm, thống kê qua các seed |
| `runs.csv`, `solutions.json` | Chỉ số và nghiệm đầy đủ của từng seed |
| `schedule.csv` | Lịch từng tàu theo từng phương án: quyết định, thứ tự, giờ vào luồng, giờ giao, số giờ trễ |
| `convergence.csv`, `convergence.html` | Quá trình hội tụ theo từng thế hệ |

Độ nhạy và biểu đồ của báo cáo:
```powershell
docker run --rm -v "${PWD}:/workspace" -w /workspace docker-app python -m src.optimization.sensitivity --instance data/simulation/optimization/bridge_20240326_ga_r1/instance.json --run-id <tên lượt>
docker run --rm -v "${PWD}:/workspace" -w /workspace docker-app python -m src.visualization.plot_optimization
```

Năng lực luồng, giờ mở luồng, thời gian qua luồng, thời gian làm hàng và hạn giao là tham số giả định, nên kết quả chỉ dùng để so các phương án trong cùng kịch bản.

### 6. Chạy lại notebook
Mỗi notebook có ô cấu hình ở đầu trang. Notebook chỉ đọc kết quả đã lưu, không chạy lại Spark hay cơ sở dữ liệu:
```powershell
docker run --rm -v "${PWD}:/workspace" docker-app sh -c "pip install -q -r notebooks/requirements.txt && cd notebooks && jupyter nbconvert --to notebook --execute --inplace 0*.ipynb"
```

### 7. Dựng lại báo cáo HTML
Sửa tệp Markdown trong `docs/report/` (các tệp `_ver2`, `baltimore_ais_full_report_ver1.md` và `baltimore_ais_optimization_report_ver1.md`) rồi chạy lệnh thứ hai. Lệnh đầu vẽ lại biểu đồ của báo cáo tổng hợp, chỉ cần khi số liệu thay đổi. HTML mở được khi không có mạng:
```powershell
docker run --rm -v "${PWD}:/workspace" docker-app python -m src.visualization.plot_report
python -m src.visualization.build_report
```

### Kiểm thử logic thuần Python
Test dùng `unittest` và chỉ cần thư viện chuẩn của Python. Chạy trên máy host (Python 3.11 trở lên), không qua container vì container `app` không mount thư mục `tests/`:
```powershell
python -m unittest discover -s tests -t .
```

## Lỗi thường gặp

- `FileNotFoundError: Missing raw AIS file`: thiếu tệp trong `data/raw/`, xem mục Dữ liệu đầu vào.
- `ais_spark_history` thoát ngay với lỗi kết nối socket: nó khởi động trước khi NameNode sẵn sàng. Chờ vài chục giây rồi chạy `docker start ais_spark_history`.
- Cổng 9870, 9000, 8080, 7077, 8000, 27017, 9042 đã bị chương trình khác dùng: tắt chương trình đó hoặc đổi cổng trong `docker/docker-compose.yml`.
