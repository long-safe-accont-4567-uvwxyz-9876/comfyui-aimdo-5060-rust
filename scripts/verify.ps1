[CmdletBinding()]
param([switch]$RunRust)
$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Py = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Py)) { $Py = "python" }
$env:PYTHONPATH = Join-Path $Root "runtime"
& $Py -m unittest discover -s (Join-Path $Root "tests") -v
if ($RunRust) {
    if (-not (Get-Command cargo -ErrorAction SilentlyContinue)) { throw "cargo is required for -RunRust" }
    & cargo test --manifest-path (Join-Path $Root "rust-aimdo\Cargo.toml")
    & cargo check --manifest-path (Join-Path $Root "supervisor\Cargo.toml")
}
Write-Host "Verification completed"
