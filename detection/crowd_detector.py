"""YOLOv8n crowd person detection, tracking, and obstruction detection."""

from __future__ import annotations

import logging
from collections import deque
from typing import Any, Deque, Dict, List, Optional

import cv2
import numpy as np

from config import COCO_OBSTRUCTION_CLASSES, COCO_PERSON_CLASS_ID
from utils.helpers import compute_linear_trend

logger = logging.getLogger(__name__)


class CrowdDetector:
    """Runs YOLOv8n inference for person counting, tracking, and obstruction detection."""

    def __init__(self, max_history: int = 300) -> None:
        self.peak_count: int = 0
        self.total_count_sum: int = 0
        self.frame_samples: int = 0
        self.count_history: Deque[int] = deque(maxlen=max_history)
        self._target_classes = [COCO_PERSON_CLASS_ID] + list(
            COCO_OBSTRUCTION_CLASSES.keys()
        )
        # Anonymous, session-local tracking accounting (ByteTrack IDs).
        self._seen_track_ids: set = set()
        self._active_track_ids: set = set()
        self.entry_count: int = 0
        self.exit_count: int = 0

    def reset(self) -> None:
        self.peak_count = 0
        self.total_count_sum = 0
        self.frame_samples = 0
        self.count_history.clear()
        self._seen_track_ids.clear()
        self._active_track_ids.clear()
        self.entry_count = 0
        self.exit_count = 0

    def detect(
        self,
        model: Any,
        frame_bgr: np.ndarray,
        conf_threshold: float = 0.35,
        imgsz: int = 416,
        device: str = "cpu",
        use_tracking: bool = True,
    ) -> Dict[str, Any]:
        """Run YOLOv8n detection (and optional ByteTrack tracking) on a frame."""
        if model is None or frame_bgr is None or frame_bgr.size == 0:
            return {
                "person_detections": [],
                "object_detections": [],
                "person_count": 0,
                "peak_count": self.peak_count,
                "avg_count": self.average_count,
                "trend_label": "Stable",
                "trend_slope": 0.0,
                "unique_tracked_count": len(self._seen_track_ids),
                "entry_count": self.entry_count,
                "exit_count": self.exit_count,
                "active_track_ids": sorted(self._active_track_ids),
            }

        results = None
        if use_tracking:
            try:
                results = model.track(
                    source=frame_bgr,
                    persist=True,
                    tracker="bytetrack.yaml",
                    conf=float(conf_threshold),
                    imgsz=int(imgsz),
                    device=device,
                    classes=self._target_classes,
                    verbose=False,
                )
            except Exception as exc:
                logger.warning("ByteTrack tracking unavailable, falling back to predict: %s", exc)
                results = None

        if results is None:
            results = model.predict(
                source=frame_bgr,
                conf=float(conf_threshold),
                imgsz=int(imgsz),
                device=device,
                classes=self._target_classes,
                verbose=False,
            )

        person_detections: List[Dict[str, Any]] = []
        object_detections: List[Dict[str, Any]] = []

        if results:
            res = results[0]
            boxes = res.boxes
            if boxes is not None and len(boxes) > 0:
                xyxy_arr = boxes.xyxy.cpu().numpy()
                conf_arr = boxes.conf.cpu().numpy()
                cls_arr = boxes.cls.cpu().numpy().astype(int)
                id_arr = (
                    boxes.id.cpu().numpy().astype(int)
                    if boxes.id is not None
                    else [None] * len(cls_arr)
                )

                for bbox, conf, cls_id, track_id in zip(
                    xyxy_arr, conf_arr, cls_arr, id_arr
                ):
                    x1, y1, x2, y2 = [float(v) for v in bbox]
                    item = {
                        "bbox": (x1, y1, x2, y2),
                        "confidence": float(conf),
                        "class_id": int(cls_id),
                        "label": "person"
                        if cls_id == COCO_PERSON_CLASS_ID
                        else COCO_OBSTRUCTION_CLASSES.get(int(cls_id), f"class_{cls_id}"),
                        "track_id": int(track_id) if track_id is not None else None,
                    }
                    if cls_id == COCO_PERSON_CLASS_ID:
                        person_detections.append(item)
                    elif cls_id in COCO_OBSTRUCTION_CLASSES:
                        object_detections.append(item)

        person_count = len(person_detections)
        self.frame_samples += 1
        self.total_count_sum += person_count
        self.peak_count = max(self.peak_count, person_count)
        self.count_history.append(person_count)
        trend_label, trend_slope = compute_linear_trend(list(self.count_history))

        current_ids = {
            d["track_id"] for d in person_detections if d.get("track_id") is not None
        }
        if current_ids:
            new_ids = current_ids - self._seen_track_ids
            self.entry_count += len(new_ids)
            self._seen_track_ids |= current_ids
            self.exit_count += len(self._active_track_ids - current_ids)
            self._active_track_ids = set(current_ids)

        return {
            "person_detections": person_detections,
            "object_detections": object_detections,
            "person_count": person_count,
            "peak_count": self.peak_count,
            "avg_count": self.average_count,
            "trend_label": trend_label,
            "trend_slope": trend_slope,
            "unique_tracked_count": len(self._seen_track_ids),
            "entry_count": self.entry_count,
            "exit_count": self.exit_count,
            "active_track_ids": sorted(self._active_track_ids),
        }

    @property
    def average_count(self) -> float:
        if self.frame_samples == 0:
            return 0.0
        return round(self.total_count_sum / float(self.frame_samples), 2)

    @staticmethod
    def draw_detections(
        frame_bgr: np.ndarray,
        person_detections: List[Dict[str, Any]],
        object_detections: Optional[List[Dict[str, Any]]] = None,
    ) -> np.ndarray:
        """Draw bounding boxes, tracking IDs, labels, and confidence scores."""
        annotated = frame_bgr.copy()
        for det in person_detections:
            x1, y1, x2, y2 = [int(round(v)) for v in det["bbox"]]
            conf = det["confidence"]
            tid = det.get("track_id")
            color = (246, 130, 59)  # Blue accent in BGR
            cv2.rectangle(annotated, (x1, y1), (x2, y2), color, 2)
            label = f"ID {tid} {conf:.2f}" if tid is not None else f"Person {conf:.2f}"
            (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.45, 1)
            ly = max(0, y1 - th - 6)
            cv2.rectangle(annotated, (x1, ly), (x1 + tw + 6, ly + th + 4), color, -1)
            cv2.putText(
                annotated,
                label,
                (x1 + 3, ly + th + 1),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.45,
                (255, 255, 255),
                1,
                cv2.LINE_AA,
            )

        if object_detections:
            for obj in object_detections:
                x1, y1, x2, y2 = [int(round(v)) for v in obj["bbox"]]
                color = (0, 165, 255)  # Orange in BGR
                cv2.rectangle(annotated, (x1, y1), (x2, y2), color, 2)
                label = f"{obj['label']} {obj['confidence']:.2f}"
                cv2.putText(
                    annotated,
                    label,
                    (x1, max(14, y1 - 4)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.45,
                    color,
                    1,
                    cv2.LINE_AA,
                )
        return annotated
