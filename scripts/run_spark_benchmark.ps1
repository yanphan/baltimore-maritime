param(
  [ValidateSet("1d", "3d", "7d")]
  [string]$Subset = "1d",
  [int]$MeasuredRuns = 3
)

$ErrorActionPreference = "Stop"
$compose = "docker/docker-compose.yml"

foreach ($execs in @(1, 2, 3)) {
  $warmId = "${Subset}_e${execs}_warmup"
  Write-Host ">>> Running warmup: $warmId"
  docker compose -f $compose --profile tools run --rm spark-submit `
    /opt/spark/bin/spark-submit --master spark://spark-master:7077 `
    src/processing/ais_etl.py --subset $Subset --run-id $warmId --executors $execs --warmup --output-subdir "${Subset}_e${execs}"
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

  for ($i = 1; $i -le $MeasuredRuns; $i++) {
    $runId = "${Subset}_e${execs}_r${i}"
    Write-Host ">>> Running measured: $runId"
    docker compose -f $compose --profile tools run --rm spark-submit `
      /opt/spark/bin/spark-submit --master spark://spark-master:7077 `
      src/processing/ais_etl.py --subset $Subset --run-id $runId --executors $execs --output-subdir "${Subset}_e${execs}"
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  }
}

Write-Host ">>> Parsing Spark event logs from HDFS..."
docker compose -f $compose --profile app run --rm --no-deps app python src/processing/parse_spark_events.py
