"""Zone configuration, point-in-zone calculation, and crowd density estimation."""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

from config import DEFAULT_DENSITY_THRESHOLDS, DEFAULT_ZONES, RISK_BGR_COLORS, RISK_COLORS
from utils.helpers import hex_to_bgr


@dataclass
class Zone:
    """Normalized Region of Interest: rectangle, or polygon when ``polygon``
    is set (list of normalized [x, y] points). Polygon membership overrides
    the bounding rectangle for point tests."""

    name: str
    x1: float
    y1: float
    x2: float
    y2: float
    area_sqm: Optional[float] = 25.0
    is_pathway: bool = False
    enabled: bool = True
    color: str = "#3B82F6"
    zone_type: str = "general"
    polygon: Optional[List[Tuple[float, float]]] = None
    expected_direction_deg: Optional[float] = None
    max_people: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        if data.get("polygon") is not None:
            data["polygon"] = [[float(x), float(y)] for x, y in data["polygon"]]
        return data

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Zone":
        x1 = float(min(max(data.get("x1", 0.0), 0.0), 1.0))
        y1 = float(min(max(data.get("y1", 0.0), 0.0), 1.0))
        x2 = float(min(max(data.get("x2", 1.0), 0.0), 1.0))
        y2 = float(min(max(data.get("y2", 1.0), 0.0), 1.0))
        if x2 < x1:
            x1, x2 = x2, x1
        if y2 < y1:
            y1, y2 = y2, y1
        area_raw = data.get("area_sqm", 25.0)
        area_sqm = float(area_raw) if area_raw is not None and float(area_raw) > 0 else None
        polygon = None
        raw_poly = data.get("polygon")
        if isinstance(raw_poly, (list, tuple)) and len(raw_poly) >= 3:
            pts = []
            for pt in raw_poly:
                if isinstance(pt, (list, tuple)) and len(pt) == 2:
                    pts.append(
                        (
                            min(max(float(pt[0]), 0.0), 1.0),
                            min(max(float(pt[1]), 0.0), 1.0),
                        )
                    )
            if len(pts) >= 3:
                polygon = pts
                xs = [p[0] for p in pts]
                ys = [p[1] for p in pts]
                x1, x2 = min(xs), max(xs)
                y1, y2 = min(ys), max(ys)
        exp_dir_raw = data.get("expected_direction_deg")
        expected_direction_deg = (
            float(exp_dir_raw) % 360.0 if exp_dir_raw is not None else None
        )
        max_people_raw = data.get("max_people")
        max_people = int(max_people_raw) if max_people_raw is not None and int(max_people_raw) > 0 else None
        return cls(
            name=str(data.get("name", "Zone")),
            x1=x1,
            y1=y1,
            x2=x2,
            y2=y2,
            area_sqm=area_sqm,
            is_pathway=bool(data.get("is_pathway", False)),
            enabled=bool(data.get("enabled", True)),
            color=str(data.get("color", "#3B82F6")),
            zone_type=str(data.get("zone_type") or "general"),
            polygon=polygon,
            expected_direction_deg=expected_direction_deg,
            max_people=max_people,
        )

    def to_pixel_polygon(
        self, frame_width: int, frame_height: int
    ) -> Optional[np.ndarray]:
        """Normalized polygon as an int32 pixel polygon, or None for rectangles."""
        if not self.polygon:
            return None
        pts = np.array(
            [[int(round(x * frame_width)), int(round(y * frame_height))] for x, y in self.polygon],
            dtype=np.int32,
        )
        return pts

    def to_pixel_rect(self, frame_width: int, frame_height: int) -> Tuple[int, int, int, int]:
        """Convert normalized coordinates to pixel (x1, y1, x2, y2)."""
        px1 = int(round(self.x1 * frame_width))
        py1 = int(round(self.y1 * frame_height))
        px2 = int(round(self.x2 * frame_width))
        py2 = int(round(self.y2 * frame_height))
        return (
            max(0, min(px1, frame_width - 1)),
            max(0, min(py1, frame_height - 1)),
            max(0, min(px2, frame_width)),
            max(0, min(py2, frame_height)),
        )


