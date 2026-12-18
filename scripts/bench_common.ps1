# Shared by the benchmark scripts: run metadata, background sampler and per-run logging. Dot-source after $Tag and $Resume exist.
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
function Invoke-LoggedRun([string]$runId, [System.Collections.IDictionary]$fields, [string]$cmd) {
  $script:seq++
  $dir = Join-Path $runsDir $runId
  $done = Test-Path (Join-Path $dir "metrics.json")
  if ($done -and $Resume) { Write-Host ">>> Skipping $runId (already finished)"; return }
  if ($done) { throw "Run $runId already exists; delete its folder, use -Tag, or add -Resume" }
  New-Item -ItemType Directory -Force -Path $dir | Out-Null

  $meta = [ordered]@{ run_id = $runId }
  foreach ($k in $fields.Keys) { $meta[$k] = $fields[$k] }
  $meta.seq_in_batch = $script:seq
  $meta.git_commit = $gitCommit
  $meta.git_dirty = $gitDirty
  $meta.config_sha256 = $configHash
  $meta.images = $images
  $meta.vm = [ordered]@{ mem_bytes = $vmInfo.MemTotal; cpus = $vmInfo.NCPU; swap_kb = $swapKb; kernel = $vmInfo.KernelVersion }
  $meta.command = $cmd
  $meta.started_at = (Get-Date).ToUniversalTime().ToString("o")
  $meta.ended_at = $null
  $meta.exit_code = $null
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

# MongoDB and Cassandra hold about 2 GiB of the VM; stop them while measuring and bring them back afterwards.
function Invoke-WithoutNoSql([scriptblock]$work) {
  $nosql = @(docker ps --format "{{.Names}}" | Where-Object { $_ -in "ais_mongodb", "ais_cassandra" })
  try {
    if ($nosql) { docker stop $nosql | Out-Null }
    & $work
  }
  finally {
    if ($nosql) { docker start $nosql | Out-Null }
  }
}
