"""Hugging Face Spaces (Gradio / ZeroGPU SDK) entry point serving FastAPI + React."""

from __future__ import annotations

import os

try:
    import spaces  # type: ignore[import-not-found]  # Must be imported before torch on ZeroGPU Spaces

    @spaces.GPU
    def _zero_gpu_worker() -> str:
        import torch

        return "cuda" if torch.cuda.is_available() else "cpu"
except ImportError:
    pass

import uvicorn

from api.main import app


if __name__ == "__main__":
    port = int(os.getenv("PORT", os.getenv("GRADIO_SERVER_PORT", "7860")))
    uvicorn.run(app, host="0.0.0.0", port=port)
