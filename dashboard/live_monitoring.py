"""Live Monitoring page with video controls, real-time overlays, and telemetry."""

from __future__ import annotations

import html
import tempfile
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd
import streamlit as st

from config import RISK_COLORS, SAMPLE_VIDEOS_DIR, SUPPORTED_VIDEO_EXTENSIONS
from dashboard.styles import (
    play_alert_beep,
    render_page_header,
    severity_badge_html,
    status_badge_html,
)
from detection.video_processor import VideoProcessor
from utils.database import DatabaseManager
from utils.helpers import cleanup_temp_file


def _list_sample_videos() -> List[Path]:
    if not SAMPLE_VIDEOS_DIR.exists():
        return []
    return sorted(
        [
            p
            for p in SAMPLE_VIDEOS_DIR.iterdir()
            if p.is_file() and p.suffix.lower() in SUPPORTED_VIDEO_EXTENSIONS
        ]
    )


def render_live_monitoring_page(
    db: DatabaseManager,
    processor: VideoProcessor,
    settings: Dict[str, Any],
    can_control: bool = True,
) -> None:
    """Render the wide live monitoring dashboard with non-blocking worker updates."""
    render_page_header(
        "Live Monitoring Console",
        "Real-time YOLOv8n crowd, pose fall, pathway blockage & optical flow safety pipeline",
    )

    with st.expander("Video Source & Detection Controls", expanded=True):
        c_src, c_cfg = st.columns([1.2, 1.0])

        selected_source: Any = None
        selected_label: str = "None"
        is_live = False

        with c_src:
            source_options = [
                "Uploaded Video",
                "Sample Video",
                "Local Webcam",
                "RTSP / IP Camera URL",
            ]
            default_src = settings.get("source_type", "Sample Video")
            src_idx = (
                source_options.index(default_src)
                if default_src in source_options
                else 0
            )
            source_type = st.selectbox(
                "Video Source Type", source_options, index=src_idx
            )
            settings["source_type"] = source_type

            if source_type == "Uploaded Video":
                uploaded = st.file_uploader(
                    "Upload recorded footage (MP4, AVI, MOV, MKV)",
                    type=["mp4", "avi", "mov", "mkv"],
                )
                if uploaded is not None:
                    prev_name = st.session_state.get("uploaded_video_name")
                    prev_path = st.session_state.get("uploaded_video_path")
                    if prev_name != uploaded.name or not prev_path or not Path(prev_path).exists():
                        cleanup_temp_file(prev_path)
                        suffix = Path(uploaded.name).suffix or ".mp4"
                        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
                        tmp.write(uploaded.read())
                        tmp.flush()
                        tmp.close()
                        st.session_state["uploaded_video_path"] = tmp.name
                        st.session_state["uploaded_video_name"] = uploaded.name
                    selected_source = st.session_state["uploaded_video_path"]
                    selected_label = uploaded.name
                elif st.session_state.get("uploaded_video_path"):
                    selected_source = st.session_state["uploaded_video_path"]
                    selected_label = st.session_state.get("uploaded_video_name", "Uploaded Video")

            elif source_type == "Sample Video":
                samples = _list_sample_videos()
                if samples:
                    chosen = st.selectbox(
                        "Select available sample video",
                        samples,
                        format_func=lambda p: p.name,
                    )
                    selected_source = str(chosen)
                    selected_label = chosen.name
                else:
                    st.warning(
                        f"No sample videos found in `{SAMPLE_VIDEOS_DIR}`. Upload a video or place a sample clip in `sample_videos/`."
                    )

            elif source_type == "Local Webcam":
                cam_idx = st.number_input(
                    "Webcam Device Index",
                    min_value=0,
                    max_value=10,
                    value=int(settings.get("webcam_index", 0)),
                    step=1,
                )
                settings["webcam_index"] = int(cam_idx)
                selected_source = int(cam_idx)
                selected_label = f"Webcam #{int(cam_idx)}"
                is_live = True

            else:
                rtsp_url = st.text_input(
                    "RTSP / HTTP Stream URL",
                    value=str(settings.get("rtsp_url", "")),
                    placeholder="rtsp://username:password@ip:554/stream",
                )
                settings["rtsp_url"] = rtsp_url.strip()
                selected_source = rtsp_url.strip()
                selected_label = rtsp_url.strip() or "RTSP Stream"
                is_live = True

        with c_cfg:
            conf_val = st.slider(
                "Person Confidence Threshold",
                min_value=0.15,
                max_value=0.85,
                value=float(settings.get("confidence_threshold", 0.35)),
                step=0.05,
            )
            frame_int = st.slider(
                "Frame Processing Interval (process 1 of every N frames)",
                min_value=1,
                max_value=10,
                value=int(settings.get("frame_interval", 2)),
                step=1,
            )
            t1, t2, t3 = st.columns(3)
            with t1:
                en_crowd = st.checkbox("Crowd Count", value=bool(settings.get("enable_crowd", True)))
                en_track = st.checkbox("ByteTrack IDs", value=bool(settings.get("use_tracking", True)))
            with t2:
                en_fall = st.checkbox("Pose Fall", value=bool(settings.get("enable_fall", True)))
                en_path = st.checkbox("Pathway Block", value=bool(settings.get("enable_pathway", True)))
            with t3:
                en_motion = st.checkbox("Optical Flow", value=bool(settings.get("enable_motion", True)))
                en_heat = st.checkbox("Occupancy Heatmap", value=bool(settings.get("enable_heatmap", False)))

            audible = st.checkbox(
                "Audible Alert Notification (Unmute)",
                value=bool(settings.get("audible_alerts", False)),
            )

            settings.update(
                {
                    "confidence_threshold": conf_val,
                    "frame_interval": frame_int,
                    "enable_crowd": en_crowd,
                    "use_tracking": en_track,
                    "enable_fall": en_fall,
                    "enable_pathway": en_path,
                    "enable_motion": en_motion,
                    "enable_heatmap": en_heat,
                    "audible_alerts": audible,
                }
            )
            processor.update_configuration(settings)

        # Start / Stop / Reset Action Buttons
        b1, b2, b3, b4 = st.columns([1, 1, 1, 2])
        with b1:
            if st.button(
                "▶ Start Monitoring",
                type="primary",
                disabled=not can_control or processor.is_running,
                use_container_width=True,
            ):
                ok, msg = processor.start(selected_source, selected_label, is_live=is_live)
                if not ok:
                    st.error(msg)
                else:
                    st.rerun()
        with b2:
            if st.button(
                "⏹ Stop Monitoring",
                disabled=not can_control or not processor.is_running,
                use_container_width=True,
            ):
                processor.stop()
                st.rerun()
        with b3:
            if st.button(
                "↺ Reset Monitoring",
                disabled=not can_control,
                use_container_width=True,
            ):
                processor.reset()
                st.session_state["last_announced_alert_id"] = None
                st.rerun()
        with b4:
            if not can_control:
                st.info("Read-only view for current role.")

    # Live refreshing fragment for video feed and telemetry
    st.session_state["was_monitoring_running"] = processor.is_running
    run_every = 0.5 if processor.is_running else None

    @st.fragment(run_every=run_every)
    def _live_feed_fragment() -> None:
        if st.session_state.get("was_monitoring_running") and not processor.is_running:
            st.session_state["was_monitoring_running"] = False
            st.rerun()

        snap = processor.get_snapshot()
        tel = snap["telemetry"]
        risk = tel.get("risk", {})
        motion = tel.get("motion_result", {})

        # Notify newly generated alerts once
        recent_alerts = snap.get("recent_alerts", [])
        if recent_alerts:
            latest_id = recent_alerts[0]["id"]
            if st.session_state.get("last_announced_alert_id") != latest_id:
                st.session_state["last_announced_alert_id"] = latest_id
                st.toast(
                    f"ALERT [{recent_alerts[0]['severity']}]: {recent_alerts[0]['incident_type']} in {recent_alerts[0]['zone_name']}",
                    icon="🚨",
                )
                if settings.get("audible_alerts", False):
                    play_alert_beep()

        left_col, right_col = st.columns([1.65, 1.0])

        with left_col:
            status_html = status_badge_html(snap["status"])
            st.markdown(
                f"**Camera:** `{settings.get('camera_name', 'Main Festival Cam 01')}` &nbsp;|&nbsp; "
                f"**Status:** {status_html} &nbsp;|&nbsp; "
                f"**Video Time:** `{tel.get('video_timestamp', '00:00')}` &nbsp;|&nbsp; "
                f"**FPS:** `{snap['processing_fps']:.1f}`",
                unsafe_allow_html=True,
            )

            if snap.get("error_message"):
                st.error(snap["error_message"])

            if snap["frame_rgb"] is not None:
                st.image(
                    snap["frame_rgb"],
                    caption=(
                        "Live Processed Feed — Detection-based occupancy heatmap active (not calibrated CSRNet)"
                        if settings.get("enable_heatmap")
                        else "Live Processed Feed — YOLOv8n + Zone ROIs + Pose + Optical Flow"
                    ),
                    use_container_width=True,
                )
            else:
                st.info(
                    "Select a video source above and click **Start Monitoring** to begin real-time AI inference."
                )

            st.markdown(
                '<div class="fg-disclaimer">'
                "<b>Operational Notes:</b> Crowd density is estimated from visible detections and user-configured physical area. "
                "Pathway blockage uses ROI occupancy heuristics. Optical flow detects elevated movement rather than confirmed stampedes; "
                "camera movement can cause false spikes. All fall alerts require human verification."
                "</div>",
                unsafe_allow_html=True,
            )

        with right_col:
            risk_level = risk.get("risk_level", "Low")
            risk_color = RISK_COLORS.get(risk_level, "#3B82F6")
            st.markdown(
                f"""
                <div class="fg-card" style="border-left: 5px solid {risk_color};">
                    <div style="display:flex; justify-content:space-between; align-items:center;">
                        <span class="fg-kpi-label">Overall Risk Level</span>
                        <span style="color:{risk_color}; font-weight:700; font-size:1.15rem;">{risk_level} ({risk.get('risk_score', 0)}/100)</span>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            m1, m2, m3 = st.columns(3)
            m1.metric("Visible People", tel.get("people_count", 0))
            m2.metric("Peak Count", tel.get("peak_count", 0))
            m3.metric("Trend (Est.)", tel.get("trend_label", "Stable"))

            st.markdown("**Zone-wise Crowd Statistics**")
            z_stats = tel.get("zone_stats", {})
            if z_stats:
                z_rows = []
                for z_name, s in z_stats.items():
                    dens = (
                        f"{s['estimated_density']:.2f} /m²"
                        if s.get("estimated_density") is not None
                        else "Area N/A"
                    )
                    z_rows.append(
                        {
                            "Zone": z_name,
                            "People": s["count"],
                            "Est. Density": dens,
                            "Level": s["density_level"],
                        }
                    )
                st.dataframe(pd.DataFrame(z_rows), use_container_width=True, hide_index=True)
            else:
                st.caption("No enabled zones configured.")

            st.markdown("**Motion & Optical Flow Status**")
            st.write(
                f"Classification: **{motion.get('classification', 'Normal Movement')}** | "
                f"Intensity: `{motion.get('intensity', 0.0):.2f}` (Baseline: `{motion.get('baseline', 0.0):.2f}`)"
            )

            st.markdown("**Pathway Status**")
            p_res = tel.get("pathway_results", {})
            if p_res:
                for p_name, p_stat in p_res.items():
                    st.markdown(
                        f"- **{p_name}**: {status_badge_html(p_stat['status'])} "
                        f"(`{p_stat['occupant_count']}` items, `{p_stat['blocked_duration_sec']:.1f}s`)",
                        unsafe_allow_html=True,
                    )
            else:
                st.caption("No pathway zones enabled.")

            st.markdown("**Fall Detection Status**")
            f_res = tel.get("fall_results", [])
            flagged = [
                f
                for f in f_res
                if f.get("label") in ("Possible Fall", "Sustained Lying Posture", "Posture Monitoring")
            ]
            if flagged:
                for f in flagged:
                    st.warning(
                        f"{f['label']} (Track {f['track_id']}) in {f['zone_name']} — {f['duration_sec']:.1f}s"
                    )
            else:
                st.success("Normal Posture (No fall candidates detected)")

            st.markdown("**Live Alert Feed**")
            if recent_alerts:
                for al in recent_alerts[:5]:
                    st.markdown(
                        f"""
                        <div class="fg-card" style="padding:10px 12px;">
                            <div style="display:flex; justify-content:space-between;">
                                <strong>{html.escape(str(al['incident_type']))}</strong>
                                {severity_badge_html(al['severity'])}
                            </div>
                            <div style="font-size:0.8rem; color:#94A3B8;">
                                {html.escape(str(al['zone_name']))} • {html.escape(str(al['created_at']))}
                            </div>
                            <div style="font-size:0.82rem; margin-top:3px;">{html.escape(str(al['description']))}</div>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
            else:
                st.caption("No alerts generated in this session yet.")

    _live_feed_fragment()
