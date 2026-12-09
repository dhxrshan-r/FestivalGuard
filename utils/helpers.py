"""Utility helper functions for FestivalGuard AI."""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Optional, Sequence, Tuple
import uuid

import cv2
import numpy as np

from config import BASE_DIR, SNAPSHOTS_DIR

logger = logging.getLogger(__name__)


def now_iso() -> str:
    """Return current local timestamp formatted as YYYY-MM-DD HH:MM:SS."""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def format_video_timestamp(seconds: Optional[float]) -> str:
    """Format elapsed seconds into HH:MM:SS or MM:SS string."""
    if seconds is None or seconds < 0:
        return "00:00"
    total_sec = int(round(seconds))
    hours, rem = divmod(total_sec, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def hex_to_bgr(hex_color: str) -> Tuple[int, int, int]:
    """Convert hex color (#RRGGBB) to OpenCV BGR tuple."""
    clean = hex_color.lstrip("#")
    if len(clean) != 6:
        return (59, 130, 246)[::-1]
    r = int(clean[0:2], 16)
    g = int(clean[2:4], 16)
    b = int(clean[4:6], 16)
    return (b, g, r)


def compute_linear_trend(
    values: Sequence[float],
    window: int = 12,
    slope_threshold: float = 0.08,
) -> Tuple[str, float]:
    """Estimate a lightweight linear regression trend over recent observations.

    Note: This is a simple heuristic trend indicator, not a validated emergency forecast.
    """
    if len(values) < 4:
        return "Stable", 0.0
    recent = np.asarray(values[-window:], dtype=np.float64)
    if np.allclose(recent, recent[0]):
        return "Stable", 0.0
    x = np.arange(len(recent), dtype=np.float64)
    slope, _ = np.polyfit(x, recent, 1)
    if slope > slope_threshold:
        return "Increasing", float(slope)
    if slope < -slope_threshold:
        return "Decreasing", float(slope)
    return "Stable", float(slope)


def save_snapshot(frame_bgr: np.ndarray, prefix: str = "incident") -> Optional[str]:
    """Save a BGR frame as a JPEG snapshot and return its relative path."""
    if frame_bgr is None or frame_bgr.size == 0:
        return None
    try:
        SNAPSHOTS_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        short_id = uuid.uuid4().hex[:6]
        safe_prefix = "".join(c if c.isalnum() or c in "-_" else "_" for c in prefix)
        filename = f"{safe_prefix}_{stamp}_{short_id}.jpg"
        filepath = SNAPSHOTS_DIR / filename

        # Resize large snapshots slightly to conserve disk & PDF memory
        h, w = frame_bgr.shape[:2]
        output = frame_bgr
        if w > 960:
            scale = 960.0 / float(w)
            output = cv2.resize(frame_bgr, (960, max(1, int(h * scale))))

        ok = cv2.imwrite(str(filepath), output, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
        if not ok:
            logger.warning("cv2.imwrite failed for snapshot %s", filepath)
            return None
        try:
            return str(filepath.relative_to(BASE_DIR)).replace("\\", "/")
        except ValueError:
            return str(filepath)
    except Exception as exc:
        logger.exception("Failed to save incident snapshot: %s", exc)
        return None


def resolve_project_path(path_str: Optional[str]) -> Optional[Path]:
    """Resolve a stored relative or absolute project path."""
    if not path_str:
        return None
    p = Path(path_str)
    if not p.is_absolute():
        p = BASE_DIR / p
    return p


def cleanup_temp_file(path_str: Optional[str]) -> None:
    """Safely remove a temporary file if it exists."""
    if not path_str:
        return
    try:
        p = Path(path_str)
        if p.exists() and p.is_file():
            p.unlink()
    except Exception as exc:
        logger.warning("Could not remove temp file %s: %s", path_str, exc)
