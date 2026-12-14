[CmdletBinding()]
param([switch]$NoSupervisor,[switch]$DisableAimdo,[switch]$SkipPreflight,[int]$MaxRestarts = 3,[int]$HeartbeatTimeout = 30,[string]$Profile = "profiles\rtx5060_8gb_h3_1k.toml",[string[]]$ExtraArgs = @())
$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Comfy = Join-Path $Root "upstream\ComfyUI"; $Py = Join-Path $Root ".venv\Scripts\python.exe"
$ProfilePath = (Resolve-Path (Join-Path $Root $Profile)).Path; $LogDir = Join-Path $Root "logs"
New-Item -ItemType Directory -Force $LogDir | Out-Null
if (-not (Test-Path $Py)) { throw "Missing .venv. Run bootstrap.ps1 first." }
$env:PYTHONPATH = (Join-Path $Root "runtime"); $env:PYTORCH_CUDA_ALLOC_CONF = "backend:cudaMallocAsync"; $env:PYTHONUTF8 = "1"; $env:PYTORCH_NVML_BASED_CUDA_CHECK = "1"; $env:CUDA_MODULE_LOADING = "LAZY"; $env:TORCH_CUDNN_V8_API_LRU_CACHE_LIMIT = "256"; $env:AIMDO5060_PROFILE = $ProfilePath; $env:AIMDO5060_HEARTBEAT = (Join-Path $LogDir "heartbeat.json")
if ($DisableAimdo) { $env:AIMDO5060_DISABLE = "1" } else { Remove-Item Env:AIMDO5060_DISABLE -ErrorAction SilentlyContinue }
Remove-Item (Join-Path $LogDir "heartbeat.json") -Force -ErrorAction SilentlyContinue
if (-not $SkipPreflight) { & (Join-Path $PSScriptRoot "diagnose.ps1") -Strict; if ($LASTEXITCODE -ne 0) { throw "GPU/toolchain preflight failed. Use -SkipPreflight only for diagnosis." } }
$control = Start-Process -FilePath $Py -WorkingDirectory $Root -ArgumentList @("-m","aimdo5060.control_server","--profile",$ProfilePath) -PassThru
try {
    $args = @("--listen","127.0.0.1","--port","8188"); if ($DisableAimdo) { $args += "--disable-dynamic-vram" }; $args += $ExtraArgs
    $supervisor = Join-Path $Root "supervisor\target\release\aimdo5060-supervisor.exe"
    if ($NoSupervisor -or -not (Test-Path $supervisor)) { Write-Warning "Rust supervisor not found or disabled. Running ComfyUI directly."; & $Py (Join-Path $Comfy "main.py") @args }
    else { & $supervisor --heartbeat (Join-Path $LogDir "heartbeat.json") --manifest (Join-Path $LogDir "supervisor-manifest.json") --max-restarts $MaxRestarts --heartbeat-timeout $HeartbeatTimeout -- $Py (Join-Path $Comfy "main.py") @args }
} finally { Stop-Process -Id $control.Id -Force -ErrorAction SilentlyContinue }
