"""Hugging Face Spaces (Gradio SDK) entry point serving the FastAPI + React Control Room."""

from __future__ import annotations

import os

import uvicorn

from api.main import app


if __name__ == "__main__":
    port = int(os.getenv("PORT", os.getenv("GRADIO_SERVER_PORT", "7860")))
    uvicorn.run(app, host="0.0.0.0", port=port)
