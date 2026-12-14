"""Centralized safety alert engine with persistence, cooldown, and deduplication."""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from config import RECOMMENDED_ACTIONS
from utils.database import DatabaseManager
from utils.helpers import save_snapshot, save_video_clip

if TYPE_CHECKING:
    from core.notifier import NotificationDispatcher

logger = logging.getLogger(__name__)


class AlertEngine:
    """Evaluates detection outputs, enforces persistence & cooldown, and logs incidents."""

    def __init__(
        self,
        db: DatabaseManager,
        cooldown_sec: float = 10.0,
        notifier: Optional["NotificationDispatcher"] = None,
    ) -> None:
        self.db = db
        self.cooldown_sec = float(cooldown_sec)
        self.notifier = notifier
        # Tracks active cooldown / open incident ID by (incident_type, zone_name)
        self._last_alert_time: Dict[Tuple[str, str], float] = {}
        self._active_incident_ids: Dict[Tuple[str, str], str] = {}
        # Tracks condition start time for persistence checks (e.g., overcrowding)
        self._condition_started_at: Dict[Tuple[str, str], float] = {}

    def reset(self) -> None:
        """Reset transient persistence and cooldown timers."""
        self._last_alert_time.clear()
        self._active_incident_ids.clear()
        self._condition_started_at.clear()

    def set_cooldown(self, cooldown_sec: float) -> None:
        self.cooldown_sec = max(1.0, float(cooldown_sec))

    def process_frame_events(
        self,
        camera_name: str,
        annotated_frame: Optional[np.ndarray],
        zone_stats: Dict[str, Dict[str, Any]],
        pathway_results: Dict[str, Dict[str, Any]],
        fall_results: List[Dict[str, Any]],
        motion_result: Dict[str, Any],
        overcrowding_persistence_sec: float = 3.0,
        video_timestamp: Optional[str] = None,
        current_time: Optional[float] = None,
        clip_frames: Optional[Sequence[np.ndarray]] = None,
        clip_fps: float = 6.0,
    ) -> List[Dict[str, Any]]:
        """Evaluate all detection outputs and generate or update alerts."""
        now = current_time if current_time is not None else time.monotonic()
        self._active_clip_frames = clip_frames
        self._active_clip_fps = clip_fps
        generated_alerts: List[Dict[str, Any]] = []

        # 1. Zone overcrowding & critical density
        for z_name, stat in zone_stats.items():
            level = stat.get("density_level", "Low")
            if level in ("High", "Critical"):
                inc_type = (
                    "Critical Crowd Density" if level == "Critical" else "Overcrowding"
                )
                key = (inc_type, z_name)
                if key not in self._condition_started_at:
                    # Carry over active overcrowding start time if escalating High -> Critical
                    prior_high = self._condition_started_at.get(("Overcrowding", z_name))
                    self._condition_started_at[key] = prior_high if prior_high is not None else now
                elapsed = now - self._condition_started_at[key]
                if elapsed >= overcrowding_persistence_sec:
                    density_val = stat.get("estimated_density")
                    desc = (
                        f"{inc_type} in {z_name}: {stat['count']} visible people"
                        + (
                            f", estimated density {density_val:.2f} ppl/m²"
                            if density_val is not None
                            else ""
                        )
                        + f" (sustained {elapsed:.1f}s)."
                    )
                    alert = self._emit_or_update(
                        incident_type=inc_type,
                        severity=level,
                        camera_name=camera_name,
                        zone_name=z_name,
                        description=desc,
                        measurements={
                            "people_count": stat["count"],
                            "estimated_density": density_val,
                            "sustained_sec": round(elapsed, 2),
                        },
                        frame_bgr=annotated_frame,
                        video_timestamp=video_timestamp,
                        now=now,
                    )
                    if alert:
                        generated_alerts.append(alert)
            else:
                self._condition_started_at.pop(("Overcrowding", z_name), None)
                self._condition_started_at.pop(("Critical Crowd Density", z_name), None)

        # 2. Pathway blockage (already persistence-checked inside PathwayDetector)
        for p_name, p_stat in pathway_results.items():
            if p_stat.get("status") == "Blocked":
                is_emergency = p_stat.get("zone_type") == "emergency_route"
                inc_type = (
                    "Potential Emergency Exit Blockage" if is_emergency else "Pathway Blockage"
                )
                desc = (
                    f"{'Potential emergency exit blockage' if is_emergency else 'Pathway blockage'}"
                    f" detected in {p_name}: "
                    f"{p_stat.get('occupant_count', 0)} occupants/objects, "
                    f"overlap {p_stat.get('overlap_ratio', 0.0):.0%} for "
                    f"{p_stat.get('blocked_duration_sec', 0.0):.1f}s."
                )
                alert = self._emit_or_update(
                    incident_type=inc_type,
                    severity="Critical" if is_emergency else "High",
                    camera_name=camera_name,
                    zone_name=p_name,
                    description=desc,
                    measurements={
                        "zone_type": p_stat.get("zone_type", "walkway"),
                        "occupant_count": p_stat.get("occupant_count", 0),
                        "overlap_ratio": round(p_stat.get("overlap_ratio", 0.0), 3),
                        "blocked_duration_sec": round(
                            p_stat.get("blocked_duration_sec", 0.0), 2
                        ),
                        "obstructions": p_stat.get("obstructions", []),
                    },
                    frame_bgr=annotated_frame,
                    video_timestamp=video_timestamp,
                    now=now,
                )
                if alert:
                    generated_alerts.append(alert)

        # 3. Pose-based fall / sustained lying posture
        for f_item in fall_results:
            if not f_item.get("confirmed_candidate", False):
                continue
            label = f_item.get("label", "Possible Fall")
            inc_type = (
                "Sustained Lying Posture"
                if label == "Sustained Lying Posture"
                else "Possible Fall"
            )
            zone_name = f_item.get("zone_name", "General View")
            track_id = f_item.get("track_id", "N/A")
            desc = (
                f"{inc_type} candidate (Track ID {track_id}) in {zone_name}: "
                f"torso angle {f_item.get('torso_angle_deg', 0.0):.1f}°, "
                f"aspect ratio {f_item.get('aspect_ratio', 0.0):.2f}, "
                f"persisted {f_item.get('duration_sec', 0.0):.1f}s. Requires human verification."
            )
            alert = self._emit_or_update(
                incident_type=inc_type,
                severity="Critical" if inc_type == "Possible Fall" else "High",
                camera_name=camera_name,
                zone_name=zone_name,
                description=desc,
                measurements={
                    "track_id": track_id,
                    "torso_angle_deg": round(f_item.get("torso_angle_deg", 0.0), 1),
                    "aspect_ratio": round(f_item.get("aspect_ratio", 0.0), 2),
                    "duration_sec": round(f_item.get("duration_sec", 0.0), 2),
                },
                frame_bgr=annotated_frame,
                video_timestamp=video_timestamp,
                now=now,
            )
            if alert:
                generated_alerts.append(alert)

        # 4. Sudden crowd movement (optical flow spike with persistence)
        if motion_result and motion_result.get("alert_triggered", False):
            zone_name = motion_result.get("zone_name", "Monitored Crowd Area")
            desc = (
                f"Sudden crowd movement spike in {zone_name}: "
                f"intensity {motion_result.get('intensity', 0.0):.2f} "
                f"(baseline {motion_result.get('baseline', 0.0):.2f}), "
                f"high-motion pixel ratio {motion_result.get('high_motion_ratio', 0.0):.1%}. "
                "Requires human verification."
            )
            alert = self._emit_or_update(
                incident_type="Sudden Crowd Movement",
                severity="High",
                camera_name=camera_name,
                zone_name=zone_name,
                description=desc,
                measurements={
                    "intensity": round(motion_result.get("intensity", 0.0), 3),
                    "baseline": round(motion_result.get("baseline", 0.0), 3),
                    "high_motion_ratio": round(
                        motion_result.get("high_motion_ratio", 0.0), 3
                    ),
                    "dominant_direction_deg": round(
                        motion_result.get("dominant_angle_deg", 0.0), 1
                    ),
                },
                frame_bgr=annotated_frame,
                video_timestamp=video_timestamp,
                now=now,
            )
            if alert:
                generated_alerts.append(alert)

        # 5. Counter-flow movement (optical flow vs configured expected direction)
        for cf in (motion_result or {}).get("counterflow_results", []) or []:
            if not cf.get("alert_triggered", False):
                continue
            z_name = cf.get("zone", "Monitored Crowd Area")
            desc = (
                f"Counter-flow movement in {z_name}: dominant direction "
                f"{cf.get('dominant_angle_deg', 0.0):.0f}° vs expected "
                f"{cf.get('expected_direction_deg', 0.0):.0f}° "
                f"(diff {cf.get('angle_diff_deg', 0.0):.0f}°, sustained "
                f"{cf.get('duration_sec', 0.0):.1f}s). Requires human verification."
            )
            alert = self._emit_or_update(
                incident_type="Counter-Flow Movement",
                severity="High",
                camera_name=camera_name,
                zone_name=z_name,
                description=desc,
                measurements={
                    "dominant_angle_deg": cf.get("dominant_angle_deg"),
                    "expected_direction_deg": cf.get("expected_direction_deg"),
                    "angle_diff_deg": cf.get("angle_diff_deg"),
                    "intensity": cf.get("intensity"),
                    "direction_consistency": cf.get("direction_consistency"),
                    "duration_sec": cf.get("duration_sec"),
                },
                frame_bgr=annotated_frame,
                video_timestamp=video_timestamp,
                now=now,
            )
            if alert:
                generated_alerts.append(alert)

        # 6. Potential gate bottleneck (sustained accumulation at gate zones)
        for bn in (motion_result or {}).get("bottleneck_results", []) or []:
            if not bn.get("alert_triggered", False):
                continue
            z_name = bn.get("zone", "Gate")
            desc = (
                f"Potential gate bottleneck in {z_name}: {bn.get('people_count', 0)} people "
                f"(from {bn.get('first_count', 0)}), sustained "
                f"{bn.get('duration_sec', 0.0):.1f}s. Requires human verification."
            )
            alert = self._emit_or_update(
                incident_type="Potential Gate Bottleneck",
                severity="High",
                camera_name=camera_name,
                zone_name=z_name,
                description=desc,
                measurements={
                    "people_count": bn.get("people_count"),
                    "first_count": bn.get("first_count"),
                    "intensity": bn.get("intensity"),
                    "duration_sec": bn.get("duration_sec"),
                    "zone_type": bn.get("zone_type"),
                },
                frame_bgr=annotated_frame,
                video_timestamp=video_timestamp,
                now=now,
            )
            if alert:
                generated_alerts.append(alert)

        self._active_clip_frames = None
        return generated_alerts

    def record_camera_offline(
        self, camera_name: str, reason: str, now: Optional[float] = None
    ) -> Optional[Dict[str, Any]]:
        """Record a Camera Offline incident subject to cooldown."""
        ts_now = now if now is not None else time.monotonic()
        return self._emit_or_update(
            incident_type="Camera Offline",
            severity="High",
            camera_name=camera_name,
            zone_name="System Input",
            description=f"Video source unavailable for {camera_name}: {reason}",
            measurements={"reason": reason},
            frame_bgr=None,
            video_timestamp=None,
            now=ts_now,
        )

    def _emit_or_update(
        self,
        incident_type: str,
        severity: str,
        camera_name: str,
        zone_name: str,
        description: str,
        measurements: Dict[str, Any],
        frame_bgr: Optional[np.ndarray],
        video_timestamp: Optional[str],
        now: float,
    ) -> Optional[Dict[str, Any]]:
        key = (incident_type, zone_name)
        last_ts = self._last_alert_time.get(key)
        existing_id = self._active_incident_ids.get(key)

        if last_ts is not None and (now - last_ts) < self.cooldown_sec:
            # Cooldown active: update existing unresolved incident if available
            if existing_id:
                existing = self.db.get_incident(existing_id)
                if existing and existing.get("status") != "Resolved":
                    self.db.update_incident_persistence(
                        existing_id,
                        description=description,
                        severity=severity,
                        measurements=measurements,
                    )
            return None

        # Check if previous incident for this key is still Open/Acknowledged/Assigned
        if existing_id:
            existing = self.db.get_incident(existing_id)
            if existing and existing.get("status") != "Resolved":
                self.db.update_incident_persistence(
                    existing_id,
                    description=description,
                    severity=severity,
                    measurements=measurements,
                )
                self._last_alert_time[key] = now
                return None

        snapshot_path = (
            save_snapshot(frame_bgr, prefix=incident_type.lower().replace(" ", "_"))
            if frame_bgr is not None
            else None
        )
        clip_frames = getattr(self, "_active_clip_frames", None)
        clip_fps = float(getattr(self, "_active_clip_fps", 6.0))
        clip_path = (
            save_video_clip(
                clip_frames,
                prefix=incident_type.lower().replace(" ", "_"),
                fps=clip_fps,
            )
            if clip_frames and len(clip_frames) >= 2
            else None
        )
        action = RECOMMENDED_ACTIONS.get(
            incident_type, "Inspect the incident and notify control-room staff."
        )
        inc_id = self.db.insert_incident(
            incident_type=incident_type,
            severity=severity,
            camera_name=camera_name,
            zone_name=zone_name,
            description=description,
            recommended_action=action,
            video_timestamp=video_timestamp,
            measurements=measurements,
            snapshot_path=snapshot_path,
            clip_path=clip_path,
        )
        self._last_alert_time[key] = now
        self._active_incident_ids[key] = inc_id
        try:
            self.db.insert_detection_event(
                camera_name=camera_name,
                zone_name=zone_name,
                event_type=incident_type,
                severity=severity,
                measurements=measurements,
                incident_id=inc_id,
            )
        except Exception as exc:  # evidence logging must not break alerting
            logger.warning("Failed to record detection event: %s", exc)
        created = self.db.get_incident(inc_id)
        if created and self.notifier is not None:
            self.notifier.notify_incident(created)
        return created
