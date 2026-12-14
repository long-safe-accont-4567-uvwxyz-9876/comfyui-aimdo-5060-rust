[CmdletBinding()]
param([switch]$InstallMissing,[string]$Python = "python",[string]$TorchIndexUrl = "https://download.pytorch.org/whl/cu128")
$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Comfy = Join-Path $Root "upstream\ComfyUI"
$Venv = Join-Path $Root ".venv"
function Require-Command([string]$Name) { if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) { throw "Missing command: $Name" } }
function Winget-Install([string]$Id) {
    if (-not $InstallMissing) { return }
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) { throw "winget is required to install $Id" }
    & winget install --id $Id --exact --accept-source-agreements --accept-package-agreements
}
if ($InstallMissing) {
    Winget-Install "Git.Git"
    Winget-Install "Python.Python.3.12"
    Winget-Install "Rustlang.Rustup"
    Write-Host "Install Visual Studio Build Tools separately with MSVC v143, Windows 11 SDK, and C++ CMake tools."
}
Require-Command $Python; Require-Command git
Write-Host (& $Python --version)
if (-not (Test-Path $Venv)) { & $Python -m venv $Venv }
$Py = Join-Path $Venv "Scripts\python.exe"
& $Py -m pip install --upgrade pip setuptools wheel
# RTX 50 class GPUs need CUDA 12.8+ wheels. Leave the PyTorch version unpinned.
& $Py -m pip install --upgrade torch torchvision --index-url $TorchIndexUrl
& $Py -m pip install --upgrade -r (Join-Path $Comfy "requirements.txt")
& $Py -m pip install --upgrade (Join-Path $Root "runtime")
Write-Host "Environment ready. Run scripts\diagnose.ps1 -Strict and scripts\build_rust.ps1 -RunTests."
