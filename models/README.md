# Model placement

Place licensed MiniMax H3 checkpoints in the normal ComfyUI model folders under `upstream/ComfyUI/models` or configure `extra_model_paths.yaml`.

Recommended order for an 8 GiB laptop GPU is a quantized/pruned DiT, a quantized text encoder, and CPU/disk offload for both the video and audio VAE. The exact filenames and formats change between H3 FL2VA and Ref2VA releases, so the kit intentionally does not guess or download weights.

The model's license and checksums must be reviewed before use. The source kit contains no model weights.
