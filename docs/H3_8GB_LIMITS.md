# MiniMax H3 on an 8 GiB laptop GPU

MiniMax H3 open weights contain a large DiT, text encoder, video VAE, and audio VAE. The official local target is around one megapixel with a 768-pixel short edge. The model files and both VAEs together are far larger than 8 GiB. Dynamic paging can make this executable by keeping weights in system RAM or disk, but it cannot make the workload real-time.

This kit therefore separates two goals.

- The stream-safe profile starts at 448x256 and keeps temporal chunks small.
- The 1K-class profile uses 1280x768, spatial tiling, temporal chunking, CPU VAE, and bounded retries. It is an experimental offline mode. If it cannot fit, generate at 448x256 or 1024x576 and run a tiled upscale pass.

Use INT8/FP8 or an appropriately quantized H3 checkpoint that is licensed for your use. Do not put model weights in this repository. An H3 checkpoint that needs more than the available RAM or disk bandwidth will remain slow even when VRAM paging succeeds.
