param(
  [ValidateSet("1d", "3d", "7d", "31d")]
  [string[]]$Subset = @("1d"),
  [int]$MeasuredRuns = 3,
  # Optional prefix for run ids and HDFS output folders, e.g. "check" for trial runs kept apart from real ones.
  [string]$Tag = "",
  # Continue an interrupted batch: runs that already finished (exit code 0) are skipped, the rest are run.
  [switch]$Resume
)

$ErrorActionPreference = "Stop"
$compose = "docker/docker-compose.yml"
$runsDir = Join-Path (Get-Location) "data/simulation/runs"
$utf8 = New-Object System.Text.UTF8Encoding $false
$prefix = if ($Tag) { "${Tag}_" } else { "" }

$gitCommit = (git rev-parse HEAD).Trim()
# Only code and config count as dirty; result folders written by earlier runs do not.
$gitDirty = [bool](git status --porcelain -- src scripts configs docker)
$configHash = (Get-FileHash configs/pipeline.json -Algorithm SHA256).Hash.ToLower()
$images = @(docker compose -f $compose --profile core --profile tools config --images | Sort-Object -Unique)
$vmInfo = docker info --format "{{json .}}" | ConvertFrom-Json
$swapKb = [long](docker exec ais_spark_master awk '/^SwapTotal/ {print $2}' /proc/meminfo)

function Write-JsonFile([string]$path, $obj) {
  [IO.File]::WriteAllText($path, ($obj | ConvertTo-Json -Depth 5), $utf8)
}

# Runs as a background job next to each ETL run: container stats plus whole-VM counters.
$sampleScript = {
  param($resPath, $vmPath)
  $enc = New-Object System.Text.UTF8Encoding $false
  [IO.File]::WriteAllText($resPath, "ts_utc,container,cpu_perc,mem_usage,mem_perc,net_io,block_io`n", $enc)
  [IO.File]::WriteAllText($vmPath, "ts_utc,cpu_total,cpu_idle,cpu_iowait,mem_available_kb,cached_kb,swap_free_kb,pgpgin_kb,pgpgout_kb,pswpin_pages,pswpout_pages`n", $enc)
  # Cumulative kernel counters of the whole Docker VM: differences between samples give iowait, disk and swap activity.
  $awk = '/^cpu / {t=0; for (i=2; i<=9; i++) t+=$i; idle=$5; io=$6} /^MemAvailable/ {ma=$2} /^Cached/ {ca=$2} /^SwapFree/ {sf=$2} /^pgpgin/ {pi=$2} /^pgpgout/ {po=$2} /^pswpin/ {si=$2} /^pswpout/ {so=$2} END {OFS=sprintf(\"%c\",44); print t,idle,io,ma,ca,sf,pi,po,si,so}'
  while ($true) {
    $ts = (Get-Date).ToUniversalTime().ToString("o")
    $vm = docker exec ais_spark_master awk $awk /proc/stat /proc/meminfo /proc/vmstat
    [IO.File]::AppendAllText($vmPath, "$ts,$vm`n", $enc)
    $ts = (Get-Date).ToUniversalTime().ToString("o")
    $lines = docker stats --no-stream --format "{{.Name}},{{.CPUPerc}},{{.MemUsage}},{{.MemPerc}},{{.NetIO}},{{.BlockIO}}"
    [IO.File]::AppendAllLines($resPath, [string[]]@($lines | ForEach-Object { "$ts,$_" }), $enc)
  }
}

$script:seq = 0
function Invoke-LoggedRun([string]$sub, [int]$execs, [int]$round) {
  $script:seq++
  $warmup = $round -eq 0
  $runId = "${prefix}${sub}_e${execs}_" + $(if ($warmup) { "warmup" } else { "r$round" })
  $dir = Join-Path $runsDir $runId
  $done = Test-Path (Join-Path $dir "metrics.json")
  if ($done -and $Resume) { Write-Host ">>> Skipping $runId (already finished)"; return }
  if ($done) { throw "Run $runId already exists; delete its folder, use -Tag, or add -Resume" }
  New-Item -ItemType Directory -Force -Path $dir | Out-Null

  $etlArgs = "src/processing/ais_etl.py --subset $sub --run-id $runId --executors $execs --output-subdir ${prefix}${sub}_e${execs}"
  if ($warmup) { $etlArgs += " --warmup" }
  $cmd = "docker compose -f $compose --profile tools run --rm spark-submit /opt/spark/bin/spark-submit --master spark://spark-master:7077 $etlArgs"

  $meta = [ordered]@{
    run_id        = $runId
    engine        = "spark"
    subset        = $sub
    executors     = $execs
    warmup        = $warmup
    repeat        = if ($warmup) { $null } else { $round }
    seq_in_batch  = $script:seq
    git_commit    = $gitCommit
    git_dirty     = $gitDirty
    config_sha256 = $configHash
    images        = $images
    vm            = [ordered]@{ mem_bytes = $vmInfo.MemTotal; cpus = $vmInfo.NCPU; swap_kb = $swapKb; kernel = $vmInfo.KernelVersion }
    command       = $cmd
    started_at    = (Get-Date).ToUniversalTime().ToString("o")
    ended_at      = $null
    exit_code     = $null
  }
  Write-JsonFile (Join-Path $dir "meta.json") $meta

  # Background sampler, about one snapshot every 2 s.
  $sampler = Start-Job -ArgumentList (Join-Path $dir "resources.csv"), (Join-Path $dir "vm.csv") -ScriptBlock $sampleScript
  Write-Host ">>> $(Get-Date -Format HH:mm:ss) Running $runId"
  # cmd merges stderr into stdout, so Spark's stderr logging does not trip $ErrorActionPreference.
  & cmd /c "$cmd 2>&1" | Tee-Object -Variable runLog | Out-Null
  $exitCode = $LASTEXITCODE
  Stop-Job $sampler
  Remove-Job $sampler

  [IO.File]::WriteAllLines((Join-Path $dir "stdout.log"), [string[]]@($runLog), $utf8)
  $meta.ended_at = (Get-Date).ToUniversalTime().ToString("o")
  $meta.exit_code = $exitCode
  Write-JsonFile (Join-Path $dir "meta.json") $meta
  if ($exitCode -ne 0) { throw "Run $runId failed with exit code $exitCode, see $dir\stdout.log" }
}

# MongoDB and Cassandra hold about 2 GiB of the VM; stop them while measuring Spark and bring them back afterwards.
$nosql = @(docker ps --format "{{.Names}}" | Where-Object { $_ -in "ais_mongodb", "ais_cassandra" })
try {
  if ($nosql) { docker stop $nosql | Out-Null }
  foreach ($sub in $Subset) {
    foreach ($execs in 1, 2, 3) { Invoke-LoggedRun $sub $execs 0 }
    # Rotate the order each round (1-2-3, 2-3-1, 3-1-2) so no configuration always runs last.
    for ($round = 1; $round -le $MeasuredRuns; $round++) {
      foreach ($k in 0, 1, 2) { Invoke-LoggedRun $sub ((($round - 1 + $k) % 3) + 1) $round }
    }
  }
}
finally {
  if ($nosql) { docker start $nosql | Out-Null }
}

foreach ($job in "parse_spark_events.py", "build_run_index.py") {
  & cmd /c "docker compose -f $compose --profile app run --rm --no-deps app python src/processing/$job 2>&1" | Select-Object -Last 3
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
