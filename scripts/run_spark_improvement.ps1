param(
  [ValidateSet("1d", "3d", "7d", "31d")]
  [string[]]$Subset = @("7d", "31d"),
  [int]$MeasuredRuns = 3,
  [string]$Tag = "",
  [switch]$Resume
)

. "$PSScriptRoot/bench_common.ps1"
$variants = "baseline", "manifest", "compact"

function Invoke-VariantRun([string]$sub, [string]$variant, [int]$round) {
  $warmup = $round -eq 0
  $name = "${prefix}${sub}_e3_${variant}"
  $runId = "${name}_" + $(if ($warmup) { "warmup" } else { "r$round" })
  $etlArgs = "src/processing/ais_etl.py --subset $sub --run-id $runId --executors 3 --variant $variant --output-subdir $name"
  if ($warmup) { $etlArgs += " --warmup" }
  $cmd = "docker compose -f $compose --profile tools run --rm spark-submit /opt/spark/bin/spark-submit --master spark://spark-master:7077 $etlArgs"
  Invoke-LoggedRun $runId ([ordered]@{ engine = "spark"; subset = $sub; executors = 3; variant = $variant; warmup = $warmup; repeat = $(if ($warmup) { $null } else { $round }) }) $cmd
}

# The baseline is measured again here, interleaved with the variants, so before and after share the same conditions.
Invoke-WithoutNoSql {
  foreach ($sub in $Subset) {
    foreach ($v in $variants) { Invoke-VariantRun $sub $v 0 }
    for ($round = 1; $round -le $MeasuredRuns; $round++) {
      foreach ($k in 0, 1, 2) { Invoke-VariantRun $sub $variants[($round - 1 + $k) % 3] $round }
    }
  }
}

foreach ($job in "parse_spark_events.py", "build_run_index.py") {
  & cmd /c "docker compose -f $compose --profile app run --rm --no-deps app python src/processing/$job 2>&1" | Select-Object -Last 1
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
