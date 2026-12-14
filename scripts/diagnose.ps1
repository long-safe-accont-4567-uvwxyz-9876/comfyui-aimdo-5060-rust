[CmdletBinding()]
param()
$ErrorActionPreference = "Continue"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Py = Join-Path $Root ".venv\Scripts\python.exe"
Write-Host "== OS =="; Get-ComputerInfo -Property WindowsProductName,WindowsVersion,OsBuildNumber | Format-List
Write-Host "== NVIDIA =="; if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) { nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv } else { Write-Warning "nvidia-smi not found" }
Write-Host "== Python/Torch/aimdo =="
if (Test-Path $Py) { & $Py -c "import sys; print(sys.version); import torch; print('torch', torch.__version__, 'cuda', torch.version.cuda, 'available', torch.cuda.is_available()); print(torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'no cuda'); import comfy_aimdo; print('comfy_aimdo', getattr(comfy_aimdo, '__version__', 'installed'))" } else { Write-Warning "venv is missing, run bootstrap.ps1" }
Write-Host "== Rust =="; if (Get-Command rustc -ErrorAction SilentlyContinue) { rustc --version; cargo --version } else { Write-Warning "Rust is missing" }
