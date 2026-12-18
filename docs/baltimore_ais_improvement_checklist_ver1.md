# Danh sách việc cải thiện dự án AIS Baltimore (ver1)

Tệp này theo dõi tiến độ. Mỗi việc xong thì đổi `[ ]` thành `[x]`. Một giai đoạn chỉ coi là xong khi mọi việc trong đó đã tích và mục "Điều kiện xong" được đáp ứng. Số liệu chưa đo giữ nguyên là `chưa đo`.

## Tiến độ tổng

- [x] Giai đoạn 0: Lưu đầy đủ log và kết quả
- [x] Giai đoạn 1: Chất lượng dữ liệu và logic
- [x] Giai đoạn 2: Benchmark chặt hơn và đo tài nguyên
- [x] Giai đoạn 3: Đối chứng máy đơn bằng DuckDB
- [x] Giai đoạn 4: Cải tiến Spark có đo trước và sau
- [x] Giai đoạn 5: NoSQL so với Parquet
- [x] Giai đoạn 6: Notebook và dashboard
- [x] Giai đoạn 7: Cập nhật tài liệu

Thứ tự làm: 0, 1.2, 1.4, 2, 3, 4, 6. Nếu thời gian gấp, tối thiểu làm giai đoạn 0, mục 2.1 đến 2.3, giai đoạn 3 và biểu đồ log-log DuckDB so với Spark.

Việc cần xác nhận trước khi làm: DuckDB có đọc trực tiếp `.csv.zst` được không (ảnh hưởng 3.3, đã xác nhận là được ngày 2026-12-18), và URL nguồn NOAA chính xác (ảnh hưởng 1.1, đã xác nhận ngày 2026-12-18).

---

## Giai đoạn 0: Lưu đầy đủ log và kết quả

Mục tiêu: mọi lượt chạy để lại dấu vết đủ để dựng lại biểu đồ mà không cần chạy lại.

- [x] 0.1 Mỗi lượt chạy có thư mục `data/simulation/runs/<run_id>/`
  - [x] `meta.json`: commit git, hash `pipeline.json`, image Docker, danh sách ngày, engine, số executor, thứ tự chạy, thời điểm bắt đầu và kết thúc
  - [x] `metrics.json`: kết quả ETL (thời gian từng bước chưa có, làm ở 2.3)
  - [x] `stdout.log`: log đầy đủ của `spark-submit` (dùng `Tee-Object`)
  - [x] `eventlog.json`: event log Spark đã parse, ghép theo `run_id`
  - [x] `resources.csv`: chuỗi số đo CPU, RAM, I/O theo thời gian (xem 2.2)
  - [x] `output_check.json`: số dòng và checksum đầu ra
- [x] 0.2 File chỉ mục `data/simulation/runs/index.csv`, mỗi lượt một dòng
- [x] 0.3 Chỉ số chưa đo ghi `null`, báo cáo ghi `chưa đo`

Điều kiện xong: chạy thử 1 lượt `1d` và thấy đủ các file trên trong thư mục `runs/`.

---

## Giai đoạn 1: Chất lượng dữ liệu và logic

Mục tiêu: giải thích được 0,58% dòng giữ lại, sửa sự kiện dừng, kiểm chứng hành trình.

- [x] 1.1 Ghi nguồn dữ liệu
  - [x] Xác nhận URL tải và ghi vào README (đang để `CẦN BỔ SUNG`)
  - [x] Tạo `data/simulation/quality/raw_manifest.json` (không đặt trong `data/raw/` vì thư mục đó không commit): tên file, dung lượng nén, dung lượng giải nén, số dòng, sha256
  - [x] `upload_hdfs.py` đo thời gian giải nén và nạp HDFS, đếm dòng
- [x] 1.2 Đếm số dòng qua từng bước lọc (job riêng, một lần đọc)
  - [x] Các bước: dòng thô, thiếu MMSI, thời gian lỗi, tọa độ không hợp lệ, SOG > 50, ngoài khung Baltimore–Virginia, `vessel_type` ngoài 70–79, trùng lặp
  - [x] Chia thành dòng lỗi và dòng ngoài phạm vi
  - [x] Lưu kết quả vào `data/simulation/quality/filter_funnel_<tập>.json` (biểu đồ chuyển sang 6.1)
