param(
  [ValidateSet("1d", "3d", "7d", "31d")]
  [string[]]$Subset = @("1d"),
  [int]$MeasuredRuns = 3,
  # Optional prefix for run ids and HDFS output folders, e.g. "check" for trial runs kept apart from real ones.
  [string]$Tag = "",
  # Continue an interrupted batch: runs that already finished (exit code 0) are skipped, the rest are run.
  [switch]$Resume
)

. "$PSScriptRoot/bench_common.ps1"

function Invoke-SparkRun([string]$sub, [int]$execs, [int]$round) {
  $warmup = $round -eq 0
  $runId = "${prefix}${sub}_e${execs}_" + $(if ($warmup) { "warmup" } else { "r$round" })
  $etlArgs = "src/processing/ais_etl.py --subset $sub --run-id $runId --executors $execs --output-subdir ${prefix}${sub}_e${execs}"
  if ($warmup) { $etlArgs += " --warmup" }
  $cmd = "docker compose -f $compose --profile tools run --rm spark-submit /opt/spark/bin/spark-submit --master spark://spark-master:7077 $etlArgs"
  Invoke-LoggedRun $runId ([ordered]@{ engine = "spark"; subset = $sub; executors = $execs; warmup = $warmup; repeat = $(if ($warmup) { $null } else { $round }) }) $cmd
}

Invoke-WithoutNoSql {
  foreach ($sub in $Subset) {
    foreach ($execs in 1, 2, 3) { Invoke-SparkRun $sub $execs 0 }
    # Rotate the order each round (1-2-3, 2-3-1, 3-1-2) so no configuration always runs last.
    for ($round = 1; $round -le $MeasuredRuns; $round++) {
      foreach ($k in 0, 1, 2) { Invoke-SparkRun $sub ((($round - 1 + $k) % 3) + 1) $round }
    }
  }
}

foreach ($job in "parse_spark_events.py", "build_run_index.py") {
  & cmd /c "docker compose -f $compose --profile app run --rm --no-deps app python src/processing/$job 2>&1" | Select-Object -Last 3
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
