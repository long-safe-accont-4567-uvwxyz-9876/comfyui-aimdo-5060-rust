# aimdo5060-kit

Windows 11 runtime kit for ComfyUI, `comfy-aimdo`, and MiniMax H3 on an RTX 5060 Laptop class GPU with 8 GiB VRAM.

This package keeps the official ComfyUI and `comfy-aimdo` source snapshots and adds a Rust worker supervisor, memory diagnostics, bounded OOM retries, local health endpoints, Windows build scripts, and two profiles. Rust supervises the CUDA worker. It does not replace the CUDA Driver VMM implementation inside `comfy-aimdo`.

## Included

- `upstream/ComfyUI` at commit `30764800f2e3f7459de852f2e9230c7beae1b386`, with `comfy-aimdo==0.6.2` pinned.
- `upstream/comfy-aimdo` at commit `8d6077b58333d651ea46cef4ab880a8adb7ac9ce`.
- `runtime/aimdo5060` for local diagnostics, admission checks, retries, heartbeats, and `127.0.0.1:8189` control endpoints.
- `upstream/ComfyUI/custom_nodes/ComfyUI-AIMDO5060` adds ComfyUI nodes for live memory status, adaptive video planning, allocator flushing, and a local metrics panel.
- `supervisor` for bounded worker restarts and stale-heartbeat termination.
- `profiles/rtx5060_8gb_h3_stream_safe.toml` for the first smoke test.
- `profiles/rtx5060_8gb_h3_1k.toml` for an experimental 1K-class offline profile.
- `scripts` for Python, Rust, MSVC, Detours, and launch setup.

## Windows quick start

```powershell
Set-Location C:\path\to\aimdo5060-kit
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\bootstrap.ps1 -InstallMissing
.\scripts\diagnose.ps1
.\scripts\build_rust.ps1 -InstallRust
.\scripts\verify.ps1 -RunRust
.\scripts\run_h3.ps1 -Profile profiles\rtx5060_8gb_h3_stream_safe.toml
```

After a stable short run, try the 1K profile.

```powershell
.\scripts\run_h3.ps1 -Profile profiles\rtx5060_8gb_h3_1k.toml
```

Use `-DisableAimdo` as a diagnostic fallback after a CUDA illegal-access or driver-reset event. Do not disable Windows TDR to conceal a hang.

## H3 limits

The H3 DiT, text encoder, video VAE, and audio VAE together are far larger than 8 GiB. Paging can use system RAM or disk, but it cannot promise real-time 1K video. The stream profile starts at 448x256. The 1K profile uses 1280x768, temporal and spatial tiling, CPU VAE, and bounded retries. If it does not fit, generate a small stream and run a tiled upscale pass.

Model weights are intentionally excluded. Use a licensed INT8, FP8, or other quantized H3 checkpoint and review its license before use.

## Local endpoints

The control service binds only to `127.0.0.1:8189`.

- `GET /v1/health`
- `GET /v1/metrics`
- `GET /v1/config`
- `POST /v1/cancel`

ComfyUI remains on `127.0.0.1:8188`. No telemetry or remote upload is added.

## Validation

Python tests pass in the build container. The container has no Windows, NVIDIA GPU, CUDA, MSVC, or Rust compiler, so RTX 5060 native DLL behavior, H3 throughput, and driver stability still require validation on the target laptop.

See `LICENSES.md` for upstream licensing.
