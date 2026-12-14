"""Video capture, frame preprocessing, AI pipeline orchestration, and thread-safe worker."""

from __future__ import annotations

import logging
import os
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional

import cv2
import numpy as np

from config import DEFAULT_SETTINGS, SUPPORTED_VIDEO_EXTENSIONS
from core.alert_engine import AlertEngine
from core.model_manager import ModelManager
from core.notifier import NotificationDispatcher
from core.risk_engine import RiskEngine
from core.zone_manager import ZoneManager
from detection.crowd_detector import CrowdDetector
from detection.csrnet_detector import CSRNetDetector
from detection.fall_detector import FallDetector
from detection.heatmap_generator import HeatmapGenerator
from detection.motion_detector import MotionDetector
from detection.pathway_detector import PathwayDetector
from utils.database import DatabaseManager
from utils.helpers import format_video_timestamp, now_iso

logger = logging.getLogger(__name__)


class VideoProcessor:
    """Orchestrates video capture and all AI safety detection modules."""

    def __init__(
        self,
        db: DatabaseManager,
        model_manager: ModelManager,
        settings: Optional[Dict[str, Any]] = None,
        zones: Optional[List[Dict[str, Any]]] = None,
    ) -> None:
        self.db = db
        self.model_manager = model_manager
        self._lock = threading.RLock()

        self.settings: Dict[str, Any] = dict(DEFAULT_SETTINGS)
        if settings:
            self.settings.update(settings)

        self.zone_manager = ZoneManager(zones)
        self.crowd_detector = CrowdDetector(
            max_history=int(self.settings.get("max_history_points", 300))
        )
        self.fall_detector = FallDetector()
        self.pathway_detector = PathwayDetector()
        self.motion_detector = MotionDetector()
        self.csrnet_detector = CSRNetDetector(device=self.model_manager.device)
        self._last_csrnet_summary: Dict[str, Any] = {
            "available": False,
            "estimated_count": None,
            "status": "not_run",
            "model_name": self.csrnet_detector.status["model_name"],
        }
        self.heatmap_generator = HeatmapGenerator()
        self.notifier = NotificationDispatcher(db=self.db, settings=self.settings)
        self.alert_engine = AlertEngine(
            db=self.db,
            cooldown_sec=float(self.settings.get("alert_cooldown_sec", 10.0)),
            notifier=self.notifier,
        )

        # Runtime state
        self.status: str = "Offline"  # Active | Processing | Paused | Completed | Offline
        self.error_message: Optional[str] = None
        self.is_running: bool = False
        self.is_live_source: bool = False
        self.is_paused: bool = False
        self.loop_playback: bool = False
        self.playback_speed: float = 1.0
        self.source_label: str = "None"
        self._source_value: Any = None
        self.total_frames: int = 0
        self.source_fps: float = 25.0
        self.duration_sec: float = 0.0
        self.current_sec: float = 0.0
        self._pending_seek_sec: Optional[float] = None

        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._cap: Optional[cv2.VideoCapture] = None

        # Telemetry & bounded history
        max_hist = int(self.settings.get("max_history_points", 300))
        self.latest_frame_rgb: Optional[np.ndarray] = None
        self.latest_telemetry: Dict[str, Any] = self._default_telemetry()
        self.telemetry_history: Deque[Dict[str, Any]] = deque(maxlen=max_hist)
        self.recent_alerts: Deque[Dict[str, Any]] = deque(maxlen=25)
        self._clip_buffer: Deque[np.ndarray] = deque(maxlen=24)

        self.total_frames_read: int = 0
        self.processed_frames: int = 0
        self.skipped_frames: int = 0
        self.last_inference_ms: float = 0.0
        self.processing_fps: float = 0.0
        self.last_processed_at: Optional[str] = None
        self.monitoring_started_at: Optional[float] = None
        self._last_db_metric_time: float = 0.0

    def _default_telemetry(self) -> Dict[str, Any]:
        return {
            "people_count": 0,
            "peak_count": 0,
            "avg_count": 0.0,
            "unique_tracked_count": 0,
            "entry_count": 0,
            "exit_count": 0,
            "active_track_ids": [],
            "csrnet": {
                "available": False,
                "estimated_count": None,
                "status": "not_run",
                "model_name": "csrnet_shanghaitech_best.pth",
            },
            "trend_label": "Stable",
            "trend_slope": 0.0,
            "max_density": None,
            "zone_stats": {},
            "pathway_results": {},
            "fall_results": [],
            "motion_result": {
                "intensity": 0.0,
                "baseline": 0.0,
                "high_motion_ratio": 0.0,
                "dominant_angle_deg": 0.0,
                "direction_consistency": 0.0,
                "classification": "Normal Movement",
                "alert_triggered": False,
            },
            "risk": {
                "risk_level": "Low",
                "risk_score": 0,
                "factors": [],
                "blocked_pathways": 0,
                "occupied_pathways": 0,
                "suspected_falls": 0,
            },
            "video_timestamp": "00:00",
            "processing_fps": 0.0,
            "inference_ms": 0.0,
        }

    def update_configuration(
        self,
        settings: Dict[str, Any],
        zones: Optional[List[Dict[str, Any]]] = None,
    ) -> None:
        """Thread-safely update runtime detection settings and zones."""
        with self._lock:
            self.settings.update(settings)
            self.notifier.update_settings(self.settings)
            self.alert_engine.set_cooldown(
                float(self.settings.get("alert_cooldown_sec", 10.0))
            )
            if zones is not None:
                self.zone_manager.update_zones(zones)

    def start(
        self,
        source: Any,
        source_label: str,
        is_live: bool = False,
    ) -> tuple[bool, str]:
        """Validate source and start background frame processing."""
        self.stop()

        ok, err = self._validate_source(source, is_live)
        if not ok:
            with self._lock:
                self.status = "Offline"
                self.error_message = err
            return False, err

        with self._lock:
            self.crowd_detector.reset()
            self.fall_detector.reset()
            self.pathway_detector.reset()
            self.motion_detector.reset()
            self.heatmap_generator.reset()
            self.alert_engine.reset()
            self.model_manager.reset_trackers()
            self.latest_telemetry = self._default_telemetry()
            self.telemetry_history.clear()
            self._clip_buffer.clear()
            self.total_frames_read = 0
            self.processed_frames = 0
            self.skipped_frames = 0
            self._source_value = source
            self.source_label = source_label
            self.is_live_source = is_live
            self.is_paused = False
            self.total_frames = 0
            self.duration_sec = 0.0
            self.current_sec = 0.0
            self._pending_seek_sec = None
            self.error_message = None
            self.status = "Processing"
            self.is_running = True
            self.monitoring_started_at = time.monotonic()
            self._stop_event.clear()

        self._thread = threading.Thread(
            target=self._run_loop, name="FestivalGuardVideoWorker", daemon=True
        )
        self._thread.start()
        return True, "Monitoring started."

    def pause(self) -> bool:
        """Pause playback while keeping the capture handle open."""
        with self._lock:
            if not self.is_running:
                return False
            self.is_paused = True
            if self.status == "Active":
                self.status = "Paused"
            return True

    def resume(self) -> bool:
        """Resume paused playback."""
        with self._lock:
            if not self.is_running:
                return False
            self.is_paused = False
            if self.status == "Paused":
                self.status = "Active"
            return True

    def replay(self) -> tuple[bool, str]:
        """Restart the last recorded video source from 00:00."""
        with self._lock:
            src = self._source_value
            label = self.source_label
            is_live = self.is_live_source
        if src is None or is_live:
            return False, "Replay is only available after running a recorded video."
        return self.start(src, label, is_live=False)

    def seek(self, seconds: float) -> bool:
        """Seek a recorded video to a target timestamp in seconds."""
        target = max(0.0, float(seconds))
        with self._lock:
            if self.is_live_source or self._source_value is None:
                return False
            was_running = self.is_running
            src = self._source_value
            label = self.source_label
            if was_running:
                self._pending_seek_sec = target
                return True
        ok, _ = self.start(src, label, is_live=False)
        if ok:
            with self._lock:
                self._pending_seek_sec = target
        return ok

    def set_playback_options(
        self,
        loop: Optional[bool] = None,
        speed: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Update loop and playback speed options thread-safely."""
        with self._lock:
            if loop is not None:
                self.loop_playback = bool(loop)
            if speed is not None:
                self.playback_speed = min(4.0, max(0.25, float(speed)))
            return {
                "loop_playback": self.loop_playback,
                "playback_speed": self.playback_speed,
            }

    def get_source_file_path(self) -> Optional[Path]:
        """Return the local file path if the active/last source is a recorded file."""
        with self._lock:
            src = self._source_value
            is_live = self.is_live_source
        if is_live or not isinstance(src, (str, Path)):
            return None
        p = Path(src)
        return p if p.exists() and p.is_file() else None

    def stop(self) -> None:
        """Stop background processing and release video capture resources."""
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=3.0)
        self._thread = None
        self._release_capture()
        with self._lock:
            self.is_running = False
            self.is_paused = False
            if self.status in ("Active", "Processing", "Paused"):
                self.status = "Offline"

    @property
    def csrnet_status(self) -> Dict[str, Any]:
        return dict(self.csrnet_detector.status)

    def reset(self) -> None:
        """Stop processing and clear transient runtime counters and buffers."""
        self.stop()
        with self._lock:
            self._last_csrnet_summary = {
                "available": False,
                "estimated_count": None,
                "status": "not_run",
                "model_name": self.csrnet_detector.status["model_name"],
            }
            self.crowd_detector.reset()
            self.fall_detector.reset()
            self.pathway_detector.reset()
            self.motion_detector.reset()
            self.heatmap_generator.reset()
            self.alert_engine.reset()
            self.model_manager.reset_trackers()
            self.latest_frame_rgb = None
            self.latest_telemetry = self._default_telemetry()
            self.telemetry_history.clear()
            self.recent_alerts.clear()
            self._clip_buffer.clear()
            self.total_frames_read = 0
            self.processed_frames = 0
            self.skipped_frames = 0
            self.last_inference_ms = 0.0
            self.processing_fps = 0.0
            self.last_processed_at = None
            self.monitoring_started_at = None
            self.error_message = None
            self.status = "Offline"

    def _release_capture(self) -> None:
        if self._cap is not None:
            try:
                self._cap.release()
            except Exception:
                pass
            self._cap = None

    @staticmethod
    def _validate_source(source: Any, is_live: bool) -> tuple[bool, str]:
        if source is None or (isinstance(source, str) and not source.strip()):
            return False, "No video source selected."
        if not is_live and isinstance(source, (str, Path)):
            p = Path(source)
            if not p.exists():
                return False, f"Video file not found: {p}"
            if p.suffix.lower() not in SUPPORTED_VIDEO_EXTENSIONS:
                return (
                    False,
                    f"Unsupported video format '{p.suffix}'. Supported: {', '.join(SUPPORTED_VIDEO_EXTENSIONS)}",
                )
        if is_live and isinstance(source, str):
            lower = source.strip().lower()
            if not (
                lower.startswith("rtsp://")
                or lower.startswith("http://")
                or lower.startswith("https://")
            ):
                return (
                    False,
                    "Invalid stream URL. Expected rtsp://, http://, or https://.",
                )
        return True, ""

    def _open_capture(self) -> cv2.VideoCapture:
        """Open video source, trying DirectShow fallback on Windows for webcam indices."""
        cap = cv2.VideoCapture(self._source_value)
        if not cap.isOpened() and os.name == "nt" and isinstance(self._source_value, int):
            cap.release()
            cap = cv2.VideoCapture(self._source_value, cv2.CAP_DSHOW)
        return cap

    def _run_loop(self) -> None:
        cap = self._open_capture()
        if not cap.isOpened():
            hint = (
                " Try Webcam Device Index 0 or ensure no other app is using the camera."
                if isinstance(self._source_value, int)
                else ""
            )
            msg = f"Unable to open video source: {self.source_label}.{hint}"
            logger.error(msg)
            with self._lock:
                self.status = "Offline"
                self.error_message = msg
                self.is_running = False
            self.alert_engine.record_camera_offline(
                str(self.settings.get("camera_name", "Camera")), msg
            )
            return

        self._cap = cap
        source_fps = cap.get(cv2.CAP_PROP_FPS)
        if not source_fps or source_fps <= 1.0 or source_fps > 120.0:
            source_fps = 25.0
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        duration_sec = (
            round(float(total_frames) / float(source_fps), 2)
            if (not self.is_live_source and total_frames > 0)
            else 0.0
        )
        with self._lock:
            self.source_fps = float(source_fps)
            self.total_frames = total_frames
            self.duration_sec = duration_sec

        det_model = self.model_manager.load_detection_model()
        pose_model = (
            self.model_manager.load_pose_model()
            if self.settings.get("enable_fall", True)
            else None
        )
        if det_model is None and self.settings.get("enable_crowd", True):
            err = (
                self.model_manager.det_status.get("error")
                or "YOLOv8n model could not be loaded."
            )
            with self._lock:
                self.status = "Offline"
                self.error_message = err
                self.is_running = False
            self._release_capture()
            return

        with self._lock:
            self.status = "Active"

        frame_idx = 0
        consecutive_failures = 0

        try:
            while not self._stop_event.is_set():
                # Handle pending seek before pause wait so scrubbing while paused updates the frame
                seek_target: Optional[float] = None
                with self._lock:
                    if self._pending_seek_sec is not None:
                        seek_target = self._pending_seek_sec
                        self._pending_seek_sec = None
                    paused = self.is_paused

                if seek_target is not None and not self.is_live_source:
                    target_frame = int(round(seek_target * source_fps))
                    if total_frames > 0:
                        target_frame = max(0, min(target_frame, total_frames - 1))
                    cap.set(cv2.CAP_PROP_POS_FRAMES, target_frame)
                    frame_idx = target_frame
                    self.motion_detector.reset()
                elif paused:
                    time.sleep(0.08)
                    continue

                loop_t0 = time.perf_counter()
                ret, frame = cap.read()
                if not ret or frame is None or frame.size == 0:
                    if not self.is_live_source and frame_idx > 0:
                        with self._lock:
                            should_loop = self.loop_playback
                        if should_loop:
                            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                            frame_idx = 0
                            self.motion_detector.reset()
                            self.model_manager.reset_trackers()
                            continue
                        with self._lock:
                            self.status = "Completed"
                            self.is_running = False
                            self.is_paused = False
                            self.current_sec = self.duration_sec or self.current_sec
                        break
                    consecutive_failures += 1
                    if consecutive_failures >= 5:
                        msg = f"Stream disconnected or corrupted frames from {self.source_label}"
                        logger.warning(msg)
                        with self._lock:
                            self.status = "Offline"
                            self.error_message = msg
                            self.is_running = False
                        self.alert_engine.record_camera_offline(
                            str(self.settings.get("camera_name", "Camera")), msg
                        )
                        break
                    time.sleep(0.1)
                    continue

                consecutive_failures = 0
                frame_idx += 1
                with self._lock:
                    self.total_frames_read += 1
                    frame_interval = max(1, int(self.settings.get("frame_interval", 2)))

                if (frame_idx - 1) % frame_interval != 0 and seek_target is None:
                    with self._lock:
                        self.skipped_frames += 1
                    continue

                if self.is_live_source:
                    elapsed_sec = time.monotonic() - (
                        self.monitoring_started_at or time.monotonic()
                    )
                    logic_time = time.monotonic()
                else:
                    pos_msec = cap.get(cv2.CAP_PROP_POS_MSEC)
                    if pos_msec and pos_msec > 0:
                        elapsed_sec = pos_msec / 1000.0
                    else:
                        elapsed_sec = float(frame_idx) / float(source_fps)
                    logic_time = elapsed_sec
                    with self._lock:
                        self.current_sec = round(elapsed_sec, 2)

                video_ts = format_video_timestamp(elapsed_sec)

                # Load pose model dynamically if toggled on during run
                if self.settings.get("enable_fall", True) and pose_model is None:
                    pose_model = self.model_manager.load_pose_model()

                self.process_single_frame(
                    frame_bgr=frame,
                    det_model=det_model,
                    pose_model=pose_model,
                    video_timestamp=video_ts,
                    logic_time=logic_time,
                    persist_metric=True,
                )

                # Pace recorded video playback according to speed while keeping UI responsive
                if not self.is_live_source:
                    with self._lock:
                        spd = max(0.25, float(self.playback_speed))
                    target_step = float(frame_interval) / (float(source_fps) * spd)
                    elapsed_step = time.perf_counter() - loop_t0
                    remaining = target_step - elapsed_step
                    if remaining > 0.005:
                        time.sleep(min(remaining, 0.5))
                    else:
                        time.sleep(0.01)
                else:
                    time.sleep(0.01)
        except Exception as exc:
            logger.exception("Unexpected error in video worker: %s", exc)
            with self._lock:
                self.status = "Offline"
                self.error_message = f"Processing error: {exc}"
                self.is_running = False
        finally:
            self._release_capture()
            with self._lock:
                self.is_running = False
                if self.status == "Active":
                    self.status = "Offline"

    def process_single_frame(
        self,
        frame_bgr: np.ndarray,
        det_model: Any = None,
        pose_model: Any = None,
        video_timestamp: str = "00:00",
        logic_time: Optional[float] = None,
        persist_metric: bool = True,
    ) -> Dict[str, Any]:
        """Process a single BGR frame through all enabled AI safety modules."""
        t_start = time.perf_counter()
        now_logic = logic_time if logic_time is not None else time.monotonic()

        with self._lock:
            cfg = dict(self.settings)

        # Resize oversized inputs for predictable 8 GB RAM / CPU performance
        h, w = frame_bgr.shape[:2]
        if w > 960:
            scale = 960.0 / float(w)
            frame_bgr = cv2.resize(frame_bgr, (960, max(1, int(round(h * scale)))))
            h, w = frame_bgr.shape[:2]

        conf = float(cfg.get("confidence_threshold", 0.35))
        imgsz = int(cfg.get("inference_size", 416))
        device = self.model_manager.device
        use_tracking = bool(cfg.get("use_tracking", True))

        # 1. Crowd & obstruction detection
        if cfg.get("enable_crowd", True) or cfg.get("enable_pathway", True):
            crowd_res = self.crowd_detector.detect(
                model=det_model,
                frame_bgr=frame_bgr,
                conf_threshold=conf,
                imgsz=imgsz,
                device=device,
                use_tracking=use_tracking,
            )
        else:
            crowd_res = {
                "person_detections": [],
                "object_detections": [],
                "person_count": 0,
                "peak_count": self.crowd_detector.peak_count,
                "avg_count": self.crowd_detector.average_count,
                "trend_label": "Stable",
                "trend_slope": 0.0,
                "unique_tracked_count": len(self.crowd_detector._seen_track_ids),
                "entry_count": self.crowd_detector.entry_count,
                "exit_count": self.crowd_detector.exit_count,
                "active_track_ids": sorted(self.crowd_detector._active_track_ids),
            }

        person_dets = crowd_res["person_detections"]
        object_dets = crowd_res["object_detections"]

        # 2. Zone-wise crowd analysis
        density_thresholds = {
            "low_max": float(cfg.get("density_low_max", 1.0)),
            "moderate_max": float(cfg.get("density_moderate_max", 2.0)),
            "high_max": float(cfg.get("density_high_max", 4.0)),
        }
        zone_stats = self.zone_manager.analyze_zones(
            person_detections=person_dets,
            frame_width=w,
            frame_height=h,
            density_thresholds=density_thresholds,
        )
        densities = [
            s["estimated_density"]
            for s in zone_stats.values()
            if s.get("estimated_density") is not None
        ]
        max_density = max(densities) if densities else None

        # 3. Pathway blockage detection
        if cfg.get("enable_pathway", True):
            pathway_results = self.pathway_detector.evaluate(
                zone_manager=self.zone_manager,
                person_detections=person_dets,
                object_detections=object_dets,
                frame_width=w,
                frame_height=h,
                occupancy_count_threshold=int(cfg.get("pathway_occupancy_threshold", 3)),
                overlap_threshold=float(cfg.get("pathway_overlap_threshold", 0.22)),
                blockage_duration_sec=float(
                    cfg.get("pathway_blockage_duration_sec", 5.0)
                ),
                current_time=now_logic,
            )
        else:
            pathway_results = {}

        # 4. Pose-based fall detection (reduced frequency if configured)
        fall_results: List[Dict[str, Any]] = []
        if cfg.get("enable_fall", True) and pose_model is not None:
            pose_interval = max(1, int(cfg.get("pose_interval", 2)))
            run_pose_now = (self.processed_frames % pose_interval) == 0
            fall_results = self.fall_detector.detect(
                pose_model=pose_model,
                frame_bgr=frame_bgr,
                conf_threshold=conf,
                keypoint_conf_threshold=float(cfg.get("fall_keypoint_conf", 0.30)),
                persistence_sec=float(cfg.get("fall_persistence_sec", 2.5)),
                imgsz=imgsz,
                device=device,
                zone_manager=self.zone_manager,
                run_inference=run_pose_now,
                current_time=now_logic,
                person_detections=person_dets,
            )

        # 5. Optical flow sudden crowd movement analysis
        if cfg.get("enable_motion", True):
            motion_result = self.motion_detector.analyze(
                frame_bgr=frame_bgr,
                zone_manager=self.zone_manager,
                sensitivity=float(cfg.get("motion_sensitivity", 2.2)),
                persistence_sec=float(cfg.get("motion_persistence_sec", 2.0)),
                high_pixel_ratio_threshold=float(
                    cfg.get("motion_high_pixel_ratio_threshold", 0.18)
                ),
                current_time=now_logic,
                zone_stats=zone_stats,
                counterflow_persistence_sec=float(cfg.get("counterflow_persistence_sec", 3.0)),
                counterflow_min_intensity=float(cfg.get("counterflow_min_intensity", 0.8)),
                counterflow_tolerance_deg=float(cfg.get("counterflow_angle_tolerance_deg", 60.0)),
                bottleneck_duration_sec=float(cfg.get("bottleneck_duration_sec", 10.0)),
                bottleneck_min_people=int(cfg.get("bottleneck_min_people", 8)),
            )
        else:
            motion_result = self.motion_detector._empty_result()

        # 5b. Optional CSRNet dense crowd estimation (interval-gated, opt-in).
        csrnet_density_map = None
        if cfg.get("enable_csrnet", False):
            interval = max(1, int(cfg.get("enable_csrnet_interval", 5)))
            if (self.processed_frames % interval) == 0:
                csrnet_result = self.csrnet_detector.estimate(frame_bgr)
                csrnet_density_map = csrnet_result.pop("density_map", None)
                csrnet_result["status"] = (
                    "ok" if csrnet_result.get("available") else "unavailable"
                )
                self._last_csrnet_summary = csrnet_result
            csrnet_summary = dict(self._last_csrnet_summary)
        else:
            csrnet_summary = {
                "available": False,
                "estimated_count": None,
                "status": "disabled",
                "model_name": self.csrnet_detector.status["model_name"],
            }

        # 6. Occupancy heatmap accumulation
        self.heatmap_generator.update(person_dets, w, h)

        # 7. Risk assessment
        risk = RiskEngine.assess(
            zone_stats=zone_stats,
            pathway_results=pathway_results,
            fall_results=fall_results,
            motion_result=motion_result,
        )

        # 8. Frame annotation
        annotated = frame_bgr.copy()
        if cfg.get("enable_heatmap", False):
            annotated = self.heatmap_generator.overlay(
                annotated, alpha=float(cfg.get("heatmap_alpha", 0.42))
            )
        if cfg.get("enable_csrnet", False) and cfg.get("enable_csrnet_overlay", False) and csrnet_density_map is not None:
            annotated = self.csrnet_detector.density_overlay(annotated, csrnet_density_map)
        annotated = self.zone_manager.draw_zones(annotated, zone_stats)
        if cfg.get("enable_crowd", True) or cfg.get("enable_pathway", True):
            annotated = CrowdDetector.draw_detections(
                annotated, person_dets, object_dets
            )
        if cfg.get("enable_fall", True) and fall_results:
            annotated = FallDetector.draw_pose_results(
                annotated,
                fall_results,
                keypoint_conf_threshold=float(cfg.get("fall_keypoint_conf", 0.30)),
            )
        if cfg.get("enable_motion", True):
            annotated = MotionDetector.draw_flow_arrows(annotated, motion_result)

        # 9. Centralized Alert Engine (buffer downscaled annotated frames for short clip evidence)
        if w > 640:
            clip_scale = 640.0 / float(w)
            clip_frame = cv2.resize(annotated, (640, max(2, int(round(h * clip_scale)) & ~1)))
        else:
            clip_frame = annotated.copy()
        self._clip_buffer.append(clip_frame)
        clip_fps = max(
            2.0,
            min(15.0, float(self.source_fps or 12.0) / max(1, int(cfg.get("frame_interval", 2)))),
        )

        camera_name = str(cfg.get("camera_name", "Main Festival Cam 01"))
        new_alerts = self.alert_engine.process_frame_events(
            camera_name=camera_name,
            annotated_frame=annotated,
            zone_stats=zone_stats,
            pathway_results=pathway_results,
            fall_results=fall_results,
            motion_result=motion_result,
            overcrowding_persistence_sec=float(
                cfg.get("overcrowding_persistence_sec", 3.0)
            ),
            video_timestamp=video_timestamp,
            current_time=now_logic,
            clip_frames=list(self._clip_buffer),
            clip_fps=clip_fps,
        )

        elapsed_ms = (time.perf_counter() - t_start) * 1000.0
        fps = 1000.0 / max(1.0, elapsed_ms)

        telemetry = {
            "timestamp": now_iso(),
            "video_timestamp": video_timestamp,
            "people_count": crowd_res["person_count"],
            "peak_count": crowd_res["peak_count"],
            "avg_count": crowd_res["avg_count"],
            "unique_tracked_count": crowd_res.get("unique_tracked_count", 0),
            "entry_count": crowd_res.get("entry_count", 0),
            "exit_count": crowd_res.get("exit_count", 0),
            "active_track_ids": crowd_res.get("active_track_ids", []),
            "csrnet": csrnet_summary,
            "trend_label": crowd_res["trend_label"],
            "trend_slope": crowd_res["trend_slope"],
            "max_density": max_density,
            "zone_stats": zone_stats,
            "pathway_results": pathway_results,
            "fall_results": [
                {k: v for k, v in item.items() if k not in ("keypoints_xy", "keypoints_conf")}
                for item in fall_results
            ],
            "motion_result": {
                k: v for k, v in motion_result.items() if k != "flow_grid"
            },
            "risk": risk,
            "processing_fps": round(fps, 2),
            "inference_ms": round(elapsed_ms, 1),
        }

        if persist_metric:
            now_wall = time.monotonic()
            if (now_wall - self._last_db_metric_time) >= 1.0 or new_alerts:
                self._last_db_metric_time = now_wall
                try:
                    self.db.insert_metric(
                        camera_name=camera_name,
                        people_count=telemetry["people_count"],
                        estimated_density=max_density,
                        motion_intensity=float(motion_result.get("intensity", 0.0)),
                        risk_level=risk["risk_level"],
                        processing_fps=telemetry["processing_fps"],
                    )
                except Exception as exc:
                    logger.warning("Failed to persist monitoring metric: %s", exc)

        frame_rgb = cv2.cvtColor(annotated, cv2.COLOR_BGR2RGB)
        with self._lock:
            self.processed_frames += 1
            self.last_inference_ms = round(elapsed_ms, 1)
            self.processing_fps = round(fps, 2)
            self.last_processed_at = now_iso()
            self.latest_frame_rgb = frame_rgb
            self.latest_telemetry = telemetry
            self.telemetry_history.append(
                {
                    "timestamp": telemetry["timestamp"],
                    "video_timestamp": video_timestamp,
                    "people_count": telemetry["people_count"],
                    "max_density": max_density or 0.0,
                    "motion_intensity": float(motion_result.get("intensity", 0.0)),
                    "risk_level": risk["risk_level"],
                    "processing_fps": telemetry["processing_fps"],
                }
            )
            for alert in new_alerts:
                self.recent_alerts.appendleft(alert)

        return telemetry

    def get_snapshot(self) -> Dict[str, Any]:
        """Thread-safely retrieve latest frame, telemetry, status, and alerts."""
        with self._lock:
            return {
                "status": self.status,
                "is_running": self.is_running,
                "error_message": self.error_message,
                "source_label": self.source_label,
                "frame_rgb": self.latest_frame_rgb,
                "telemetry": self.latest_telemetry,
                "history": list(self.telemetry_history),
                "recent_alerts": list(self.recent_alerts),
                "total_frames_read": self.total_frames_read,
                "processed_frames": self.processed_frames,
                "skipped_frames": self.skipped_frames,
                "last_inference_ms": self.last_inference_ms,
                "processing_fps": self.processing_fps,
                "last_processed_at": self.last_processed_at,
                "playback": {
                    "is_live": self.is_live_source,
                    "is_paused": self.is_paused,
                    "loop_playback": self.loop_playback,
                    "playback_speed": self.playback_speed,
                    "current_sec": self.current_sec,
                    "duration_sec": self.duration_sec,
                    "can_replay": (not self.is_live_source and self._source_value is not None),
                    "has_source_video": self.get_source_file_path() is not None,
                },
            }
