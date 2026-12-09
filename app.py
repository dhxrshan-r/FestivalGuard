"""FestivalGuard AI — Main Streamlit Application Entry Point."""

from __future__ import annotations

import logging
from typing import Any, Dict

import streamlit as st

from config import APP_NAME, APP_SUBTITLE, APP_VERSION
from core.model_manager import ModelManager
from dashboard.analytics import render_analytics_page
from dashboard.incidents import render_incidents_page
from dashboard.live_monitoring import render_live_monitoring_page
from dashboard.overview import render_overview_page
from dashboard.settings import render_settings_page
from dashboard.styles import inject_custom_css, render_page_header
from dashboard.system_health import render_system_health_page
from detection.video_processor import VideoProcessor
from utils.auth import (
    authenticate_user,
    has_permission,
    hash_password,
    seed_users_from_env,
)
from utils.database import DatabaseManager

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

st.set_page_config(
    page_title=f"{APP_NAME} | Crowd Safety Control Room",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded",
)


@st.cache_resource
def get_database() -> DatabaseManager:
    db = DatabaseManager()
    seed_users_from_env(db)
    return db


@st.cache_resource
def get_model_manager() -> ModelManager:
    return ModelManager()


@st.cache_resource
def get_video_processor(_db: DatabaseManager, _mm: ModelManager) -> VideoProcessor:
    settings = _db.load_all_settings()
    zones = _db.load_zones()
    return VideoProcessor(db=_db, model_manager=_mm, settings=settings, zones=zones)


def render_about_page() -> None:
    render_page_header(
        f"About {APP_NAME}",
        f"{APP_SUBTITLE} (v{APP_VERSION})",
    )
    st.markdown(
        """
        ### Overview
        **FestivalGuard AI** is an experimental, local-first computer vision safety monitoring MVP
        built for the Shortfundly AI Engineer technical assessment. It runs lightweight pretrained
        Ultralytics YOLOv8 models and OpenCV motion analytics on standard CPU laptops (8 GB RAM)
        with automatic CUDA GPU detection when available.

        ### Implemented AI Pipeline
        1. **Crowd Counting & Density Estimation (`YOLOv8n` + `ByteTrack`)**: Detects COCO `person`
           instances, tracks IDs, counts occupancy per configured ROI zone, estimates crowd density
           using user-provided physical zone areas, and computes a lightweight linear trend.
        2. **Pathway Blockage Detection**: Monitors configured walkway & emergency exit ROIs for
           sustained occupancy or COCO obstructions (`bicycle`, `car`, `motorcycle`, `chair`, etc.).
        3. **Pose-Based Fall Candidate Detection (`YOLOv8n-Pose`)**: Combines torso orientation,
           bounding-box aspect ratio, shoulder/hip vertical alignment, sudden posture change, and
           persistence duration (2–3s) before raising human-verified fall candidates.
        4. **Sudden Crowd Movement Analysis (`Farneback Dense Optical Flow`)**: Measures pixel
           motion intensity, high-motion pixel ratio, dominant direction, and rolling baseline
           deviations inside monitored crowd zones.
        5. **Occupancy Heatmap**: Accumulates real detected person coordinates over time with
           Gaussian smoothing and JET colormap blending.
        6. **Centralized Alert Engine & SQLite Incident Workflow**: Enforces persistence, cooldown
           deduplication, snapshot capture, `Open -> Acknowledged -> Assigned -> Resolved` tracking,
           and ReportLab PDF / CSV reporting.

        ### Important Disclaimers & Ethical Guardrails
        - **Experimental Prototype**: Not a certified emergency management or life-safety system.
        - **Human-in-the-Loop**: All alerts require human verification; no sirens, gates, or
          external emergency dispatches are triggered automatically.
        - **Privacy-First**: No facial recognition or personal identity tracking is performed.
        - **Uncalibrated Estimates**: Crowd density and trend indicators rely on visible 2D
          detections and manual zone area inputs, not calibrated perspective transforms or CSRNet.

        **Author:** Dharshan R.
        """
    )


