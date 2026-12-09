"""Hugging Face Spaces (Gradio / ZeroGPU SDK) entry point serving FastAPI + React."""

from __future__ import annotations

import os

try:
    import spaces  # type: ignore[import-not-found]  # Must be imported before torch on ZeroGPU Spaces
except ImportError:
    spaces = None

import uvicorn

from api.main import app


def _gpu_decorator(fn):  # type: ignore[no-untyped-def]
    if spaces is not None:
        return spaces.GPU(fn)
    return fn


@_gpu_decorator
def _zero_gpu_worker() -> str:
    import torch

    return f"Active device: {'CUDA (' + torch.cuda.get_device_name(0) + ')' if torch.cuda.is_available() else 'CPU'}"


try:
    import gradio as gr  # type: ignore[import-not-found]

    with gr.Blocks(title="FestivalGuard AI GPU Check") as _gpu_blocks:
        gr.Markdown("### FestivalGuard AI — ZeroGPU Health Worker")
        _check_btn = gr.Button("Check Device")
        _device_out = gr.Textbox(label="Device")
        _check_btn.click(fn=_zero_gpu_worker, outputs=_device_out)

    # Keep React SPA catch-all route last so /gradio remains reachable
    _spa_routes = [
        r for r in app.router.routes if getattr(r, "name", "") == "serve_spa"
    ]
    for _r in _spa_routes:
        app.router.routes.remove(_r)

    app = gr.mount_gradio_app(app, _gpu_blocks, path="/gradio")
    app.router.routes.extend(_spa_routes)
except ImportError:
    pass


if __name__ == "__main__":
    port = int(os.getenv("PORT", os.getenv("GRADIO_SERVER_PORT", "7860")))
    uvicorn.run(app, host="0.0.0.0", port=port)
