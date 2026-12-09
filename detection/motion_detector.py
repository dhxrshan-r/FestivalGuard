"""Farneback Dense Optical Flow crowd movement analysis."""

from __future__ import annotations

import math
import time
from collections import deque
from typing import Any, Deque, Dict, List, Optional

import cv2
import numpy as np

from core.zone_manager import ZoneManager


class MotionDetector:
    """Detects elevated movement and potential crowd surges using Farneback optical flow.

    Note: Optical flow spikes alone do not confirm a stampede, and camera movement
    can produce elevated motion readings.
    """

    def __init__(self, baseline_window: int = 30, analysis_width: int = 320) -> None:
        self.analysis_width = analysis_width
        self._prev_gray: Optional[np.ndarray] = None
        self._baseline_history: Deque[float] = deque(maxlen=baseline_window)
        self._spike_started_at: Optional[float] = None
        self._counterflow_started_at: Dict[str, float] = {}
        self._bottleneck_started_at: Dict[str, float] = {}
        self._gate_history: Dict[str, Deque] = {}

    def reset(self) -> None:
        self._prev_gray = None
        self._baseline_history.clear()
        self._spike_started_at = None
        self._counterflow_started_at.clear()
        self._bottleneck_started_at.clear()
        self._gate_history.clear()

    def analyze(
        self,
        frame_bgr: np.ndarray,
        zone_manager: Optional[ZoneManager] = None,
        sensitivity: float = 2.2,
        persistence_sec: float = 2.0,
        high_pixel_ratio_threshold: float = 0.18,
        high_mag_cutoff: float = 2.5,
        current_time: Optional[float] = None,
        zone_stats: Optional[Dict[str, Dict[str, Any]]] = None,
        counterflow_persistence_sec: float = 3.0,
        counterflow_min_intensity: float = 0.8,
        counterflow_tolerance_deg: float = 60.0,
        bottleneck_duration_sec: float = 10.0,
        bottleneck_min_people: int = 8,
    ) -> Dict[str, Any]:
        """Compute Farneback dense optical flow metrics between consecutive frames."""
        now = current_time if current_time is not None else time.monotonic()

        if frame_bgr is None or frame_bgr.size == 0:
            return self._empty_result()

        h, w = frame_bgr.shape[:2]
        scale = float(self.analysis_width) / float(max(1, w))
        new_h = max(32, int(round(h * scale)))
        resized = cv2.resize(frame_bgr, (self.analysis_width, new_h))
        gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)

        if self._prev_gray is None or self._prev_gray.shape != gray.shape:
            self._prev_gray = gray
            return self._empty_result()

        flow = cv2.calcOpticalFlowFarneback(
            self._prev_gray,
            gray,
            None,
            pyr_scale=0.5,
            levels=3,
            winsize=15,
            iterations=2,
            poly_n=5,
            poly_sigma=1.2,
            flags=0,
        )
        self._prev_gray = gray

        fx = flow[..., 0]
        fy = flow[..., 1]
        mag, ang = cv2.cartToPolar(fx, fy, angleInDegrees=False)

        # Restrict to configured crowd zones when available
        mask = self._build_zone_mask(new_h, self.analysis_width, zone_manager)
        if mask is not None and np.any(mask):
            mags = mag[mask]
            angs = ang[mask]
        else:
            mags = mag.reshape(-1)
            angs = ang.reshape(-1)

        avg_intensity = float(np.mean(mags))
        median_intensity = float(np.median(mags))
        high_motion_ratio = float(np.mean(mags > float(high_mag_cutoff)))

        # Dominant direction and directional consistency over active motion pixels
        active_mask = mags > 0.75
        if np.any(active_mask):
            active_angs = angs[active_mask]
            mean_cos = float(np.mean(np.cos(active_angs)))
            mean_sin = float(np.mean(np.sin(active_angs)))
            consistency = float(math.hypot(mean_cos, mean_sin))
            dominant_angle_deg = float((math.degrees(math.atan2(mean_sin, mean_cos)) + 360.0) % 360.0)
        else:
            consistency = 0.0
            dominant_angle_deg = 0.0

        baseline = (
            float(np.median(self._baseline_history))
            if len(self._baseline_history) >= 5
            else max(avg_intensity, 0.4)
        )
        baseline_effective = max(baseline, 0.35)

        spike_condition = (
            len(self._baseline_history) >= 5
            and avg_intensity > baseline_effective * float(sensitivity)
            and high_motion_ratio >= float(high_pixel_ratio_threshold)
        )
        elevated_condition = (
            avg_intensity > baseline_effective * max(1.4, float(sensitivity) * 0.72)
            or high_motion_ratio >= float(high_pixel_ratio_threshold) * 0.7
        )

        alert_triggered = False
        if spike_condition:
            if self._spike_started_at is None:
                self._spike_started_at = now
            spike_duration = now - self._spike_started_at
            if spike_duration >= float(persistence_sec):
                classification = "Possible Crowd Surge"
                alert_triggered = True
            else:
                classification = "Elevated Movement"
        else:
            self._spike_started_at = None
            spike_duration = 0.0
            classification = "Elevated Movement" if elevated_condition else "Normal Movement"

        # Update rolling baseline with non-surge frames (or damped) so baseline remains meaningful
        if not spike_condition:
            self._baseline_history.append(avg_intensity)

        # Per-zone direction (counter-flow) and gate bottleneck analysis.
        zone_motion: Dict[str, Any] = {}
        counterflow_results = self._evaluate_counterflow_and_bottlenecks(
            mag, ang, new_h, self.analysis_width, zone_manager, zone_stats,
            now, counterflow_persistence_sec, counterflow_min_intensity,
            counterflow_tolerance_deg, bottleneck_duration_sec, bottleneck_min_people,
            zone_motion,
        )

        return {
            "intensity": round(avg_intensity, 4),
            "median_intensity": round(median_intensity, 4),
            "baseline": round(baseline_effective, 4),
            "high_motion_ratio": round(high_motion_ratio, 4),
            "dominant_angle_deg": round(dominant_angle_deg, 1),
            "direction_consistency": round(consistency, 3),
            "classification": classification,
            "alert_triggered": alert_triggered,
            "spike_duration_sec": round(spike_duration, 2),
            "zone_motion": zone_motion,
            "counterflow_results": counterflow_results["counterflow"],
            "bottleneck_results": counterflow_results["bottleneck"],
            "flow_grid": flow,
        }

    @staticmethod
    def _zone_mask(height: int, width: int, zone) -> np.ndarray:
        mask = np.zeros((height, width), dtype=bool)
        poly = zone.to_pixel_polygon(width, height) if hasattr(zone, "to_pixel_polygon") else None
        if poly is not None:
            poly_mask = np.zeros((height, width), dtype=np.uint8)
            cv2.fillPoly(poly_mask, [poly], 1)
            return poly_mask.astype(bool)
        x1, y1, x2, y2 = zone.to_pixel_rect(width, height)
        mask[y1:y2, x1:x2] = True
        return mask

    @staticmethod
    def _angle_diff_deg(a: float, b: float) -> float:
        diff = abs((a - b) % 360.0)
        return min(diff, 360.0 - diff)

    def _evaluate_counterflow_and_bottlenecks(
        self, mag, ang, height, width, zone_manager, zone_stats, now,
        cf_persistence, cf_min_intensity, cf_tolerance,
        bn_duration, bn_min_people, zone_motion,
    ) -> Dict[str, Any]:
        counterflow: List[Dict[str, Any]] = []
        bottleneck: List[Dict[str, Any]] = []
        if zone_manager is None:
            return {"counterflow": counterflow, "bottleneck": bottleneck}
        for zone in zone_manager.get_enabled_zones():
            zmask = self._zone_mask(height, width, zone)
            if not np.any(zmask):
                continue
            zmags = mag[zmask]
            zangs = ang[zmask]
            intensity = float(np.mean(zmags)) if zmags.size else 0.0
            active = zmags > 0.75
            if np.any(active):
                mean_cos = float(np.mean(np.cos(zangs[active])))
                mean_sin = float(np.mean(np.sin(zangs[active])))
                consistency = float(math.hypot(mean_cos, mean_sin))
                dominant = float((math.degrees(math.atan2(mean_sin, mean_cos)) + 360.0) % 360.0)
            else:
                consistency = 0.0
                dominant = 0.0
            zone_motion[zone.name] = {
                "intensity": round(intensity, 4),
                "dominant_angle_deg": round(dominant, 1),
                "direction_consistency": round(consistency, 3),
                "expected_direction_deg": zone.expected_direction_deg,
            }

            # Counter-flow: strong, consistent movement against expected direction.
            if zone.expected_direction_deg is not None:
                diff = self._angle_diff_deg(dominant, float(zone.expected_direction_deg))
                candidate = (
                    intensity >= float(cf_min_intensity)
                    and consistency >= 0.35
                    and diff > float(cf_tolerance)
                )
                if candidate:
                    start = self._counterflow_started_at.setdefault(zone.name, now)
                    duration = now - start
                    counterflow.append(
                        {
                            "zone": zone.name,
                            "zone_type": zone.zone_type,
                            "dominant_angle_deg": round(dominant, 1),
                            "expected_direction_deg": float(zone.expected_direction_deg),
                            "angle_diff_deg": round(diff, 1),
                            "intensity": round(intensity, 3),
                            "direction_consistency": round(consistency, 3),
                            "duration_sec": round(duration, 2),
                            "alert_triggered": duration >= float(cf_persistence),
                        }
                    )
                else:
                    self._counterflow_started_at.pop(zone.name, None)

            # Gate bottleneck: sustained high/rising occupancy at a gate zone.
            is_gate = zone.zone_type in ("entry_gate", "exit_gate") or "gate" in zone.name.lower()
            if is_gate and zone_stats and zone.name in zone_stats:
                count = int(zone_stats[zone.name].get("count", 0))
                hist = self._gate_history.setdefault(zone.name, deque(maxlen=600))
                hist.append((now, count, intensity))
                window = max(120.0, float(bn_duration) * 3.0)
                while hist and (now - hist[0][0]) > window:
                    hist.popleft()
                span = (now - hist[0][0]) if hist else 0.0
                first_count = hist[0][1] if hist else count
                rising_or_high = count >= first_count * 0.95
                condition = (
                    span >= float(bn_duration)
                    and count >= int(bn_min_people)
                    and rising_or_high
                )
                if condition:
                    start = self._bottleneck_started_at.setdefault(zone.name, now)
                    duration = now - start
                    bottleneck.append(
                        {
                            "zone": zone.name,
                            "zone_type": zone.zone_type,
                            "people_count": count,
                            "first_count": first_count,
                            "intensity": round(intensity, 3),
                            "duration_sec": round(duration, 2),
                            "observed_span_sec": round(span, 2),
                            "alert_triggered": duration >= float(bn_duration),
                        }
                    )
                else:
                    self._bottleneck_started_at.pop(zone.name, None)
        return {"counterflow": counterflow, "bottleneck": bottleneck}

    @staticmethod
    def _build_zone_mask(
        height: int, width: int, zone_manager: Optional[ZoneManager]
    ) -> Optional[np.ndarray]:
        if zone_manager is None:
            return None
        enabled = zone_manager.get_enabled_zones()
        if not enabled:
            return None
        mask = np.zeros((height, width), dtype=bool)
        for z in enabled:
            mask |= MotionDetector._zone_mask(height, width, z)
        return mask

    @staticmethod
    def draw_flow_arrows(
        frame_bgr: np.ndarray,
        motion_result: Dict[str, Any],
        step: int = 24,
    ) -> np.ndarray:
        """Overlay sparse directional optical flow arrows onto the frame."""
        flow = motion_result.get("flow_grid")
        if flow is None:
            return frame_bgr
        annotated = frame_bgr.copy()
        fh, fw = flow.shape[:2]
        h, w = annotated.shape[:2]
        sx = float(w) / float(fw)
        sy = float(h) / float(fh)

        for y in range(step // 2, fh, step):
            for x in range(step // 2, fw, step):
                dx, dy = flow[y, x]
                mag = math.hypot(dx, dy)
                if mag < 1.2:
                    continue
                p1 = (int(x * sx), int(y * sy))
                p2 = (int((x + dx * 2.5) * sx), int((y + dy * 2.5) * sy))
                cv2.arrowedLine(annotated, p1, p2, (0, 255, 255), 1, tipLength=0.3)
        return annotated

    @staticmethod
    def _empty_result() -> Dict[str, Any]:
        return {
            "intensity": 0.0,
            "median_intensity": 0.0,
            "baseline": 0.0,
            "high_motion_ratio": 0.0,
            "dominant_angle_deg": 0.0,
            "direction_consistency": 0.0,
            "classification": "Normal Movement",
            "alert_triggered": False,
            "spike_duration_sec": 0.0,
            "zone_motion": {},
            "counterflow_results": [],
            "bottleneck_results": [],
            "flow_grid": None,
        }