- [x] 1.3 Quy tắc khử trùng
  - [x] Đếm số cặp (mmsi, thời gian) trùng nhưng khác tọa độ
  - [x] Thay `dropDuplicates` bằng quy tắc xác định (`row_number` kèm thứ tự sắp)
- [x] 1.4 Sửa sự kiện dừng
  - [x] Gom điểm dừng liên tiếp thành đoạn, chỉ giữ đoạn từ `min_stop_minutes` (15 phút)
  - [x] Xuất `stop_start`, `stop_end`, `stop_minutes`
  - [x] Ghi rõ là dừng suy ra từ AIS, không gọi là neo đậu (giữ giá trị `event_type = stop` trong dữ liệu)
  - [x] Thêm test trong `tests/test_spark_logic.py` (chạy trong container Spark)
- [x] 1.5 Kiểm chứng hành trình cho 3 đến 5 tàu
  - [x] Tàu đi qua nửa đêm
  - [x] Tàu có khoảng mất tín hiệu hơn 60 phút
  - [x] Tàu sát ranh giới vùng
- [x] 1.6 Ghi rõ vai trò dữ liệu: tháng 01 để đo xử lý, mẫu tháng 03 để minh họa hành trình, không kết luận lưu lượng trước và sau sự cố

Điều kiện xong: bảng đếm theo bước khớp tổng 221.847.844 dòng vào và 1.291.343 dòng ra của lượt 31d; test mới chạy qua.

---

## Giai đoạn 2: Benchmark chặt hơn và đo tài nguyên

Mục tiêu: có ma trận đo đủ lượt, thứ tự công bằng, kèm số đo tài nguyên.

- [x] 2.1 Sửa `scripts/run_spark_benchmark.ps1`
  - [x] Thêm `31d` vào `ValidateSet`
  - [x] Luân phiên thứ tự executor theo vòng (1-2-3, 2-3-1, 3-1-2)
  - [x] Ít nhất 3 lượt đo mỗi ô, cộng 1 lượt warmup
- [x] 2.2 Đo tài nguyên theo thời gian
  - [x] Tiến trình nền chạy `docker stats` mỗi 1 đến 2 giây, ghi `resources.csv`
  - [x] Mở rộng `parse_spark_events.py`: spill bộ nhớ và đĩa, `executorRunTime`, `jvmGCTime`, bytes đọc và ghi
- [x] 2.3 Tách thời gian theo bước: giải nén, nạp HDFS, khởi tạo Spark, đọc và lọc, gom và sắp theo tàu, ghi Parquet
- [x] 2.4 Kiểm tra giả thuyết nghẽn I/O
  - [x] So CPU worker với Block I/O datanode trong stage đọc (cụm chỉ có 1 DataNode)
  - [x] Ghi giới hạn RAM và CPU của VM WSL2, và việc CPU có P-core lẫn E-core (đã quyết định giữ mặc định 7,622 GiB RAM, 12 luồng, swap 2 GiB, không tạo `.wslconfig`; mọi lượt giai đoạn 2 và 3 dùng cùng cấu hình này)
  - [x] Tắt MongoDB và Cassandra khi đo Spark, ghi cấu hình VM vào `meta.json`
- [x] 2.5 Chạy ma trận {1d, 3d, 7d, 31d} x {e1, e2, e3}, mỗi ô từ 3 lượt
  - [x] 1d
  - [x] 3d
  - [x] 7d
  - [x] 31d

Điều kiện xong: `index.csv` có đủ 36 lượt đo (không tính warmup) và mỗi lượt có `resources.csv`.

---

## Giai đoạn 3: Đối chứng máy đơn bằng DuckDB

Mục tiêu: trả lời câu "tại sao cần Big Data" bằng số đo.

