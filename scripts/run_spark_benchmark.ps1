param(
  [ValidateSet("1d", "3d", "7d")]
  [string]$Subset = "1d",
  [int]$MeasuredRuns = 3,
  # Optional prefix for run ids and HDFS output folders, e.g. "check" for trial runs kept apart from real ones.
  [string]$Tag = ""
)

$ErrorActionPreference = "Stop"
$compose = "docker/docker-compose.yml"
$runsDir = Join-Path (Get-Location) "data/simulation/runs"
$utf8 = New-Object System.Text.UTF8Encoding $false
$prefix = if ($Tag) { "${Tag}_" } else { "" }

$gitCommit = (git rev-parse HEAD).Trim()
$gitDirty = [bool](git status --porcelain)
$configHash = (Get-FileHash configs/pipeline.json -Algorithm SHA256).Hash.ToLower()
$images = @(docker compose -f $compose --profile core --profile tools config --images)

function Write-JsonFile([string]$path, $obj) {
  [IO.File]::WriteAllText($path, ($obj | ConvertTo-Json -Depth 5), $utf8)
}

$script:seq = 0
function Invoke-LoggedRun([string]$runId, [int]$execs, [bool]$warmup, $repeat) {
  $script:seq++
  $dir = Join-Path $runsDir $runId
  New-Item -ItemType Directory -Force -Path $dir | Out-Null

  $etlArgs = "src/processing/ais_etl.py --subset $Subset --run-id $runId --executors $execs --output-subdir ${prefix}${Subset}_e${execs}"
  if ($warmup) { $etlArgs += " --warmup" }
  $cmd = "docker compose -f $compose --profile tools run --rm spark-submit /opt/spark/bin/spark-submit --master spark://spark-master:7077 $etlArgs"

  $meta = [ordered]@{
    run_id        = $runId
    engine        = "spark"
    subset        = $Subset
    executors     = $execs
    warmup        = $warmup
    repeat        = $repeat
    seq_in_batch  = $script:seq
    git_commit    = $gitCommit
    git_dirty     = $gitDirty
    config_sha256 = $configHash
    images        = $images
    command       = $cmd
    started_at    = (Get-Date).ToUniversalTime().ToString("o")
    ended_at      = $null
    exit_code     = $null
  }
  Write-JsonFile (Join-Path $dir "meta.json") $meta

  # Background sampler: one `docker stats` snapshot of every container per loop (each call takes about 1-2 s).
  $sampler = Start-Job -ArgumentList (Join-Path $dir "resources.csv") -ScriptBlock {
    param($path)
    $enc = New-Object System.Text.UTF8Encoding $false
    [IO.File]::WriteAllText($path, "ts_utc,container,cpu_perc,mem_usage,mem_perc,net_io,block_io`n", $enc)
    while ($true) {
      $ts = (Get-Date).ToUniversalTime().ToString("o")
      $lines = docker stats --no-stream --format "{{.Name}},{{.CPUPerc}},{{.MemUsage}},{{.MemPerc}},{{.NetIO}},{{.BlockIO}}"
      [IO.File]::AppendAllLines($path, [string[]]@($lines | ForEach-Object { "$ts,$_" }), $enc)
    }
  }

  Write-Host ">>> Running $runId"
  # cmd merges stderr into stdout, so Spark's stderr logging does not trip $ErrorActionPreference.
  & cmd /c "$cmd 2>&1" | Tee-Object -Variable runLog
  $exitCode = $LASTEXITCODE

  Stop-Job $sampler
  Remove-Job $sampler
  [IO.File]::WriteAllLines((Join-Path $dir "stdout.log"), [string[]]@($runLog), $utf8)
  $meta.ended_at = (Get-Date).ToUniversalTime().ToString("o")
  $meta.exit_code = $exitCode
  Write-JsonFile (Join-Path $dir "meta.json") $meta
  if ($exitCode -ne 0) { exit $exitCode }
}

foreach ($execs in @(1, 2, 3)) {
  Invoke-LoggedRun "${prefix}${Subset}_e${execs}_warmup" $execs $true $null
  for ($i = 1; $i -le $MeasuredRuns; $i++) {
    Invoke-LoggedRun "${prefix}${Subset}_e${execs}_r${i}" $execs $false $i
  }
}

Write-Host ">>> Parsing Spark event logs from HDFS into each run folder..."
& cmd /c "docker compose -f $compose --profile app run --rm --no-deps app python src/processing/parse_spark_events.py 2>&1"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host ">>> Rebuilding data/simulation/runs/index.csv..."
& cmd /c "docker compose -f $compose --profile app run --rm --no-deps app python src/processing/build_run_index.py 2>&1"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
