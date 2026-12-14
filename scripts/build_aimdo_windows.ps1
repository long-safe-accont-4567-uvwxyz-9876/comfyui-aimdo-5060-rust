[CmdletBinding()]
param([string]$Detours = "$env:USERPROFILE\src\Detours")
$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Aimdo = Join-Path $Root "upstream\comfy-aimdo"
if (-not (Get-Command git -ErrorAction SilentlyContinue)) { throw "git is required" }
if (-not (Test-Path $Detours)) { git clone --depth=1 https://github.com/microsoft/Detours.git $Detours }
$vswhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
if (-not (Test-Path $vswhere)) { throw "Visual Studio Build Tools are required" }
$vs = & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (-not $vs) { throw "MSVC C++ workload not found" }
$vcvars = Join-Path $vs "Common7\Tools\VsDevCmd.bat"
$build = Join-Path $Root "artifacts\build-aimdo.cmd"
New-Item -ItemType Directory -Force (Join-Path $Root "artifacts") | Out-Null
$lines = @(
'@echo off',
('call "{0}" -arch=x64' -f $vcvars),
('cd /d "{0}\src"' -f $Detours),
'nmake',
('cd /d "{0}"' -f $Aimdo),
'if not exist comfy_aimdo mkdir comfy_aimdo',
('cl /LD /O2 /DAIMDO_CUDA src\*.c src-cuda\dispatch.c src-win\*.c /Isrc /Isrc-win /I"{0}\include" /FIcompiler.h /Fe:comfy_aimdo\aimdo.dll /link /LIBPATH:"{0}\lib.X64" cfgmgr32.lib dxgi.lib dxguid.lib dxcore.lib setupapi.lib detours.lib onecore.lib' -f $Detours),
'if errorlevel 1 exit /b 1',
('"{0}\.venv\Scripts\python.exe" -m build --wheel' -f $Root)
)
Set-Content -Encoding ASCII $build $lines
cmd.exe /d /c $build
Write-Host "Native aimdo build finished. Install the wheel from upstream\comfy-aimdo\dist."