def _render_login_gate(db: DatabaseManager) -> Dict[str, str]:
    """Optional lightweight local session-based authentication gate."""
    if "auth_user" in st.session_state and st.session_state["auth_user"]:
        return st.session_state["auth_user"]

    users = db.list_users()
    with st.sidebar:
        st.markdown("### Access & Session")
        if not users:
            st.info(
                "No local user accounts configured in SQLite. Running in Demo Operator mode, "
                "or create an initial Admin below."
            )
            with st.expander("Create Initial Admin Account"):
                with st.form("init_admin_form"):
                    adm_u = st.text_input("Admin Username", value="admin")
                    adm_p = st.text_input("Admin Password", type="password")
                    if st.form_submit_button("Create Admin"):
                        if len(adm_u.strip()) >= 3 and len(adm_p) >= 6:
                            db.create_user(adm_u.strip(), hash_password(adm_p), "Admin")
                            st.session_state["auth_user"] = {
                                "username": adm_u.strip(),
                                "role": "Admin",
                            }
                            st.rerun()
                        else:
                            st.error("Password must be at least 6 characters.")
            return {"username": "demo_admin", "role": "Admin"}

        with st.form("login_form"):
            u = st.text_input("Username")
            p = st.text_input("Password", type="password")
            login_btn = st.form_submit_button("Sign In", use_container_width=True)
            if login_btn:
                user = authenticate_user(db, u, p)
                if user:
                    st.session_state["auth_user"] = user
                    st.rerun()
                else:
                    st.error("Invalid username or password.")
        if st.button("Continue in Demo View (Read-Only)", use_container_width=True):
            st.session_state["auth_user"] = {
                "username": "demo_viewer",
                "role": "Control Room Operator",
            }
            st.rerun()
    return {}


def main() -> None:
    inject_custom_css()
    db = get_database()
    mm = get_model_manager()
    processor = get_video_processor(db, mm)

    if "settings_cache" not in st.session_state:
        st.session_state["settings_cache"] = db.load_all_settings()
    if "zones_cache" not in st.session_state:
        st.session_state["zones_cache"] = db.load_zones()

    settings: Dict[str, Any] = st.session_state["settings_cache"]
    zones = st.session_state["zones_cache"]

    current_user = _render_login_gate(db)
    if not current_user:
        render_page_header(APP_NAME, APP_SUBTITLE)
        st.info("Please sign in from the sidebar (or choose Demo View) to access the Control Room.")
        return

    role = current_user["role"]

    with st.sidebar:
        st.markdown(f"## 🛡️ {APP_NAME}")
        st.caption(APP_SUBTITLE)
        st.markdown(
            f"**Signed in:** `{current_user['username']}` ({role})"
        )
        if st.session_state.get("auth_user"):
            if st.button("Logout", use_container_width=True):
                st.session_state.pop("auth_user", None)
                st.rerun()
        st.divider()

        nav = st.radio(
            "Navigation",
            [
                "Overview",
                "Live Monitoring",
                "Incident Management",
                "Analytics & Reports",
                "Camera & Zone Settings",
                "System Health",
                "About Project",
            ],
            label_visibility="collapsed",
        )
        st.divider()
        snap = processor.get_snapshot()
        st.caption(f"Stream Status: **{snap['status']}**")
        st.caption(f"Device: **{mm.device.upper()}**")

    if nav == "Overview":
        render_overview_page(db, processor)
    elif nav == "Live Monitoring":
        render_live_monitoring_page(
            db,
            processor,
            settings,
            can_control=has_permission(role, "monitor_video"),
        )
    elif nav == "Incident Management":
        render_incidents_page(db, current_user, notifier=processor.notifier)
    elif nav == "Analytics & Reports":
        render_analytics_page(
            db,
            processor,
            settings,
            can_export=has_permission(role, "export_reports"),
        )
    elif nav == "Camera & Zone Settings":
        render_settings_page(
            db,
            processor,
            settings,
            zones,
            can_edit=has_permission(role, "configure_settings"),
            can_manage_users=has_permission(role, "manage_users"),
            current_username=current_user["username"],
            notifier=processor.notifier,
        )
    elif nav == "System Health":
        render_system_health_page(db, mm, processor)
    else:
        render_about_page()


if __name__ == "__main__":
    main()