- [x] 3.1 Thêm DuckDB
  - [x] Pin phiên bản trong `docker/Dockerfile.python` và cập nhật danh sách pin trong `AGENTS.md`
  - [x] Viết `src/processing/duckdb_etl.py` tái tạo đúng logic ETL (lọc, khử trùng, tách segment, sự kiện, Parquet theo ngày)
- [x] 3.2 Cùng ngân sách tài nguyên với Spark 3 executor (`--cpus 6`, bộ nhớ tương đương, đặt `threads`, `memory_limit`, `temp_directory`)
- [x] 3.3 Hai kịch bản đo
  - [x] Cùng đầu vào CSV đã giải nén
  - [x] Toàn quy trình, tính cả giải nén và nạp HDFS bên Spark
- [x] 3.4 Kiểm tra đầu ra DuckDB và Spark giống nhau (số dòng từng bảng, từng loại sự kiện, checksum)
- [x] 3.5 Chạy tập lồng nhau 1, 3, 7, 31 ngày, mỗi ô từ 3 lượt
- [x] 3.6 Không làm, theo quyết định ngày 2026-12-18 (không thấy điểm giao ở 31 ngày). Phương án ban đầu: tải thêm 60 hoặc 90 ngày và lặp lại (kiểm tra dung lượng ổ đĩa trước)

Điều kiện xong: có biểu đồ log-log thời gian theo số dòng đầu vào cho DuckDB, Spark e1, e2, e3, và đầu ra đã được đối chiếu giống nhau.

---

## Giai đoạn 4: Cải tiến Spark có đo trước và sau

- [x] 4.1 Bỏ `count()` quét CSV đầu vào, dùng số dòng từ manifest (đã đối chiếu với cách Spark đếm)
- [x] 4.2 (Tùy chọn) Tránh tính lại `trajectories` và `events` ở bước đếm rồi ghi (đã làm bằng cache, kèm ghi mỗi ngày một tệp Parquet)
- [x] 4.3 Đo trước và sau trên 7d và 31d, cùng số executor, mỗi bên từ 3 lượt
- [x] 4.4 Kiểm tra đầu ra trước và sau giống nhau

Điều kiện xong: biểu đồ thanh xếp chồng theo bước, trước cạnh sau, ghi số giây tiết kiệm được.

---

## Giai đoạn 5: NoSQL so với Parquet

- [x] 5.1 Đo lại ổn định hơn: 3 lượt, tăng số truy vấn từ 20 lên khoảng 100
- [x] 5.2 Thêm cột đọc Parquet phân vùng với cùng 2 truy vấn (thời gian nạp, trung vị, P95, dung lượng)
- [x] 5.3 Biểu đồ strip plot độ trễ, thanh thời gian nạp và dung lượng
- [ ] 5.4 (Tùy chọn, chỉ khi thầy yêu cầu) Lưu `job_run` và `stage_metric` vào NoSQL

Điều kiện xong: bảng so sánh Parquet, MongoDB, Cassandra cho cùng 2 truy vấn, mỗi số có nguồn trong `runs/`.

---

## Giai đoạn 6: Notebook và dashboard

- [x] 6.1 Tách `notebooks/data_overview.ipynb` thành 3 notebook, mỗi cái có ô cấu hình đầu trang (dataset, đường dẫn kết quả, ngày hoặc `run_id`)
  - [x] `01_ais_data_and_quality.ipynb`, gồm biểu đồ số dòng theo bước lọc (từ 1.2) và bản đồ điểm gốc, điểm sạch, sự kiện của các tàu đã kiểm chứng (từ 1.5)
  - [x] `02_scaling_and_bottlenecks.ipynb`
  - [x] `03_ais_analysis_and_serving.ipynb`
- [x] 6.2 Dashboard trả lời một câu hỏi nghiệp vụ: chọn ngày và vùng, số tàu hàng duy nhất theo giờ, bấm giờ ra danh sách tàu, bấm tàu ra hành trình và các lần dừng
- [x] 6.3 Rà soát biểu đồ theo nguyên tắc
  - [x] Hiện từng lượt đo bằng chấm, không chỉ cột trung bình
  - [x] Dùng trục log khi dữ liệu trải nhiều bậc độ lớn
  - [x] Thanh xếp chồng cho thành phần, đường cho diễn biến theo thời gian, box hoặc strip cho phân bố
  - [x] Tiêu đề biểu đồ nêu kết luận