def get_bottom_center_norm(
    bbox_xyxy: Tuple[float, float, float, float],
    frame_width: int,
    frame_height: int,
) -> Tuple[float, float]:
    """Compute normalized bottom-center point of a bounding box."""
    if frame_width <= 0 or frame_height <= 0:
        return (0.0, 0.0)
    x1, _, x2, y2 = bbox_xyxy
    cx = ((x1 + x2) / 2.0) / float(frame_width)
    by = float(y2) / float(frame_height)
    return (min(max(cx, 0.0), 1.0), min(max(by, 0.0), 1.0))


def is_point_in_polygon(
    x_norm: float, y_norm: float, polygon: List[Tuple[float, float]]
) -> bool:
    """Ray-casting point-in-polygon test in normalized coordinates."""
    inside = False
    n = len(polygon)
    if n < 3:
        return False
    x1, y1 = polygon[-1]
    for i in range(n):
        x2, y2 = polygon[i]
        if (y1 > y_norm) != (y2 > y_norm):
            xinters = (x2 - x1) * (y_norm - y1) / (y2 - y1 + 1e-12) + x1
            if x_norm < xinters:
                inside = not inside
        x1, y1 = x2, y2
    return inside


def is_point_in_zone(x_norm: float, y_norm: float, zone: Zone) -> bool:
    """Check if normalized point (x_norm, y_norm) falls inside zone bounds."""
    if not zone.enabled:
        return False
    if zone.polygon:
        return is_point_in_polygon(x_norm, y_norm, zone.polygon)
    return zone.x1 <= x_norm <= zone.x2 and zone.y1 <= y_norm <= zone.y2


def compute_bbox_zone_overlap(
    bbox_xyxy: Tuple[float, float, float, float],
    zone: Zone,
    frame_width: int,
    frame_height: int,
) -> float:
    """Compute fraction of zone area covered by a bounding box."""
    if zone.polygon:
        poly = zone.to_pixel_polygon(frame_width, frame_height)
        assert poly is not None
        mask = np.zeros((frame_height, frame_width), dtype=np.uint8)
        cv2.fillPoly(mask, [poly], 1)
        zone_area = max(1, int(mask.sum()))
        bx1, by1, bx2, by2 = [int(round(v)) for v in bbox_xyxy]
        bx1, by1 = max(0, bx1), max(0, by1)
        bx2, by2 = min(frame_width, bx2), min(frame_height, by2)
        if bx2 <= bx1 or by2 <= by1:
            return 0.0
        inter = int(mask[by1:by2, bx1:bx2].sum())
        return float(inter / float(zone_area))
    zx1, zy1, zx2, zy2 = zone.to_pixel_rect(frame_width, frame_height)
    zone_area = max(1, (zx2 - zx1) * (zy2 - zy1))
    bx1, by1, bx2, by2 = bbox_xyxy
    ix1 = max(float(zx1), float(bx1))
    iy1 = max(float(zy1), float(by1))
    ix2 = min(float(zx2), float(bx2))
    iy2 = min(float(zy2), float(by2))
    if ix2 <= ix1 or iy2 <= iy1:
        return 0.0
    inter_area = (ix2 - ix1) * (iy2 - iy1)
    return float(inter_area / float(zone_area))


def classify_density(
    density: Optional[float],
    thresholds: Optional[Dict[str, float]] = None,
) -> str:
    """Classify estimated crowd density into demonstration safety tiers.

    Note: Thresholds are demonstration settings, not certified crowd safety standards.
    """
    if density is None:
        return "Unconfigured"
    t = thresholds or DEFAULT_DENSITY_THRESHOLDS
    low_max = float(t.get("low_max", 1.0))
    mod_max = float(t.get("moderate_max", 2.0))
    high_max = float(t.get("high_max", 4.0))
    if density < low_max:
        return "Low"
    if density < mod_max:
        return "Moderate"
    if density < high_max:
        return "High"
    return "Critical"


