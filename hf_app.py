"""Hugging Face Spaces (Gradio / ZeroGPU SDK) entry point serving FastAPI + React."""

from __future__ import annotations

import os

os.environ.setdefault("GRADIO_SSR_MODE", "false")

try:
    import spaces  # type: ignore[import-not-found]  # Must be imported before torch on ZeroGPU Spaces

    # Background FastAPI worker threads lack ZeroGPU request context, so keep them on CPU
    # while the /gradio endpoint below uses @spaces.GPU directly.
    os.environ.setdefault("FESTIVALGUARD_DEVICE", "cpu")
except ImportError:
    spaces = None

import uvicorn

from api.main import app

def _gpu_decorator(fn):  # type: ignore[no-untyped-def]
    if spaces is not None:
        return spaces.GPU(fn)
    return fn

@_gpu_decorator
def _zero_gpu_analyze(image_bgr):  # type: ignore[no-untyped-def]
    """Run YOLOv8n detection on ZeroGPU when invoked from /gradio."""
    import torch

    if image_bgr is None:
        return None, "Upload a frame to run ZeroGPU inference."
    from ultralytics import YOLO
    from config import MODELS_DIR, YOLO_DETECTION_MODEL

    device = "cuda" if torch.cuda.is_available() else "cpu"
    model_path = MODELS_DIR / YOLO_DETECTION_MODEL
    model = YOLO(str(model_path) if model_path.exists() else YOLO_DETECTION_MODEL)
    res = model.predict(source=image_bgr, conf=0.35, imgsz=640, device=device, verbose=False)[0]
    annotated = res.plot()
    people = sum(1 for c in res.boxes.cls.tolist() if int(c) == 0) if res.boxes is not None else 0
    return annotated, f"Device: {device.upper()} | Detected people: {people}"


try:
    import gradio as gr  # type: ignore[import-not-found]

    with gr.Blocks(title="FestivalGuard AI — ZeroGPU") as _gpu_blocks:
        gr.Markdown(
            "### FestivalGuard AI — ZeroGPU Frame Inspector\n"
            "For the full **React Control Room** (live video, zones, incidents, PDF reports), open `/`."
        )
        with gr.Row():
            _img_in = gr.Image(type="numpy", label="Input Frame")
            _img_out = gr.Image(type="numpy", label="YOLOv8n Annotated Output")
        _status_out = gr.Textbox(label="ZeroGPU Inference Summary")
        _run_btn = gr.Button("Analyze Frame on ZeroGPU", variant="primary")
        _run_btn.click(fn=_zero_gpu_analyze, inputs=_img_in, outputs=[_img_out, _status_out])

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
    # Always bind to HF Spaces app_port (7860); ZeroGPU/Gradio internal proxy uses 7861
    print(
        f"Starting Uvicorn on 0.0.0.0:7860 (env PORT={os.getenv('PORT')}, "
        f"GRADIO_SERVER_PORT={os.getenv('GRADIO_SERVER_PORT')})",
        flush=True,
    )
    uvicorn.run(app, host="0.0.0.0", port=7860)