- [x] 6.4 Notebook chạy lại được từ kết quả đã lưu, output đã chạy sẵn

Điều kiện xong: đổi `run_id` hoặc tập dữ liệu ở ô cấu hình thì notebook tự vẽ lại mà không chạy job nặng.

---

## Giai đoạn 7: Cập nhật tài liệu

- [x] 7.1 Cập nhật README: nguồn dữ liệu, cách chạy ma trận benchmark, cấu trúc `runs/`
- [x] 7.2 Tạo bản `_ver2` cho các báo cáo trong `docs/report/`
- [x] 7.3 Rà lại mọi số liệu trong báo cáo có nguồn trong `runs/`, số chưa đo ghi `chưa đo`

---

## Ghi chú tiến độ

Ghi ngày và việc đã làm ở đây khi tích xong một mục.

- 2026-12-18: tạo danh sách.
- 2026-12-18: xong giai đoạn 0. `run_spark_benchmark.ps1` ghi `meta.json`, `stdout.log`, `resources.csv` (mẫu `docker stats` khoảng 2 giây một lần) cho từng lượt; `ais_etl.py` ghi `metrics.json` và `output_check.json` (đọc lại Parquet, ngoài khoảng đo giờ); `parse_spark_events.py` ghi `eventlog.json` vào đúng thư mục lượt; `build_run_index.py` dựng lại `index.csv`. Chạy thử 6 lượt 1d có nhãn `p0check`: đủ 6 file mỗi lượt, checksum đầu ra giống nhau ở cả 1, 2, 3 executor. Các lượt `p0check_*` đã xóa ở local và trên HDFS sau khi kiểm chứng. Thư mục `spark_benchmarks/` cũ giữ nguyên, dashboard và notebook vẫn đọc thư mục đó cho đến giai đoạn 6. Ghi nhận cho 2.4: VM Docker có 7,622 GiB RAM.
- 2026-12-18: xong 1.1 phần URL. Nguồn https://noaaocm.blob.core.windows.net/ais/csv2/csv2024/index.html, đã đối chiếu `ais-2024-01-01.csv.zst` cùng 196.492.824 byte. Ghi vào README.
- 2026-12-18: xong giai đoạn 1, trừ hai biểu đồ đã chuyển sang 6.1. Kết quả trên 31 ngày: 221.847.844 dòng vào, 2.573 dòng lỗi (2.397 SOG ngoài khoảng, 176 trùng), 220.553.928 dòng ngoài phạm vi, còn 1.291.343 dòng. Cả 31 file tháng 01 khớp MD5 với NOAA; ba file tháng 03 chưa có trong manifest. 176 dòng trùng đều giống hệt nhau, không cặp nào khác tọa độ. Sự kiện dừng giảm từ 2.192 xuống 1.343 sau khi áp dụng ngưỡng 15 phút, tổng sự kiện từ 8.752 xuống 7.903. Tính lại độc lập cho 4 tàu khớp hoàn toàn với Spark (`vessel_audit_31d.json`).
- Cần nhớ cho giai đoạn 2: các thư mục `/ais/processed/*` trên HDFS và `data/interim/parquet_export` vẫn là đầu ra theo logic cũ, phải tạo lại trước khi dùng. Báo cáo và notebook cũ vẫn ghi 8.752 sự kiện, sửa ở giai đoạn 6 và 7.
- 2026-12-18: xong giai đoạn 2. 48 lượt (36 lượt đo, 12 lượt làm nóng), mỗi tập chỉ có một checksum đầu ra ở mọi cấu hình. Trung vị 3 lượt đo, tính bằng giây:

  | Tập | 1 executor | 2 executor | 3 executor |
  |---|---|---|---|
  | 1d | 21,5 | 23,2 | 24,6 |
  | 3d | 31,5 | 29,9 | 29,3 |
  | 7d | 67,6 | 51,7 | 50,0 |
  | 31d | 200,7 | 143,9 | 143,1 |

  Các bước ở 31d với 1, 2, 3 executor: đếm đầu vào 35,4, 27,9, 27,4; đọc, lọc và khử trùng 119,6, 86,9, 76,1; tách hành trình và sự kiện 7,5, 7,6, 9,3; ghi Parquet 38,1, 23,0, 30,4.