class ZoneManager:
    """Manages configured ROIs and computes zone-wise crowd statistics."""

    def __init__(self, zones: Optional[List[Dict[str, Any]]] = None) -> None:
        raw = zones if zones else DEFAULT_ZONES
        self.zones: List[Zone] = [Zone.from_dict(z) for z in raw]

    def update_zones(self, zones: List[Dict[str, Any]]) -> None:
        self.zones = [Zone.from_dict(z) for z in zones]

    def get_enabled_zones(self) -> List[Zone]:
        return [z for z in self.zones if z.enabled]

    def get_pathway_zones(self) -> List[Zone]:
        return [
            z
            for z in self.zones
            if z.enabled
            and (z.is_pathway or z.zone_type in ("walkway", "emergency_route"))
        ]

    def analyze_zones(
        self,
        person_detections: List[Dict[str, Any]],
        frame_width: int,
        frame_height: int,
        density_thresholds: Optional[Dict[str, float]] = None,
    ) -> Dict[str, Dict[str, Any]]:
        """Count people and estimate density inside each enabled zone."""
        results: Dict[str, Dict[str, Any]] = {}
        for zone in self.get_enabled_zones():
            count = 0
            track_ids: List[Optional[int]] = []
            for det in person_detections:
                bx, by = get_bottom_center_norm(det["bbox"], frame_width, frame_height)
                if is_point_in_zone(bx, by, zone):
                    count += 1
                    track_ids.append(det.get("track_id"))

            if zone.area_sqm and zone.area_sqm > 0:
                density: Optional[float] = round(count / zone.area_sqm, 3)
                density_level = classify_density(density, density_thresholds)
            else:
                density = None
                density_level = "Unconfigured"
                if zone.max_people:
                    ratio = count / float(zone.max_people)
                    density_level = (
                        "Critical" if ratio >= 1.0 else
                        "High" if ratio >= 0.75 else
                        "Moderate" if ratio >= 0.5 else "Low"
                    )

            results[zone.name] = {
                "zone": zone.name,
                "zone_type": zone.zone_type,
                "count": count,
                "area_sqm": zone.area_sqm,
                "estimated_density": density,
                # Uncalibrated unless area_sqm was physically measured for this view.
                "density_basis": "configured_area" if density is not None else "count_only",
                "density_level": density_level,
                "color": RISK_COLORS.get(density_level, zone.color),
                "is_pathway": zone.is_pathway,
                "track_ids": track_ids,
                "expected_direction_deg": zone.expected_direction_deg,
                "max_people": zone.max_people,
                "occupancy_ratio": (
                    round(count / zone.max_people, 3) if zone.max_people else None
                ),
                "polygon": zone.to_dict().get("polygon"),
            }
        return results

    def draw_zones(
        self,
        frame_bgr: np.ndarray,
        zone_stats: Optional[Dict[str, Dict[str, Any]]] = None,
    ) -> np.ndarray:
        """Render enabled zone boundaries and summaries onto a frame."""
        annotated = frame_bgr.copy()
        overlay = frame_bgr.copy()
        h, w = annotated.shape[:2]

        for zone in self.get_enabled_zones():
            px1, py1, px2, py2 = zone.to_pixel_rect(w, h)
            stat = zone_stats.get(zone.name) if zone_stats else None
            level = stat.get("density_level") if stat else None
            if level in RISK_BGR_COLORS:
                bgr = RISK_BGR_COLORS[level]
            else:
                bgr = hex_to_bgr(zone.color)

            poly = zone.to_pixel_polygon(w, h)
            if poly is not None:
                cv2.fillPoly(overlay, [poly], bgr)
                cv2.polylines(annotated, [poly], True, bgr, 2)
            else:
                cv2.rectangle(overlay, (px1, py1), (px2, py2), bgr, -1)
                cv2.rectangle(annotated, (px1, py1), (px2, py2), bgr, 2)

            if stat:
                if stat["estimated_density"] is not None:
                    label = (
                        f"{zone.name}: {stat['count']} | "
                        f"{stat['estimated_density']:.2f}/m2 ({stat['density_level']})"
                    )
                else:
                    label = f"{zone.name}: {stat['count']} ppl"
            else:
                label = zone.name

            (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
            ly1 = max(0, py1 - th - 10)
            cv2.rectangle(
                annotated,
                (px1, ly1),
                (min(w, px1 + tw + 10), ly1 + th + 8),
                bgr,
                -1,
            )
            cv2.putText(
                annotated,
                label,
                (px1 + 5, ly1 + th + 4),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                (255, 255, 255),
                1,
                cv2.LINE_AA,
            )

        cv2.addWeighted(overlay, 0.12, annotated, 0.88, 0, annotated)
        return annotated
