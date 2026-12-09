"""ROI-based pathway occupancy and blockage detection."""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

from core.zone_manager import (
    ZoneManager,
    compute_bbox_zone_overlap,
    get_bottom_center_norm,
    is_point_in_zone,
)


class PathwayDetector:
    """Monitors configured pathway zones for sustained occupancy or obstruction.

    Note: Uses ROI-based occupancy and COCO object detections, not a dedicated
    pathway segmentation model.
    """

    def __init__(self) -> None:
        self._occupied_started_at: Dict[str, float] = {}

    def reset(self) -> None:
        self._occupied_started_at.clear()

    def evaluate(
        self,
        zone_manager: ZoneManager,
        person_detections: List[Dict[str, Any]],
        object_detections: List[Dict[str, Any]],
        frame_width: int,
        frame_height: int,
        occupancy_count_threshold: int = 3,
        overlap_threshold: float = 0.22,
        blockage_duration_sec: float = 5.0,
        current_time: Optional[float] = None,
    ) -> Dict[str, Dict[str, Any]]:
        """Assess Clear, Partially Occupied, or Blocked status per pathway zone."""
        now = current_time if current_time is not None else time.monotonic()
        results: Dict[str, Dict[str, Any]] = {}

        for zone in zone_manager.get_pathway_zones():
            occupants = 0
            total_overlap = 0.0
            obstructions: List[str] = []

            for det in person_detections:
                bx, by = get_bottom_center_norm(det["bbox"], frame_width, frame_height)
                overlap = compute_bbox_zone_overlap(
                    det["bbox"], zone, frame_width, frame_height
                )
                if is_point_in_zone(bx, by, zone) or overlap >= 0.04:
                    occupants += 1
                    total_overlap += overlap

            for obj in object_detections:
                bx, by = get_bottom_center_norm(obj["bbox"], frame_width, frame_height)
                overlap = compute_bbox_zone_overlap(
                    obj["bbox"], zone, frame_width, frame_height
                )
                if is_point_in_zone(bx, by, zone) or overlap >= 0.04:
                    occupants += 1
                    total_overlap += overlap
                    obstructions.append(obj["label"])

            exceeds_threshold = (
                occupants >= int(occupancy_count_threshold)
                or total_overlap >= float(overlap_threshold)
                or len(obstructions) > 0
            )

            if exceeds_threshold:
                if zone.name not in self._occupied_started_at:
                    self._occupied_started_at[zone.name] = now
                blocked_duration = now - self._occupied_started_at[zone.name]
                if blocked_duration >= float(blockage_duration_sec):
                    status = "Blocked"
                else:
                    status = "Partially Occupied"
            else:
                self._occupied_started_at.pop(zone.name, None)
                blocked_duration = 0.0
                status = "Partially Occupied" if occupants > 0 else "Clear"

            results[zone.name] = {
                "zone": zone.name,
                "zone_type": zone.zone_type,
                "status": status,
                "occupant_count": occupants,
                "overlap_ratio": round(min(1.0, total_overlap), 3),
                "blocked_duration_sec": round(blocked_duration, 2),
                "obstructions": sorted(set(obstructions)),
            }

        return results
