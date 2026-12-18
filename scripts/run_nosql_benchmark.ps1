param(
  [int]$MeasuredRuns = 3,
  [string]$Tag = "",
  [switch]$Resume
)

. "$PSScriptRoot/bench_common.ps1"

$root = (Get-Location).Path
$mounts = "-v `"$root\src:/workspace/src`" -v `"$root\configs:/workspace/configs`" -v `"$root\data:/workspace/data`" -v ais_duckdb_work:/work"
$client = "docker run --rm --name ais_nosql_client --network docker_ais_net $mounts docker-app python -m src.modeling.nosql_benchmark"
$images += @("mongo:7.0.37", "cassandra:4.1.12", "docker-app " + (docker image inspect docker-app --format "{{.Id}}"))

# Copy the phase 4 Parquet from HDFS into the Docker volume once, so DuckDB reads from the same disk as the databases.
$export = "docker exec ais_namenode sh -c `"rm -rf /tmp/p31 && mkdir /tmp/p31 && hdfs dfs -get /ais/processed/31d_e3_compact/ais_clean /ais/processed/31d_e3_compact/events /tmp/p31/`"" +
  " && docker exec ais_namenode tar -C /tmp/p31 -cf - . | docker run --rm -i -v ais_duckdb_work:/work docker-app sh -c `"rm -rf /work/parquet_31d && mkdir /work/parquet_31d && tar -xf - -C /work/parquet_31d`"" +
  " && docker exec ais_namenode rm -rf /tmp/p31"
foreach ($cmd in $export, "$client workload") {
  & cmd /c "($cmd) 2>&1" | Out-Host
  if ($LASTEXITCODE -ne 0) { throw "Preparation failed: $cmd" }
}

$engines = "mongodb", "cassandra", "parquet_duckdb", "parquet_spark"
for ($round = 0; $round -le $MeasuredRuns; $round++) {
  for ($i = 0; $i -lt 4; $i++) {
    $engine = $engines[($i + $round) % 4]  # a different engine goes first in every round
    $warmup = $round -eq 0
    $runId = "${prefix}31d_nosql_${engine}_" + $(if ($warmup) { "warmup" } else { "r$round" })
    $dir = "data/simulation/runs/$runId"
    $query = "$client query --engine $engine --run-dir $dir"
    $cmd = switch ($engine) {
      "mongodb" { "$client load --engine mongodb --run-dir $dir && $query" }
      # Flush so that reads and the size on disk come from SSTables; clear the snapshot left by dropping the old keyspace.
      "cassandra" {
        "$client load --engine cassandra --run-dir $dir && docker exec ais_cassandra nodetool flush ais_bench" +
        " && docker exec ais_cassandra nodetool clearsnapshot --all ais_bench" +
        " && docker exec ais_cassandra nodetool tablestats -F json ais_bench > $($dir.Replace('/', '\'))\tablestats.json && $query"
      }
      "parquet_duckdb" { $query }
      "parquet_spark" {
        "docker compose -f $compose --profile tools run --rm spark-submit /opt/spark/bin/spark-submit --master spark://spark-master:7077 src/modeling/parquet_baseline.py --run-dir $dir"
      }
    }
    Invoke-LoggedRun $runId ([ordered]@{ engine = $engine; subset = "31d"; variant = "nosql"; warmup = $warmup; repeat = $(if ($warmup) { $null } else { $round }) }) "($cmd)"
  }
}

& cmd /c "docker compose -f $compose --profile app run --rm --no-deps app python src/processing/build_run_index.py 2>&1" | Select-Object -Last 1
