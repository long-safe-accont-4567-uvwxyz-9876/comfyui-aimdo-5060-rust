# rust-aimdo-core

This is the Rust replacement core requested for the aimdo rewrite. It owns page budgeting, LRU eviction, pin/unpin state, residency reporting, and deterministic unit tests.

The core exposes a small `rust_aimdo_*` C ABI for the adapter. The native ComfyUI integration still needs a Windows CUDA VMM adapter and a compatibility ABI for every function used by `comfy_aimdo.control`, `model_vbar`, `host_buffer`, and the PyTorch allocator hook. The current kit does not claim that this small core can be copied over `aimdo.dll` today. The adapter is kept separate so a policy change cannot corrupt a CUDA context.

Build the policy core on Windows with `cargo test --manifest-path rust-aimdo/Cargo.toml`. The next implementation step is to connect `cuda-vmm` to `cuMemAddressReserve`, `cuMemCreate`, `cuMemMap`, and `cuMemUnmap`, then expose the upstream ABI only after ComfyUI integration tests pass.
