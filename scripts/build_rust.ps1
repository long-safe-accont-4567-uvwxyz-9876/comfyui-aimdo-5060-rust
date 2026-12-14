[CmdletBinding()]
param([switch]$InstallRust)
$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
if (-not (Get-Command rustup -ErrorAction SilentlyContinue)) {
    if (-not $InstallRust) { throw "rustup is missing. Re-run with -InstallRust or install rustup-init.exe from rust-lang.org." }
    winget install --id Rustlang.Rustup --exact --accept-source-agreements --accept-package-agreements
}
& rustup toolchain install stable-x86_64-pc-windows-msvc
& rustup default stable-x86_64-pc-windows-msvc
& cargo build --release --manifest-path (Join-Path $Root "supervisor\Cargo.toml")
Write-Host "Built $Root\supervisor\target\release\aimdo5060-supervisor.exe"