- Kết luận 2.4: số đo không ủng hộ giả thuyết nghẽn đĩa ở bước đọc 31d. Task dùng CPU 96 đến 97% thời gian chạy, iowait của VM 0,2 đến 0,3%, dù mỗi lượt đọc khoảng 40 GiB từ đĩa. Cùng một khối việc nhưng tổng thời gian CPU của bước đọc, lọc và khử trùng tăng từ 227 lên 328 và 425 giây khi thêm executor, tức mỗi nhân xử lý chậm đi khi nhiều nhân cùng chạy. Cơ chế cụ thể (siêu phân luồng, nhân E, xung nhịp, băng thông RAM) chưa đo. Bước ghi Parquet thì khác: task chỉ dùng CPU 34 đến 54% thời gian, phần chờ chưa rõ nguyên nhân.
- Tập 1d và 3d đọc gần như hoàn toàn từ bộ nhớ đệm, 31d đọc từ đĩa, nên không so trực tiếp tốc độ đọc giữa các tập. Tập 7d có đẩy ra swap (trung vị tới 535 MiB), cần nêu khi trình bày.
- Giải nén 31 ngày mất 88,2 giây, nạp HDFS mất 113,1 giây, đo một lượt (`runs/ingest_31d.json`).
- Sự cố khi đo: 3 file thô trên HDFS (ngày 01, 05, 16) lỗi checksum ở lượt `31d_e2_r2`. Đã nạp lại từ bản gốc khớp MD5 với NOAA và chạy lại lượt đó. Chưa rõ nguyên nhân. 6 lượt 31d cuối ghi `git_dirty: true` vì `run_spark_benchmark.ps1` vừa thêm tùy chọn `-Resume`; code ETL không đổi.
- Cần sửa ở giai đoạn 7: báo cáo cũ kết luận nghẽn băng thông đĩa của DataNode, trái với số đo mới.
- 2026-12-18: xong giai đoạn 3. 32 lượt DuckDB 1.5.6 (24 lượt đo, 8 lượt làm nóng), mọi lượt giống đầu ra Spark ở từng dòng và từng cột (số thực so đến 9 chữ số thập phân). Trung vị 3 lượt đo, tính bằng giây:

  | Tập | Spark 3 executor, ETL | DuckDB, CSV | Tỷ lệ | Spark 3 executor, toàn quy trình | DuckDB, tệp nén | Tỷ lệ |
  |---|---|---|---|---|---|---|
  | 1d | 24,6 | 1,7 | 14,3 | 35,2 | 5,6 | 6,3 |
  | 3d | 29,3 | 4,5 | 6,5 | 52,3 | 13,6 | 3,9 |
  | 7d | 50,0 | 10,6 | 4,7 | 97,8 | 33,8 | 2,9 |
  | 31d | 143,1 | 56,5 | 2,5 | 344,5 | 93,3 | 3,7 |

