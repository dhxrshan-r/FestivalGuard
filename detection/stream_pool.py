"""Bounded multi-camera stream worker pool for concurrent monitoring.

Each pooled worker owns an isolated VideoProcessor + ModelManager so ByteTrack
tracker state and temporal persistence timers never leak across cameras.
Concurrency is bounded by ``FESTIVALGUARD_MAX_ACTIVE_STREAMS`` (default 2)
to protect 8 GB RAM / CPU hosts from OOM or CPU thrashing.
"""

from __future__ import annotations

import os
import threading
from typing import Any, Dict, List, Optional, Tuple

from core.model_manager import ModelManager
from detection.video_processor import VideoProcessor
from utils.database import DatabaseManager


class StreamPool:
    """Manages up to ``max_streams`` concurrent camera VideoProcessor workers."""

    def __init__(
        self,
        db: DatabaseManager,
        max_streams: Optional[int] = None,
    ) -> None:
        self.db = db
        default_cap = int(os.getenv("FESTIVALGUARD_MAX_ACTIVE_STREAMS", "2") or 2)
        self.max_streams = max(1, min(8, max_streams if max_streams is not None else default_cap))
        self._lock = threading.RLock()
        self._workers: Dict[str, VideoProcessor] = {}
        self._labels: Dict[str, str] = {}

    def active_count(self) -> int:
        with self._lock:
            return sum(1 for w in self._workers.values() if w.is_running)

    def get_worker(self, camera_id: str) -> Optional[VideoProcessor]:
        with self._lock:
            return self._workers.get(camera_id)

    def start_stream(
        self,
        camera_id: str,
        camera_name: str,
        source: Any,
        source_label: str,
        is_live: bool = False,
    ) -> Tuple[bool, str]:
        """Start or restart a pooled camera worker within the concurrency cap."""
        with self._lock:
            existing = self._workers.get(camera_id)
            if existing is None or not existing.is_running:
                if self.active_count() >= self.max_streams:
                    return (
                        False,
                        f"Active stream limit reached ({self.max_streams} concurrent streams). "
                        "Stop another pooled stream first.",
                    )
            if existing is not None:
                existing.stop()

            settings = dict(self.db.load_all_settings())
            settings["camera_name"] = camera_name
            zones = self.db.load_zones()
            worker = VideoProcessor(
                db=self.db,
                model_manager=ModelManager(),
                settings=settings,
                zones=zones,
            )
            ok, msg = worker.start(source, source_label, is_live=is_live)
            if not ok:
                return False, msg
            self._workers[camera_id] = worker
            self._labels[camera_id] = camera_name
            return True, msg

    def stop_stream(self, camera_id: str) -> bool:
        with self._lock:
            worker = self._workers.pop(camera_id, None)
            self._labels.pop(camera_id, None)
        if worker is None:
            return False
        worker.stop()
        return True

    def stop_all(self) -> None:
        with self._lock:
            workers = list(self._workers.values())
            self._workers.clear()
            self._labels.clear()
        for w in workers:
            w.stop()

    def update_configuration(
        self,
        settings: Optional[Dict[str, Any]] = None,
        zones: Optional[List[Dict[str, Any]]] = None,
    ) -> None:
        with self._lock:
            workers = list(self._workers.items())
        for _cam_id, worker in workers:
            merged = dict(settings or {})
            merged.pop("camera_name", None)
            worker.update_configuration(merged, zones=zones)

    def summary(self) -> Dict[str, Any]:
        with self._lock:
            items = list(self._workers.items())
            labels = dict(self._labels)
        streams: List[Dict[str, Any]] = []
        active = 0
        for cam_id, worker in items:
            snap = worker.get_snapshot()
            snap.pop("frame_rgb", None)
            if snap.get("is_running"):
                active += 1
            tel = snap.get("telemetry") or {}
            streams.append(
                {
                    "camera_id": cam_id,
                    "camera_name": labels.get(cam_id, cam_id),
                    "status": snap.get("status", "Offline"),
                    "is_running": bool(snap.get("is_running")),
                    "source_label": snap.get("source_label"),
                    "processing_fps": snap.get("processing_fps", 0.0),
                    "last_inference_ms": snap.get("last_inference_ms", 0.0),
                    "people_count": tel.get("people_count", 0),
                    "risk_level": (tel.get("risk") or {}).get("risk_level", "Low"),
                    "processed_frames": snap.get("processed_frames", 0),
                }
            )
        return {
            "active_count": active,
            "max_active_streams": self.max_streams,
            "streams": streams,
        }
