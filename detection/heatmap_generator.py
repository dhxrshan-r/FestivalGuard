"""Detection-based crowd occupancy heatmap generator."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np


class HeatmapGenerator:
    """Accumulates real person detection positions into a smoothed occupancy heatmap.

    Note: This is a detection-based occupancy heatmap, not a calibrated CSRNet density map.
    """

    def __init__(self, decay: float = 0.94, grid_size: Tuple[int, int] = (180, 320)) -> None:
        self.decay = float(decay)
        self.grid_h, self.grid_w = grid_size
        self._accumulator: Optional[np.ndarray] = None

    def reset(self) -> None:
        self._accumulator = None

    def update(
        self,
        person_detections: List[Dict[str, Any]],
        frame_width: int,
        frame_height: int,
    ) -> np.ndarray:
        """Accumulate person bottom-center detections into the occupancy grid."""
        if self._accumulator is None:
            self._accumulator = np.zeros((self.grid_h, self.grid_w), dtype=np.float32)

        self._accumulator *= self.decay

        if frame_width > 0 and frame_height > 0:
            for det in person_detections:
                x1, y1, x2, y2 = det["bbox"]
                cx = int(round(((x1 + x2) / 2.0) / float(frame_width) * (self.grid_w - 1)))
                cy = int(round((float(y2) * 0.92 + float(y1) * 0.08) / float(frame_height) * (self.grid_h - 1)))
                cx = max(0, min(cx, self.grid_w - 1))
                cy = max(0, min(cy, self.grid_h - 1))
                cv2.circle(self._accumulator, (cx, cy), radius=8, color=1.0, thickness=-1)

        return self._accumulator

    def overlay(
        self,
        frame_bgr: np.ndarray,
        alpha: float = 0.42,
    ) -> np.ndarray:
        """Apply Gaussian smoothing, JET colormap, and blend onto video frame."""
        if self._accumulator is None or float(np.max(self._accumulator)) <= 1e-4:
            return frame_bgr

        blurred = cv2.GaussianBlur(self._accumulator, (25, 25), 0)
        max_val = float(np.max(blurred))
        if max_val <= 1e-4:
            return frame_bgr

        norm = np.clip((blurred / max_val) * 255.0, 0, 255).astype(np.uint8)
        colored = cv2.applyColorMap(norm, cv2.COLORMAP_JET)
        h, w = frame_bgr.shape[:2]
        colored_resized = cv2.resize(colored, (w, h), interpolation=cv2.INTER_LINEAR)

        # Mask out near-zero occupancy areas so dark blue doesn't wash out empty regions
        mask_resized = cv2.resize(norm, (w, h), interpolation=cv2.INTER_LINEAR) > 18
        output = frame_bgr.copy()
        blended = cv2.addWeighted(frame_bgr, 1.0 - float(alpha), colored_resized, float(alpha), 0)
        output[mask_resized] = blended[mask_resized]
        return output
