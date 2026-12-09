"""Model loading, device detection, and caching for Ultralytics YOLOv8 models."""

from __future__ import annotations

import logging
import os
import shutil
from pathlib import Path
from typing import Any, Dict, Optional

import torch

from config import BASE_DIR, MODELS_DIR, YOLO_DETECTION_MODEL, YOLO_POSE_MODEL

logger = logging.getLogger(__name__)


def detect_inference_device() -> str:
    """Select inference device, honoring FESTIVALGUARD_DEVICE or CUDA availability."""
    forced = os.getenv("FESTIVALGUARD_DEVICE", "").strip().lower()
    if forced in ("cpu", "cuda"):
        return forced
    try:
        if torch.cuda.is_available():
            return "cuda"
    except Exception as exc:
        logger.warning("CUDA availability check failed: %s", exc)
    return "cpu"


def resolve_model_path(model_filename: str) -> Path:
    """Resolve model path inside models/ directory, or root fallback."""
    target = MODELS_DIR / model_filename
    if target.exists():
        return target
    root_copy = BASE_DIR / model_filename
    if root_copy.exists():
        try:
            shutil.move(str(root_copy), str(target))
            return target
        except Exception:
            return root_copy
    return target


class ModelManager:
    """Manages YOLOv8n detection and YOLOv8n-Pose model loading and status."""

    def __init__(self) -> None:
        self.device = detect_inference_device()
        self.det_model: Any = None
        self.pose_model: Any = None
        self.det_status: Dict[str, Any] = {
            "loaded": False,
            "model_name": YOLO_DETECTION_MODEL,
            "path": str(resolve_model_path(YOLO_DETECTION_MODEL)),
            "error": None,
        }
        self.pose_status: Dict[str, Any] = {
            "loaded": False,
            "model_name": YOLO_POSE_MODEL,
            "path": str(resolve_model_path(YOLO_POSE_MODEL)),
            "error": None,
        }

    def load_detection_model(self) -> Optional[Any]:
        """Load pretrained YOLOv8n detection model once."""
        if self.det_model is not None:
            return self.det_model
        self.det_model, self.det_status = self._load_yolo(YOLO_DETECTION_MODEL)
        return self.det_model

    def load_pose_model(self) -> Optional[Any]:
        """Load pretrained YOLOv8n-Pose model once."""
        if self.pose_model is not None:
            return self.pose_model
        self.pose_model, self.pose_status = self._load_yolo(YOLO_POSE_MODEL)
        return self.pose_model

    def _load_yolo(self, model_filename: str) -> tuple[Optional[Any], Dict[str, Any]]:
        status: Dict[str, Any] = {
            "loaded": False,
            "model_name": model_filename,
            "path": str(resolve_model_path(model_filename)),
            "error": None,
        }
        try:
            from ultralytics import YOLO
        except ImportError as exc:
            msg = f"Ultralytics library is missing: {exc}"
            logger.error(msg)
            status["error"] = msg
            return None, status

        target_path = resolve_model_path(model_filename)
        try:
            # If weights exist locally in models/, load directly; otherwise pass name to auto-download
            load_arg = str(target_path) if target_path.exists() else model_filename
            model = YOLO(load_arg)
            # If downloaded to CWD by ultralytics, relocate into models/
            cwd_file = BASE_DIR / model_filename
            if cwd_file.exists() and not target_path.exists():
                try:
                    shutil.move(str(cwd_file), str(target_path))
                except Exception:
                    pass
            status["loaded"] = True
            status["path"] = str(target_path if target_path.exists() else load_arg)
            logger.info("Loaded model %s on %s", model_filename, self.device)
            return model, status
        except Exception as exc:
            msg = (
                f"Failed to load or download {model_filename}. "
                f"Place {model_filename} manually in '{MODELS_DIR}' if offline. Error: {exc}"
            )
            logger.error(msg)
            status["error"] = msg
            return None, status

    def reset_trackers(self) -> None:
        """Reset Ultralytics ByteTrack state when switching or restarting streams."""
        for model in (self.det_model, self.pose_model):
            if model is None:
                continue
            try:
                predictor = getattr(model, "predictor", None)
                trackers = getattr(predictor, "trackers", None) if predictor else None
                if trackers:
                    for trk in trackers:
                        if hasattr(trk, "reset"):
                            trk.reset()
            except Exception as exc:
                logger.debug("Tracker reset skipped: %s", exc)

    def get_health_summary(self) -> Dict[str, Any]:
        return {
            "device": self.device,
            "cuda_available": self.device == "cuda",
            "detection_model": dict(self.det_status),
            "pose_model": dict(self.pose_status),
        }
