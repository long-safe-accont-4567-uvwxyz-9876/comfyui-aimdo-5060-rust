[CmdletBinding()]
param([switch]$Strict)
$ErrorActionPreference = "Continue"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Py = Join-Path $Root ".venv\Scripts\python.exe"
$failures = New-Object System.Collections.Generic.List[string]
Write-Host "== OS =="
try { Get-ComputerInfo -Property WindowsProductName,WindowsVersion,OsBuildNumber | Format-List } catch { Write-Warning $_ }
Write-Host "== NVIDIA =="
if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
    nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv
    if ($LASTEXITCODE -ne 0) { $failures.Add("nvidia-smi failed") }
} else { $failures.Add("nvidia-smi not found") }
Write-Host "== Python/Torch/aimdo =="
if (Test-Path $Py) {
    & $Py -c "import sys; print(sys.version); import torch; print('torch', torch.__version__, 'cuda', torch.version.cuda, 'available', torch.cuda.is_available()); print(torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'no cuda'); print('vram_mib', int(torch.cuda.get_device_properties(0).total_memory/1024/1024) if torch.cuda.is_available() else 0); import comfy_aimdo; print('comfy_aimdo', getattr(comfy_aimdo, '__version__', 'installed'))"
    if ($LASTEXITCODE -ne 0) { $failures.Add("PyTorch or comfy-aimdo import failed") }
} else { $failures.Add("venv is missing, run bootstrap.ps1") }
Write-Host "== Rust =="
if (Get-Command rustc -ErrorAction SilentlyContinue) { rustc --version; cargo --version } else { $failures.Add("Rust is missing") }
$supervisor = Join-Path $Root "supervisor\target\release\aimdo5060-supervisor.exe"
if (Test-Path $supervisor) { Write-Host "supervisor=$supervisor" } else { Write-Warning "Build supervisor with scripts\build_rust.ps1" }
if ($failures.Count -gt 0) {
    Write-Warning ("Diagnostics found: " + ($failures -join "; "))
    if ($Strict) { exit 1 }
} else { Write-Host "Diagnostics passed" }
