# Windows build and recovery notes

## Toolchain

1. Install Windows 11, a current NVIDIA driver, Git, Python 3.12, Rustup, and Visual Studio Build Tools.
2. In Visual Studio Installer select the Desktop C++ workload, MSVC v143, Windows 11 SDK, and CMake tools.
3. Run `scripts/bootstrap.ps1 -InstallMissing` from PowerShell. Use `-TorchIndexUrl https://download.pytorch.org/whl/cu130` when your selected PyTorch build requires CUDA 13.
4. Run `scripts/diagnose.ps1 -Strict` and check that `torch.cuda.is_available()` is `True` and the device is the RTX 5060.
5. Run `scripts/build_rust.ps1 -InstallRust -RunTests`.
6. The optional `scripts/build_aimdo_windows.ps1` compiles the vendored native DLL with Microsoft Detours and then builds a wheel. The prebuilt `comfy-aimdo==0.6.2` wheel is the simpler path.

The native aimdo library is C/CUDA and uses the CUDA Driver VMM API. Rust is used for the worker supervisor and policy core. It does not silently replace the CUDA allocator until the Windows ABI adapter has passed integration tests.

## Launch

Start with the conservative stream profile. The launcher runs a strict preflight and refuses to start when CUDA, PyTorch, or the Rust toolchain is missing.

```powershell
Set-Location C:\path\to\aimdo5060-kit
.\scripts\run_h3.ps1 -Profile profiles\rtx5060_8gb_h3_stream_safe.toml
```

After a stable short run, try the 1K-class profile.

```powershell
.\scripts\run_h3.ps1 -Profile profiles\rtx5060_8gb_h3_1k.toml
```

If a driver reset or illegal CUDA access occurs, rerun once with `-DisableAimdo`. This is a diagnostic fallback to ComfyUI's legacy memory path. Do not disable Windows TDR to hide a hang. `-SkipPreflight` is reserved for diagnosis.

## Local API

The local control service binds to `127.0.0.1:8189` and has no internet or telemetry path.

- `GET /v1/health` returns a CUDA/RAM snapshot.
- `GET /v1/metrics` returns the latest local counters.
- `GET /v1/config` returns the loaded profile.
- `POST /v1/cancel` sets a cancellation flag for an integrating worker.
- `GET /v1/jobs` and `POST /v1/jobs` provide a small UI-safe job state bridge.
- `POST /v1/jobs/<id>/cancel` cancels one tracked job.
- `GET /v1/events?once=1` returns one Server-Sent Events snapshot. Without `once=1` it emits five one-second snapshots.
- `POST /v1/profile` switches between TOML profiles in the configured profiles directory.

The ComfyUI server remains on `127.0.0.1:8188`.
