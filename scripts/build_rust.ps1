[CmdletBinding()]
param([switch]$InstallRust, [switch]$RunTests)
$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
if (-not (Get-Command rustup -ErrorAction SilentlyContinue)) {
    if (-not $InstallRust) { throw "rustup is missing. Re-run with -InstallRust or install rustup-init.exe from rust-lang.org." }
    winget install --id Rustlang.Rustup --exact --accept-source-agreements --accept-package-agreements
    $cargoBin = Join-Path $env:USERPROFILE ".cargo\bin"
    if (Test-Path $cargoBin) { $env:Path = "$cargoBin;$env:Path" }
}
if (-not (Get-Command rustup -ErrorAction SilentlyContinue)) { throw "rustup was installed but is not visible in this PowerShell session. Open a new PowerShell window and rerun." }
& rustup toolchain install stable-x86_64-pc-windows-msvc
& rustup default stable-x86_64-pc-windows-msvc
& rustup target add x86_64-pc-windows-msvc
& cargo fmt --manifest-path (Join-Path $Root "rust-aimdo\Cargo.toml") -- --check
& cargo build --release --manifest-path (Join-Path $Root "supervisor\Cargo.toml")
if ($RunTests) {
    & cargo test --manifest-path (Join-Path $Root "rust-aimdo\Cargo.toml")
}
Write-Host "Built $Root\supervisor\target\release\aimdo5060-supervisor.exe"
