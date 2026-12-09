"""CSRNet dense crowd estimation (optional, load-verified).

Architecture mirrors `notebooks/FestivalGuard_Model_Building_and_Evaluation.ipynb`
(lightweight variant) so existing checkpoints in `models/` load with
``strict=True``. Training preprocessing (verified from the notebook dataset):
resize to 384x256 (W x H), RGB /255, ImageNet normalization; prediction is
the sum of the 1/8-resolution density map.

Status is explicit: if the checkpoint is missing/corrupt the detector reports
``loaded=False`` with the error and callers must fall back to YOLO counting.
No density value is ever fabricated.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import cv2
import numpy as np

logger = logging.getLogger(__name__)


def _make_conv_block(in_ch: int, out_ch: int, dilation: int = 1):
    import torch.nn as nn

    return nn.Sequential(
        nn.Conv2d(in_ch, out_ch, kernel_size=3, padding=dilation, dilation=dilation),
        nn.ReLU(inplace=True),
    )


def build_csrnet(lightweight: bool = True):
    """Build the CSRNet defined in the training notebook."""
    import torch.nn as nn
    import torch.nn.functional as F

    class CSRNet(nn.Module):
        def __init__(self, lightweight: bool = True) -> None:
            super().__init__()
            c1, c2, c3, c4 = (32, 64, 128, 128) if lightweight else (64, 128, 256, 512)
            self.frontend = nn.Sequential(
                _make_conv_block(3, c1),
                _make_conv_block(c1, c1),
                nn.MaxPool2d(2, 2),
                _make_conv_block(c1, c2),
                _make_conv_block(c2, c2),
                nn.MaxPool2d(2, 2),
                _make_conv_block(c2, c3),
                _make_conv_block(c3, c3),
                nn.MaxPool2d(2, 2),
                _make_conv_block(c3, c4),
                _make_conv_block(c4, c4),
            )
            b1, b2 = (128, 64) if lightweight else (512, 256)
            self.backend = nn.Sequential(
                _make_conv_block(c4, b1, dilation=2),
                _make_conv_block(b1, b1, dilation=2),
                _make_conv_block(b1, b2, dilation=2),
                _make_conv_block(b2, 64, dilation=2),
            )
            self.output_layer = nn.Conv2d(64, 1, kernel_size=1)

        def forward(self, x):
            x = self.frontend(x)
            x = self.backend(x)
            return F.relu(self.output_layer(x))

    return CSRNet(lightweight=lightweight)


_IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
_IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


class CSRNetDetector:
    """Lazy CSRNet loader + density/count estimation for a single frame."""

    def __init__(
        self,
        weights_path: Optional[Path] = None,
        device: str = "cpu",
        input_size: Tuple[int, int] = (384, 256),  # (W, H), as trained
    ) -> None:
        from config import MODELS_DIR

        self.weights_path = Path(weights_path) if weights_path else (
            MODELS_DIR / "csrnet_shanghaitech_best.pth"
        )
        self.device = device if device in ("cpu", "cuda") else "cpu"
        self.input_size = input_size
        self._model = None
        self._load_attempted = False
        self.status: Dict[str, Any] = {
            "loaded": False,
            "model_name": self.weights_path.name,
            "path": str(self.weights_path),
            "error": None,
            "device": self.device,
        }

    def load(self) -> bool:
        if self._model is not None:
            return True
        if self._load_attempted and self._model is None:
            return False
        self._load_attempted = True
        try:
            import torch

            if not self.weights_path.exists():
                self.status["error"] = f"Weights not found: {self.weights_path}"
                logger.warning(self.status["error"])
                return False
            model = build_csrnet(lightweight=True)
            state = torch.load(
                str(self.weights_path), map_location="cpu", weights_only=True
            )
            model.load_state_dict(state, strict=True)
            model.to(self.device)
            model.eval()
            self._model = model
            self.status["loaded"] = True
            self.status["error"] = None
            logger.info("CSRNet loaded: %s (%s)", self.weights_path, self.device)
            return True
        except Exception as exc:  # noqa: BLE001
            self.status["loaded"] = False
            self.status["error"] = f"{type(exc).__name__}: {exc}"
            logger.warning("CSRNet unavailable: %s", self.status["error"])
            self._model = None
            return False

    def estimate(self, frame_bgr: np.ndarray) -> Dict[str, Any]:
        """Return estimated count + density map for one BGR frame.

        Returns ``available=False`` with the load error when unavailable —
        never a substituted/fabricated count.
        """
        if frame_bgr is None or getattr(frame_bgr, "size", 0) == 0:
            return {"available": False, "error": "empty frame", "estimated_count": None}
        if not self.load():
            return {
                "available": False,
                "error": self.status.get("error") or "model not loaded",
                "estimated_count": None,
            }
        import torch

        w, h = self.input_size
        resized = cv2.resize(frame_bgr, (w, h))
        rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
        tensor = torch.from_numpy(
            ((rgb - _IMAGENET_MEAN) / _IMAGENET_STD).transpose(2, 0, 1)
        ).unsqueeze(0)
        with torch.no_grad():
            out = self._model(tensor.to(self.device)).cpu().numpy()[0, 0]
        count = float(out.sum())
        if not np.isfinite(count):
            return {"available": False, "error": "non-finite CSRNet output", "estimated_count": None}
        return {
            "available": True,
            "estimated_count": round(count, 2),
            "density_map": out,  # internal only; stripped before telemetry
            "model_name": self.weights_path.name,
            "device": self.device,
            "note": "Experimental dense estimate; accuracy only as measured in "
            "docs/model_evaluation.md (ShanghaiTech). Not a calibrated safety count.",
        }

    def density_overlay(
        self, frame_bgr: np.ndarray, density_map: np.ndarray, alpha: float = 0.45
    ) -> np.ndarray:
        """Blend a CSRNet density map (1/8 res) as a JET heatmap overlay."""
        h, w = frame_bgr.shape[:2]
        resized = cv2.resize(density_map, (w, h))
        norm = cv2.normalize(resized, None, 0, 255, cv2.NORM_MINMAX)
        heat = cv2.applyColorMap(norm.astype(np.uint8), cv2.COLORMAP_JET)
        return cv2.addWeighted(frame_bgr, 1.0 - alpha, heat, alpha, 0)
