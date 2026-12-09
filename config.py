"""Centralized configuration and constants for FestivalGuard AI."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, List, Tuple

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

# Keep Ultralytics settings inside workspace so sandboxed/isolated runs work cleanly
os.environ.setdefault("YOLO_CONFIG_DIR", str(BASE_DIR / "models" / ".ultralytics"))

APP_NAME = "FestivalGuard AI"
APP_SUBTITLE = "Intelligent Crowd Monitoring & Festival Safety System"
APP_VERSION = "1.1.0-MVP"
EVENT_NAME_DEFAULT = os.getenv(
    "FESTIVALGUARD_EVENT_NAME", "FestivalGuard AI Demonstration Event"
)

# Directories
DATA_DIR = BASE_DIR / "data"
MODELS_DIR = BASE_DIR / "models"
SAMPLE_VIDEOS_DIR = BASE_DIR / "sample_videos"
ASSETS_DIR = BASE_DIR / "assets"
OUTPUTS_DIR = Path(
    os.getenv("FESTIVALGUARD_OUTPUTS_DIR", str(BASE_DIR / "outputs"))
)
if not OUTPUTS_DIR.is_absolute():
    OUTPUTS_DIR = BASE_DIR / OUTPUTS_DIR
SNAPSHOTS_DIR = OUTPUTS_DIR / "snapshots"
CLIPS_DIR = OUTPUTS_DIR / "clips"
REPORTS_DIR = OUTPUTS_DIR / "reports"

DB_PATH = Path(os.getenv("FESTIVALGUARD_DB_PATH", str(DATA_DIR / "festivalguard.db")))
if not DB_PATH.is_absolute():
    DB_PATH = BASE_DIR / DB_PATH

# Option B database decision: DATABASE_URL selects the backend
# (sqlite:///... for local dev, postgresql+psycopg://... in production).
# When unset, db.session resolves the SQLite DB_PATH above.
DATABASE_URL = os.getenv("DATABASE_URL", "").strip() or None

for _directory in (
    DATA_DIR,
    DB_PATH.parent,
    MODELS_DIR,
    SAMPLE_VIDEOS_DIR,
    ASSETS_DIR,
    OUTPUTS_DIR,
    SNAPSHOTS_DIR,
    CLIPS_DIR,
    REPORTS_DIR,
):
    _directory.mkdir(parents=True, exist_ok=True)

# Model defaults
YOLO_DETECTION_MODEL = "yolov8n.pt"
YOLO_POSE_MODEL = "yolov8n-pose.pt"
DEFAULT_INFERENCE_SIZE = 416  # 416 or 640; 416 is faster on 8 GB CPU laptops

# COCO classes relevant for safety monitoring
COCO_PERSON_CLASS_ID = 0
COCO_OBSTRUCTION_CLASSES: Dict[int, str] = {
    1: "bicycle",
    2: "car",
    3: "motorcycle",
    5: "bus",
    7: "truck",
    24: "backpack",
    26: "handbag",
    28: "suitcase",
    56: "chair",
    57: "couch",
}

SUPPORTED_VIDEO_EXTENSIONS = (".mp4", ".avi", ".mov", ".mkv")

# Demonstration density thresholds (people / m^2)
DEFAULT_DENSITY_THRESHOLDS: Dict[str, float] = {
    "low_max": 1.0,
    "moderate_max": 2.0,
    "high_max": 4.0,
}

RISK_COLORS: Dict[str, str] = {
    "Low": "#22C55E",       # Green
    "Moderate": "#EAB308",  # Yellow
    "High": "#F97316",      # Orange
    "Critical": "#EF4444",  # Red
}

RISK_BGR_COLORS: Dict[str, Tuple[int, int, int]] = {
    "Low": (94, 197, 34),
    "Moderate": (8, 179, 234),
    "High": (22, 115, 249),
    "Critical": (68, 68, 239),
}

# Predefined normalized zones [x1, y1, x2, y2] in [0.0, 1.0]
DEFAULT_ZONES: List[Dict[str, object]] = [
    {
        "name": "Entry Gate",
        "x1": 0.03,
        "y1": 0.08,
        "x2": 0.34,
        "y2": 0.52,
        "area_sqm": 25.0,
        "is_pathway": False,
        "enabled": True,
        "color": "#3B82F6",
        "zone_type": "entry_gate",
        # expected_direction_deg intentionally unset: counter-flow detection
        # stays inactive until an operator configures the real flow direction
        # for this camera view (0=East/right, 90=South/down, 180=West, 270=North).
    },
    {
        "name": "Main Walkway",
        "x1": 0.35,
        "y1": 0.25,
        "x2": 0.68,
        "y2": 0.88,
        "area_sqm": 30.0,
        "is_pathway": True,
        "enabled": True,
        "color": "#F59E0B",
        "zone_type": "walkway",
    },
    {
        "name": "Stage Front",
        "x1": 0.69,
        "y1": 0.10,
        "x2": 0.97,
        "y2": 0.65,
        "area_sqm": 40.0,
        "is_pathway": False,
        "enabled": True,
        "color": "#8B5CF6",
        "zone_type": "stage_front",
    },
    {
        "name": "Emergency Exit",
        "x1": 0.03,
        "y1": 0.58,
        "x2": 0.34,
        "y2": 0.94,
        "area_sqm": 18.0,
        "is_pathway": True,
        "enabled": True,
        "color": "#EF4444",
        "zone_type": "emergency_route",
    },
]

# Default detection & alert settings
DEFAULT_SETTINGS: Dict[str, object] = {
    "event_name": EVENT_NAME_DEFAULT,
    "camera_name": "Main Festival Cam 01",
    "source_type": "Sample Video",
    "rtsp_url": "",
    "webcam_index": 0,
    "confidence_threshold": 0.35,
    "inference_size": DEFAULT_INFERENCE_SIZE,
    "frame_interval": 2,
    "pose_interval": 2,
    "use_tracking": True,
    "enable_crowd": True,
    "enable_fall": True,
    "enable_pathway": True,
    "enable_motion": True,
    "enable_heatmap": False,
    "heatmap_alpha": 0.42,
    "density_low_max": 1.0,
    "density_moderate_max": 2.0,
    "density_high_max": 4.0,
    "overcrowding_persistence_sec": 3.0,
    "pathway_occupancy_threshold": 3,
    "pathway_overlap_threshold": 0.22,
    "pathway_blockage_duration_sec": 5.0,
    "fall_persistence_sec": 2.5,
    "fall_keypoint_conf": 0.30,
    "motion_sensitivity": 2.2,
    "motion_persistence_sec": 2.0,
    "motion_high_pixel_ratio_threshold": 0.18,
    "counterflow_persistence_sec": 3.0,
    "counterflow_min_intensity": 0.8,
    "counterflow_angle_tolerance_deg": 60.0,
    "bottleneck_duration_sec": 10.0,
    "bottleneck_min_people": 8,
    "enable_csrnet": False,
    "enable_csrnet_overlay": False,
    "csrnet_model": "csrnet_shanghaitech_best.pth",
    "enable_csrnet_interval": 5,
    "alert_cooldown_sec": 10.0,
    "audible_alerts": False,
    "max_history_points": 300,
    "notifications_enabled": False,
    "notification_min_severity": "High",
    "notify_email_enabled": False,
    "notify_email_recipients": "",
    "smtp_host": "",
    "smtp_port": 587,
    "smtp_user": "",
    "smtp_from": "",
    "smtp_use_tls": True,
    "notify_webhook_enabled": False,
    "notify_webhook_url": "",
    "notify_twilio_sms_enabled": False,
    "notify_twilio_sms_to": "",
    "notify_twilio_whatsapp_enabled": False,
    "notify_twilio_whatsapp_to": "",
}

# Incident types & statuses
INCIDENT_TYPES = [
    "Overcrowding",
    "Critical Crowd Density",
    "Pathway Blockage",
    "Possible Fall",
    "Sustained Lying Posture",
    "Sudden Crowd Movement",
    "Counter-Flow Movement",
    "Potential Gate Bottleneck",
    "Potential Emergency Exit Blockage",
    "Camera Offline",
]

SEVERITY_LEVELS = ["Low", "Moderate", "High", "Critical"]
INCIDENT_STATUSES = ["Open", "Acknowledged", "Assigned", "Resolved"]

RECOMMENDED_ACTIONS: Dict[str, str] = {
    "Overcrowding": "Monitor crowd inflow, open auxiliary lanes, and deploy crowd marshals to manage density.",
    "Critical Crowd Density": "Temporarily pause zone entry, open relief corridors, and alert safety supervisor immediately.",
    "Pathway Blockage": "Inspect the affected pathway and deploy volunteers to restore safe access.",
    "Possible Fall": "Verify the suspected fall and dispatch medical or field personnel if necessary.",
    "Sustained Lying Posture": "Verify the suspected fall and dispatch medical or field personnel if necessary.",
    "Sudden Crowd Movement": "Verify the crowd movement, inspect nearby bottlenecks and coordinate with control-room personnel.",
    "Counter-Flow Movement": "Verify movement against the zone's expected direction; deploy marshals to separate flows if confirmed.",
    "Potential Gate Bottleneck": "Inspect the gate, open additional lanes and pause inflow if accumulation is confirmed.",
    "Potential Emergency Exit Blockage": "Immediately verify the emergency route is clear and dispatch volunteers to remove the obstruction.",
    "Camera Offline": "Check camera power, network connection, or video feed integrity immediately.",
}
