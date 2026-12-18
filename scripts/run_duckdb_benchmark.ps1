param(
  [ValidateSet("1d", "3d", "7d", "31d")]
  [string[]]$Subset = @("1d"),
  [int]$MeasuredRuns = 3,
  [string]$Tag = "",
  [switch]$Resume
)

. "$PSScriptRoot/bench_common.ps1"

# Same budget as Spark with 3 executors: 6 cores and 3 x 1536 MB. The container cap also covers page cache, no extra swap.
# DuckDB itself is limited to 3 GB (default in duckdb_etl.py): with 4 GB, reading 31 compressed files was killed by the cap.
$root = (Get-Location).Path
$mounts = "-v `"$root\src:/workspace/src`" -v `"$root\configs:/workspace/configs`" -v `"$root\data:/workspace/data`" -v ais_duckdb_work:/work"
$limits = "--cpus 6 --memory 4608m --memory-swap 4608m"
$images = @("docker-app " + (docker image inspect docker-app --format "{{.Id}}"))

# Decompressed CSV for the "csv" source lives in a Docker volume, the same disk HDFS uses. Not part of the timing.
& cmd /c "docker run --rm $mounts docker-app python src/ingestion/prepare_csv.py --subset 31d 2>&1" | Select-Object -Last 1
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

function Invoke-DuckRun([string]$sub, [string]$source, [int]$round) {
  $warmup = $round -eq 0
  $runId = "${prefix}${sub}_duckdb_${source}_" + $(if ($warmup) { "warmup" } else { "r$round" })
  $cmd = "docker run --rm --name ais_duckdb $limits $mounts docker-app python src/processing/duckdb_etl.py --subset $sub --source $source --run-id $runId"
  if ($warmup) { $cmd += " --warmup" }
  Invoke-LoggedRun $runId ([ordered]@{ engine = "duckdb"; subset = $sub; source = $source; threads = 6; warmup = $warmup; repeat = $(if ($warmup) { $null } else { $round }) }) $cmd
}

Invoke-WithoutNoSql {
  foreach ($sub in $Subset) {
    foreach ($source in "csv", "zst") { Invoke-DuckRun $sub $source 0 }
    for ($round = 1; $round -le $MeasuredRuns; $round++) {
      $order = if ($round % 2) { "csv", "zst" } else { "zst", "csv" }
      foreach ($source in $order) { Invoke-DuckRun $sub $source $round }
    }
  }
}

# After all timing: compare every DuckDB run with the Spark 3-executor output, row by row.
& cmd /c "docker run --rm --network docker_ais_net --user root -e PYTHONPATH=/workspace -w /workspace $mounts apache/spark:3.5.8-scala2.12-java17-python3-ubuntu /opt/spark/bin/spark-submit --master local[4] --driver-memory 2g src/processing/compare_outputs.py 2>&1" | Select-String "^COMPARE|Error|Exception"
$compareExit = $LASTEXITCODE
& cmd /c "docker compose -f $compose --profile app run --rm --no-deps app python src/processing/build_run_index.py 2>&1" | Select-Object -Last 1
if ($compareExit -ne 0) { throw "DuckDB output differs from Spark, see output_check.json in the run folders" }
