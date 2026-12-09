"""YOLOv8n-Pose human pose estimation and multi-cue fall candidate detection."""

from __future__ import annotations

import logging
import math
import time
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

from core.zone_manager import ZoneManager, get_bottom_center_norm, is_point_in_zone

logger = logging.getLogger(__name__)

# COCO 17 keypoint indices
KP_NOSE = 0
KP_LEFT_SHOULDER = 5
KP_RIGHT_SHOULDER = 6
KP_LEFT_HIP = 11
KP_RIGHT_HIP = 12
KP_LEFT_KNEE = 13
KP_RIGHT_KNEE = 14
KP_LEFT_ANKLE = 15
KP_RIGHT_ANKLE = 16

SKELETON_EDGES: List[Tuple[int, int]] = [
    (5, 6),
    (5, 7),
    (7, 9),
    (6, 8),
    (8, 10),
    (5, 11),
    (6, 12),
    (11, 12),
    (11, 13),
    (13, 15),
    (12, 14),
    (14, 16),
]


def evaluate_pose_cues(
    bbox: Tuple[float, float, float, float],
    keypoints_xy: Optional[np.ndarray],
    keypoints_conf: Optional[np.ndarray],
    keypoint_conf_threshold: float = 0.30,
    prev_state: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Evaluate 5 geometric and temporal posture cues for a single person.

    Returns cue flags and metrics; does NOT classify every sitting/bending pose as a fall.
    """
    x1, y1, x2, y2 = bbox
    box_w = max(1.0, x2 - x1)
    box_h = max(1.0, y2 - y1)
    aspect_ratio = box_w / box_h
    center_y = (y1 + y2) / 2.0

    torso_angle_deg: float = 0.0
    shoulder_hip_compact: bool = False
    sudden_change: bool = False
    has_valid_torso: bool = False

    if (
        keypoints_xy is not None
        and keypoints_conf is not None
        and len(keypoints_xy) >= 17
        and len(keypoints_conf) >= 17
    ):
        shoulders = [
            keypoints_xy[idx]
            for idx in (KP_LEFT_SHOULDER, KP_RIGHT_SHOULDER)
            if keypoints_conf[idx] >= keypoint_conf_threshold
        ]
        hips = [
            keypoints_xy[idx]
            for idx in (KP_LEFT_HIP, KP_RIGHT_HIP)
            if keypoints_conf[idx] >= keypoint_conf_threshold
        ]

        if shoulders and hips:
            has_valid_torso = True
            sh_mean = np.mean(shoulders, axis=0)
            hp_mean = np.mean(hips, axis=0)
            dx = float(sh_mean[0] - hp_mean[0])
            dy = float(hp_mean[1] - sh_mean[1])  # positive when shoulder is above hip
            # Angle from vertical axis: 0 = upright, 90 = horizontal
            torso_angle_deg = abs(math.degrees(math.atan2(abs(dx), max(1e-3, abs(dy)))))
            if dy <= 0:
                # Shoulder is at or below hip level
                torso_angle_deg = max(torso_angle_deg, 82.0)

            vert_sep = abs(float(hp_mean[1] - sh_mean[1]))
            shoulder_hip_compact = vert_sep < (0.28 * max(box_w, box_h))
        else:
            # Fallback to upper-body vs lower-body keypoints if shoulders or hips are occluded
            upper = [
                keypoints_xy[idx]
                for idx in (KP_NOSE, KP_LEFT_SHOULDER, KP_RIGHT_SHOULDER)
                if keypoints_conf[idx] >= keypoint_conf_threshold
            ]
            lower = [
                keypoints_xy[idx]
                for idx in (KP_LEFT_HIP, KP_RIGHT_HIP, KP_LEFT_KNEE, KP_RIGHT_KNEE, KP_LEFT_ANKLE, KP_RIGHT_ANKLE)
                if keypoints_conf[idx] >= keypoint_conf_threshold
            ]
            if upper and lower:
                has_valid_torso = True
                up_mean = np.mean(upper, axis=0)
                lo_mean = np.mean(lower, axis=0)
                dx = float(up_mean[0] - lo_mean[0])
                dy = float(lo_mean[1] - up_mean[1])
                torso_angle_deg = abs(math.degrees(math.atan2(abs(dx), max(1e-3, abs(dy)))))
                if dy <= 0:
                    torso_angle_deg = max(torso_angle_deg, 82.0)
                shoulder_hip_compact = abs(dy) < (0.30 * max(box_w, box_h))

    # Cue 1: Horizontal torso orientation relative to vertical axis
    cue_torso_horizontal = has_valid_torso and torso_angle_deg >= 52.0
    # Cue 2: Bounding box width-to-height ratio indicates horizontal profile
    cue_bbox_horizontal = aspect_ratio >= 1.15
    # Cue 3: Shoulder and hip vertical collapse (not just upright sitting)
    cue_shoulder_hip = has_valid_torso and shoulder_hip_compact

    # Cue 4: Sudden posture change compared to previous observation
    if prev_state is not None:
        prev_angle = prev_state.get("torso_angle_deg", 0.0)
        prev_cy = prev_state.get("center_y", center_y)
        angle_jump = torso_angle_deg - prev_angle
        downward_drop = (center_y - prev_cy) / max(1.0, box_h)
        if angle_jump >= 28.0 or downward_drop >= 0.22:
            sudden_change = True

    cues_active = sum(
        [
            int(cue_torso_horizontal),
            int(cue_bbox_horizontal),
            int(cue_shoulder_hip),
            int(sudden_change),
        ]
    )
    # Require multiple posture cues when torso keypoints are visible, or a strongly
    # horizontal person bounding box (>= 1.65x wider than tall) when pose keypoints are missing.
    strongly_horizontal_bbox = aspect_ratio >= 1.65
    is_lying_candidate = (
        (cue_torso_horizontal and cue_bbox_horizontal)
        or (cues_active >= 2 and (cue_torso_horizontal or cue_bbox_horizontal))
        or (not has_valid_torso and strongly_horizontal_bbox)
    )

    return {
        "torso_angle_deg": float(torso_angle_deg),
        "aspect_ratio": float(aspect_ratio),
        "center_y": float(center_y),
        "cue_torso_horizontal": cue_torso_horizontal,
        "cue_bbox_horizontal": cue_bbox_horizontal,
        "cue_shoulder_hip": cue_shoulder_hip,
        "sudden_change": sudden_change,
        "cues_active": cues_active,
        "is_lying_candidate": bool(is_lying_candidate),
    }


class FallDetector:
    """Tracks person posture over time using YOLOv8n-Pose and flags sustained falls."""

    def __init__(self, preserve_sec: float = 2.0) -> None:
        self.preserve_sec = float(preserve_sec)
        self._person_history: Dict[int, Dict[str, Any]] = {}
        self._last_results: List[Dict[str, Any]] = []
        self._last_pose_time: float = 0.0
        self._next_synthetic_id: int = 10000

    def reset(self) -> None:
        self._person_history.clear()
        self._last_results = []
        self._last_pose_time = 0.0

    def detect(
        self,
        pose_model: Any,
        frame_bgr: np.ndarray,
        conf_threshold: float = 0.35,
        keypoint_conf_threshold: float = 0.30,
        persistence_sec: float = 2.5,
        imgsz: int = 416,
        device: str = "cpu",
        zone_manager: Optional[ZoneManager] = None,
        run_inference: bool = True,
        current_time: Optional[float] = None,
        person_detections: Optional[List[Dict[str, Any]]] = None,
    ) -> List[Dict[str, Any]]:
        """Run or reuse pose estimation and evaluate fall candidates."""
        now = current_time if current_time is not None else time.monotonic()

        if not run_inference or pose_model is None:
            if (now - self._last_pose_time) <= self.preserve_sec:
                return self._last_results
            return []

        if frame_bgr is None or frame_bgr.size == 0:
            return []

        h, w = frame_bgr.shape[:2]
        results = None
        try:
            results = pose_model.track(
                source=frame_bgr,
                persist=True,
                tracker="bytetrack.yaml",
                conf=float(conf_threshold),
                imgsz=int(imgsz),
                device=device,
                verbose=False,
            )
        except Exception:
            results = pose_model.predict(
                source=frame_bgr,
                conf=float(conf_threshold),
                imgsz=int(imgsz),
                device=device,
                verbose=False,
            )

        candidates: List[Dict[str, Any]] = []
        seen_ids: set[int] = set()

        if results:
            res = results[0]
            boxes = res.boxes
            kps = res.keypoints
            if boxes is not None and len(boxes) > 0:
                xyxy_arr = boxes.xyxy.cpu().numpy()
                id_arr = (
                    boxes.id.cpu().numpy().astype(int)
                    if boxes.id is not None
                    else None
                )
                kp_xy_all = (
                    kps.xy.cpu().numpy() if kps is not None and kps.xy is not None else None
                )
                kp_conf_all = (
                    kps.conf.cpu().numpy()
                    if kps is not None and kps.conf is not None
                    else None
                )

                for i, bbox_raw in enumerate(xyxy_arr):
                    bbox = tuple(float(v) for v in bbox_raw)
                    tid = (
                        int(id_arr[i])
                        if id_arr is not None
                        else self._associate_centroid(bbox, seen_ids)
                    )
                    seen_ids.add(tid)

                    kp_xy = kp_xy_all[i] if kp_xy_all is not None else None
                    kp_conf = kp_conf_all[i] if kp_conf_all is not None else None

                    prev_state = self._person_history.get(tid)
                    candidates.append(
                        self._evaluate_and_record_candidate(
                            tid=tid,
                            bbox=bbox,  # type: ignore[arg-type]
                            kp_xy=kp_xy,
                            kp_conf=kp_conf,
                            keypoint_conf_threshold=keypoint_conf_threshold,
                            persistence_sec=persistence_sec,
                            prev_state=prev_state,
                            now=now,
                            w=w,
                            h=h,
                            zone_manager=zone_manager,
                        )
                    )

        # Fallback: check horizontal person detections missed by full-frame pose model
        if person_detections:
            pose_bboxes = [c["bbox"] for c in candidates]
            for det in person_detections:
                bbox_raw = det.get("bbox")
                if not bbox_raw or len(bbox_raw) != 4:
                    continue
                bbox = tuple(float(v) for v in bbox_raw)
                box_w = max(1.0, bbox[2] - bbox[0])
                box_h = max(1.0, bbox[3] - bbox[1])
                if (box_w / box_h) < 1.45:
                    continue
                if any(self._bbox_iou(bbox, pb) >= 0.30 for pb in pose_bboxes):
                    continue

                kp_xy, kp_conf = self._infer_pose_on_crop(
                    pose_model=pose_model,
                    frame_bgr=frame_bgr,
                    bbox=bbox,  # type: ignore[arg-type]
                    conf_threshold=min(0.20, float(conf_threshold)),
                    device=device,
                )

                raw_tid = det.get("track_id")
                if raw_tid is not None and int(raw_tid) not in seen_ids:
                    tid = int(raw_tid)
                else:
                    tid = self._associate_centroid(bbox, seen_ids)  # type: ignore[arg-type]
                seen_ids.add(tid)

                prev_state = self._person_history.get(tid)
                candidates.append(
                    self._evaluate_and_record_candidate(
                        tid=tid,
                        bbox=bbox,  # type: ignore[arg-type]
                        kp_xy=kp_xy,
                        kp_conf=kp_conf,
                        keypoint_conf_threshold=keypoint_conf_threshold,
                        persistence_sec=persistence_sec,
                        prev_state=prev_state,
                        now=now,
                        w=w,
                        h=h,
                        zone_manager=zone_manager,
                    )
                )

        # Prune stale history entries (> 8 seconds unseen)
        stale_ids = [
            tid
            for tid, state in self._person_history.items()
            if (now - state.get("last_seen", now)) > 8.0
        ]
        for tid in stale_ids:
            self._person_history.pop(tid, None)

        self._last_results = candidates
        self._last_pose_time = now
        return candidates

    def _evaluate_and_record_candidate(
        self,
        tid: int,
        bbox: Tuple[float, float, float, float],
        kp_xy: Optional[np.ndarray],
        kp_conf: Optional[np.ndarray],
        keypoint_conf_threshold: float,
        persistence_sec: float,
        prev_state: Optional[Dict[str, Any]],
        now: float,
        w: int,
        h: int,
        zone_manager: Optional[ZoneManager],
    ) -> Dict[str, Any]:
        cues = evaluate_pose_cues(
            bbox=bbox,
            keypoints_xy=kp_xy,
            keypoints_conf=kp_conf,
            keypoint_conf_threshold=keypoint_conf_threshold,
            prev_state=prev_state,
        )

        lying_started = prev_state.get("lying_started_at") if prev_state else None
        saw_sudden = prev_state.get("saw_sudden", False) if prev_state else False

        if cues["is_lying_candidate"]:
            if lying_started is None:
                lying_started = now
            saw_sudden = saw_sudden or cues["sudden_change"]
            duration = now - lying_started
        else:
            lying_started = None
            saw_sudden = False
            duration = 0.0

        confirmed = bool(cues["is_lying_candidate"] and duration >= persistence_sec)
        if confirmed:
            label = "Possible Fall" if saw_sudden else "Sustained Lying Posture"
        elif cues["is_lying_candidate"]:
            label = "Posture Monitoring"
        else:
            label = "Normal Posture"
        # Temporal state machine label (NORMAL -> UNSTABLE/POSSIBLE -> FALL/LYING).
        state = {
            "Normal Posture": "NORMAL",
            "Posture Monitoring": "POSSIBLE_FALL",
            "Possible Fall": "FALL_DETECTED",
            "Sustained Lying Posture": "SUSTAINED_LYING",
        }[label]

        cx = (bbox[0] + bbox[2]) / 2.0
        cy = (bbox[1] + bbox[3]) / 2.0
        self._person_history[tid] = {
            "centroid": (cx, cy),
            "torso_angle_deg": cues["torso_angle_deg"],
            "center_y": cues["center_y"],
            "lying_started_at": lying_started,
            "saw_sudden": saw_sudden,
            "last_seen": now,
        }

        zone_name = self._find_zone_name(bbox, w, h, zone_manager)
        return {
            "track_id": tid,
            "bbox": bbox,
            "keypoints_xy": kp_xy,
            "keypoints_conf": kp_conf,
            "torso_angle_deg": cues["torso_angle_deg"],
            "aspect_ratio": cues["aspect_ratio"],
            "duration_sec": duration,
            "confirmed_candidate": confirmed,
            "label": label,
            "state": state,
            "cue_flags": {
                k: bool(cues[k])
                for k in cues
                if k.startswith("cue_") and isinstance(cues[k], bool)
            },
            "zone_name": zone_name,
        }

    @staticmethod
    def _bbox_iou(
        box_a: Tuple[float, float, float, float],
        box_b: Tuple[float, float, float, float],
    ) -> float:
        ax1, ay1, ax2, ay2 = box_a
        bx1, by1, bx2, by2 = box_b
        ix1 = max(ax1, bx1)
        iy1 = max(ay1, by1)
        ix2 = min(ax2, bx2)
        iy2 = min(ay2, by2)
        iw = max(0.0, ix2 - ix1)
        ih = max(0.0, iy2 - iy1)
        inter = iw * ih
        if inter <= 0.0:
            return 0.0
        area_a = max(1.0, (ax2 - ax1) * (ay2 - ay1))
        area_b = max(1.0, (bx2 - bx1) * (by2 - by1))
        return inter / max(1.0, area_a + area_b - inter)

    @staticmethod
    def _infer_pose_on_crop(
        pose_model: Any,
        frame_bgr: np.ndarray,
        bbox: Tuple[float, float, float, float],
        conf_threshold: float,
        device: str,
    ) -> Tuple[Optional[np.ndarray], Optional[np.ndarray]]:
        """Run pose estimation on a padded person crop (and 90-deg rotation if needed)."""
        if pose_model is None or frame_bgr is None or frame_bgr.size == 0:
            return None, None
        h, w = frame_bgr.shape[:2]
        x1, y1, x2, y2 = bbox
        pad_x = max(16.0, 0.25 * (x2 - x1))
        pad_y = max(16.0, 0.45 * (y2 - y1))
        cx1 = max(0, int(round(x1 - pad_x)))
        cy1 = max(0, int(round(y1 - pad_y)))
        cx2 = min(w, int(round(x2 + pad_x)))
        cy2 = min(h, int(round(y2 + pad_y)))
        if (cx2 - cx1) < 16 or (cy2 - cy1) < 16:
            return None, None

        crop = frame_bgr[cy1:cy2, cx1:cx2]
        try:
            res = pose_model.predict(
                source=crop,
                conf=float(conf_threshold),
                imgsz=320,
                device=device,
                verbose=False,
            )
            if res and res[0].keypoints is not None and len(res[0].keypoints) > 0:
                kps = res[0].keypoints
                if kps.xy is not None and kps.conf is not None:
                    kp_xy = kps.xy[0].cpu().numpy().copy()
                    kp_xy[:, 0] += cx1
                    kp_xy[:, 1] += cy1
                    kp_conf = kps.conf[0].cpu().numpy().copy()
                    return kp_xy, kp_conf

            # Try 90-degree clockwise rotation so horizontal bodies look upright to pose model
            rot = cv2.rotate(crop, cv2.ROTATE_90_CLOCKWISE)
            ch = crop.shape[0]
            res_rot = pose_model.predict(
                source=rot,
                conf=float(conf_threshold),
                imgsz=320,
                device=device,
                verbose=False,
            )
            if res_rot and res_rot[0].keypoints is not None and len(res_rot[0].keypoints) > 0:
                kps = res_rot[0].keypoints
                if kps.xy is not None and kps.conf is not None:
                    r_xy = kps.xy[0].cpu().numpy()
                    # Inverse of ROTATE_90_CLOCKWISE: (rx, ry) -> (ry, ch - 1 - rx)
                    orig_xy = np.empty_like(r_xy)
                    orig_xy[:, 0] = r_xy[:, 1] + cx1
                    orig_xy[:, 1] = (ch - 1.0 - r_xy[:, 0]) + cy1
                    kp_conf = kps.conf[0].cpu().numpy().copy()
                    return orig_xy, kp_conf
        except Exception:
            pass
        return None, None

    def _associate_centroid(
        self, bbox: Tuple[float, float, float, float], exclude_ids: set[int]
    ) -> int:
        cx = (bbox[0] + bbox[2]) / 2.0
        cy = (bbox[1] + bbox[3]) / 2.0
        best_id: Optional[int] = None
        best_dist = 75.0
        for tid, state in self._person_history.items():
            if tid in exclude_ids:
                continue
            px, py = state.get("centroid", (cx, cy))
            dist = math.hypot(cx - px, cy - py)
            if dist < best_dist:
                best_dist = dist
                best_id = tid
        if best_id is not None:
            return best_id
        self._next_synthetic_id += 1
        return self._next_synthetic_id

    @staticmethod
    def _find_zone_name(
        bbox: Tuple[float, float, float, float],
        w: int,
        h: int,
        zone_manager: Optional[ZoneManager],
    ) -> str:
        if zone_manager is None:
            return "General View"
        bx, by = get_bottom_center_norm(bbox, w, h)
        for z in zone_manager.get_enabled_zones():
            if is_point_in_zone(bx, by, z):
                return z.name
        return "General View"

    @staticmethod
    def draw_pose_results(
        frame_bgr: np.ndarray,
        fall_results: List[Dict[str, Any]],
        keypoint_conf_threshold: float = 0.30,
    ) -> np.ndarray:
        """Draw pose skeletons and highlight suspected fall candidates."""
        annotated = frame_bgr.copy()
        for item in fall_results:
            label = item["label"]
            is_alert = label in ("Possible Fall", "Sustained Lying Posture")
            color = (0, 0, 255) if is_alert else (0, 215, 255) if label == "Posture Monitoring" else (80, 220, 100)

            kp_xy = item.get("keypoints_xy")
            kp_conf = item.get("keypoints_conf")
            if kp_xy is not None and kp_conf is not None:
                for i, j in SKELETON_EDGES:
                    if kp_conf[i] >= keypoint_conf_threshold and kp_conf[j] >= keypoint_conf_threshold:
                        p1 = (int(round(kp_xy[i][0])), int(round(kp_xy[i][1])))
                        p2 = (int(round(kp_xy[j][0])), int(round(kp_xy[j][1])))
                        cv2.line(annotated, p1, p2, color, 2)
                for k_idx in range(min(17, len(kp_xy))):
                    if kp_conf[k_idx] >= keypoint_conf_threshold:
                        pt = (int(round(kp_xy[k_idx][0])), int(round(kp_xy[k_idx][1])))
                        cv2.circle(annotated, pt, 3, color, -1)

            if is_alert or label == "Posture Monitoring":
                x1, y1, x2, y2 = [int(round(v)) for v in item["bbox"]]
                cv2.rectangle(annotated, (x1, y1), (x2, y2), color, 3 if is_alert else 2)
                text = f"{label} ({item['duration_sec']:.1f}s)"
                cv2.putText(
                    annotated,
                    text,
                    (x1, max(18, y1 - 8)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.55,
                    color,
                    2,
                    cv2.LINE_AA,
                )
        return annotated