- Kết luận giai đoạn 3: không có điểm giao đến 221,8 triệu dòng. Ở quy mô này, trên một laptop, máy đơn đáp ứng tốt hơn. Từ 7d lên 31d, thời gian ETL tăng thêm của Spark (93,2 giây) vẫn gấp khoảng 2 lần của DuckDB (45,9 giây), nên số đo không cho thấy hai đường sẽ cắt nhau trên máy này. Kết quả không nói lên Spark chạy trên nhiều máy thật sẽ ra sao.
- Giới hạn của DuckDB: RAM đỉnh của tiến trình ở 31d là 3,35 GiB (CSV) và 3,74 GiB (tệp nén), có ghi tạm ra đĩa 24 đến 38 MB. Với `memory_limit` 4 GB, đọc 31 tệp nén bị dừng vì vượt trần 4,5 GB của container; mọi lượt đo dùng 3 GB.
- Điều kiện so sánh: cùng 6 nhân và 4,5 GB cho phần xử lý; driver và HDFS của Spark nằm ngoài mức này. Spark đọc HDFS, DuckDB đọc ổ cục bộ. Thời gian giải nén và nạp HDFS chỉ đo một lượt. Spark và DuckDB được đo vào hai khoảng thời gian khác nhau trong cùng buổi chiều.
- Biểu đồ: `docs/figures/duckdb_vs_spark_ver1.html`, tạo lại bằng `python src/visualization/plot_engines.py`.
- 2026-12-18: xong giai đoạn 4. 27 lượt Spark 3 executor (21 lượt đo, 6 lượt làm nóng), ba phiên bản chạy xen kẽ, đầu ra giống hệt nhau và giống giai đoạn 2. Trung vị, tính bằng giây:

  | Tập | Gốc | Bỏ bước đếm | Bỏ bước đếm, ghi gọn | Giảm |
  |---|---|---|---|---|
  | 7d (3 lượt) | 47,6 | 41,0 | 38,3 | 19% |
  | 31d (4 lượt) | 133,3 | 113,6 | 95,3 | 28% |

- Bỏ bước đếm ở 31d giảm lượng đọc đĩa từ 41,9 xuống 21,0 GiB, nhưng chỉ bớt 19,7 giây vì bước đọc ngay sau đó chậm thêm 6,2 giây. Ghi gọn giảm số tệp Parquet ở 31d từ 837 xuống 96 và bước ghi từ 27,4 xuống 7,5 giây, trong khi bước tách hành trình và sự kiện tăng 2,2 giây do lưu cache.
- Sau cải tiến, Spark ở 31d (95,3 giây) vẫn chậm hơn DuckDB đọc CSV (56,5 giây, có tính bước đếm).
- Máy gặp lỗi màn hình xanh 0x1A khi đang chạy `31d_e3_baseline_r3`. Lượt này được chạy lại, và thêm vòng 4 để kiểm tra độ lệch: bản ghi gọn đo 96,35 giây trước và 96,34 giây sau khi khởi động lại. Nên kiểm tra RAM trước khi đo tiếp.
- Phiên bản mặc định của `ais_etl.py` vẫn là bản gốc, để lặp lại được số đo giai đoạn 2; dùng `--variant compact` để chạy bản cải tiến. Biểu đồ: `docs/figures/spark_improvement_ver1.html`.
- 2026-12-18: xong giai đoạn 5 (mục 5.4 tùy chọn chưa làm). Dữ liệu 31 ngày theo logic mới, 1.291.343 điểm và 7.903 sự kiện; 100 truy vấn khác nhau mỗi loại, 1 vòng làm nóng và 3 vòng đo, đổi thứ tự giữa các vòng. Mọi lượt trả về cùng các dòng kết quả. Nguồn số: `data/simulation/runs/31d_nosql_*`.

  | Cách lưu và đọc | Nạp (s) | Dung lượng (MB) | Q1 trung vị / P95 (ms) | Q2 trung vị / P95 (ms) |
  |---|---|---|---|---|
  | MongoDB | 28,5 | 226,3 | 1,9 / 3,5 | 0,4 / 0,8 |
  | Cassandra | 136,2 | 84,3 | 2,5 / 4,4 | 1,0 / 2,6 |
  | Parquet, DuckDB | không cần | 35,4 | 2,9 / 3,9 | 1,4 / 1,7 |
  | Parquet, Spark | không cần | 35,4 | 162,4 / 261,4 | 116,9 / 147,4 |

