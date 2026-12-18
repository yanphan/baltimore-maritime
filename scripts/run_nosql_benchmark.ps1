$ErrorActionPreference = "Stop"
$compose = "docker/docker-compose.yml"

Write-Host ">>> Step 1: Running Parquet baseline via Spark..."
docker compose -f $compose --profile tools run --rm spark-submit `
  /opt/spark/bin/spark-submit --master spark://spark-master:7077 `
  src/modeling/parquet_baseline.py --output-subdir "7d_e3"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host ">>> Step 2: Exporting Parquet from HDFS to data/interim/parquet_export..."
if (Test-Path "data/interim/parquet_export") { Remove-Item -Recurse -Force "data/interim/parquet_export" }
New-Item -ItemType Directory -Force -Path "data/interim/parquet_export" | Out-Null
docker exec ais_namenode hdfs dfs -get /ais/processed/7d_e3/ais_clean /tmp/ais_clean
docker exec ais_namenode hdfs dfs -get /ais/processed/7d_e3/events /tmp/events
docker exec ais_namenode hdfs dfs -get /ais/processed/7d_e3/trajectories /tmp/trajectories
docker cp ais_namenode:/tmp/ais_clean data/interim/parquet_export/ais_clean
docker cp ais_namenode:/tmp/events data/interim/parquet_export/events
docker cp ais_namenode:/tmp/trajectories data/interim/parquet_export/trajectories
docker exec ais_namenode rm -rf /tmp/ais_clean /tmp/events /tmp/trajectories

Write-Host ">>> Step 3: Running MongoDB & Cassandra benchmarks..."
docker compose -f $compose --profile app run --rm --no-deps app python src/modeling/nosql_benchmark.py
