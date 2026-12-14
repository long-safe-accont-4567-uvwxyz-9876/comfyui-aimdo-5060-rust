# Stability contract

The runtime enforces bounded behavior.

- A profile sets a hard admission target and an emergency free-VRAM reserve.
- The Python guard retries only recognized out-of-memory failures and lowers tile and temporal chunk sizes a bounded number of times.
- The Rust supervisor runs ComfyUI in a child process, records exit state, and terminates a stale worker tree after the heartbeat deadline.
- The launcher keeps the control API on loopback and refuses strict startup when CUDA or the required toolchain is unavailable.

No software can guarantee that a defective NVIDIA driver, a power or thermal fault, a forced termination, or a corrupted CUDA context will never crash Windows. The design avoids pretending that an in-process retry can repair a poisoned CUDA context. It restarts the worker and preserves the host OS as the recovery boundary.

The high-resolution profile is an offline, low-VRAM experiment. A smaller stream profile and a tiled upscale pass are the safe fallback when the model cannot fit in the available RAM, VRAM, or disk bandwidth.