- Q1 là hành trình một tàu trong một ngày, Q2 là sự kiện của một khu vực trong một ngày.
- Giới hạn của phép đo: một máy khách Python gửi lần lượt từng truy vấn, dữ liệu đã nằm trong bộ nhớ đệm, mỗi cơ sở dữ liệu một nút. Chưa đo truy vấn đồng thời và chưa đo khi bộ nhớ đệm trống. Thời gian nạp chỉ tính phần ghi từ một tiến trình Python.
- Chỉ mục MongoDB dao động từ 105,8 đến 155,7 MB giữa các lượt. Parquet giữ đủ các cột, còn hai cơ sở dữ liệu chỉ giữ cột cần truy vấn.
- Số cũ trong `data/simulation/nosql_benchmarks/` dùng dữ liệu 7 ngày theo logic cũ và Parquet nằm sẵn trong RAM. Dashboard vẫn đọc số cũ này, chuyển sang số mới ở giai đoạn 6. Biểu đồ: `docs/figures/nosql_vs_parquet_ver1.html`.
- 2026-12-18: xong giai đoạn 6. `data_overview.ipynb` được thay bằng ba notebook, đã chạy với cấu hình mặc định và một cấu hình khác (1 ngày, 7 ngày, tàu, vùng và ngày khác). Tiêu đề biểu đồ tính từ dữ liệu nên đổi theo cấu hình; phần nhận xét bằng chữ viết cho cấu hình mặc định.
- Đầu ra 31 ngày theo logic mới nằm ở `data/interim/parquet_31d`, dashboard và notebook đều đọc thư mục này. `data/interim/parquet_export` vẫn là logic cũ và không còn được dùng.
- Dashboard: màn đầu trả lời số tàu hàng theo giờ, danh sách tàu, hành trình và lần dừng. Hai màn hiệu năng hiển thị các biểu đồ trong `docs/figures/`. Màn mô phỏng chuyển cảng giữ nguyên tham số giả định; với tham số mặc định (chờ 48 giờ, hạn 54 giờ) không chiến lược nào làm trễ hàng.
- `audit_trajectory.py` chỉ đọc AIS gốc của ngày 1 nên tìm thấy 0 điểm gốc cho tàu 357357000. Script này được thay bằng `export_raw_profile.py`, lấy đủ 31 ngày và có 6.909 điểm gốc cho tàu đó. Hai tệp `trajectory_audit.json` cũ không còn được dùng.
- Lần chạy đầu của `export_raw_profile.py` cùng lúc với MongoDB và Cassandra làm máy ảo Docker quá tải khoảng 20 phút. Sau đó HDFS kiểm tra lại vẫn HEALTHY, không mất khối nào. Cần tắt hai cơ sở dữ liệu trước khi chạy script này.
- Cần sửa ở giai đoạn 7: báo cáo cũ vẫn ghi 8.752 sự kiện và giả thuyết nghẽn đĩa của DataNode.
- 2026-12-18: xong giai đoạn 7. README có thêm ma trận benchmark và cấu trúc `runs/`. Ba báo cáo trong `docs/report/` có bản `_ver2` (Markdown và HTML mở được khi không có mạng); HTML dựng từ Markdown bằng `python -m src.visualization.build_report`. Bản `_ver1` giữ nguyên.
- Các bảng số liệu chính trong ba báo cáo đã được đối chiếu tự động với số tính lại từ `runs/`, `quality/` và `spark_benchmarks/`, không có chỗ lệch. Riêng số đo hiệu năng mẫu tháng 03 vẫn lấy từ đợt đo cũ ngoài `runs/` và được ghi rõ là để tham khảo; với mã xử lý hiện tại: chưa đo.
- Chưa làm: mục 5.4 (tùy chọn); kế hoạch và kiến trúc `_ver1` trong `docs/` chưa rà lại; bài toán tối ưu thứ tự tàu qua luồng mới ở mức mô phỏng ba chính sách.
- 2026-12-18: thêm báo cáo tổng hợp `docs/report/baltimore_ais_full_report_ver1` với 28 hình. Phát hiện mới: năm khoảng trống trên 60 phút trong nguồn NOAA (12, 17, 22, 23 và 29/01) gây ra 387 trong 463 lần cắt hành trình (`data/simulation/quality/feed_gaps_31d.json`). Quy tắc ETL chưa sửa; các báo cáo `_ver2` và notebook chưa nêu điều này.
