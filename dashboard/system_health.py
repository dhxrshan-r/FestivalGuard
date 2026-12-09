"""System Health diagnostics page displaying real runtime metrics."""

from __future__ import annotations

import os
import psutil
import streamlit as st

from core.model_manager import ModelManager
from dashboard.styles import render_kpi_card, render_page_header, status_badge_html
from detection.video_processor import VideoProcessor
from utils.database import DatabaseManager


def render_system_health_page(
    db: DatabaseManager,
    model_manager: ModelManager,
    processor: VideoProcessor,
) -> None:
    """Display real camera, model, inference, hardware, and database health."""
    render_page_header(
        "System Health & Diagnostics",
        "Live runtime status, hardware device, inference latency, and SQLite health",
    )

    snap = processor.get_snapshot()
    m_health = model_manager.get_health_summary()
    db_ok = db.is_healthy()
    proc = psutil.Process(os.getpid())
    proc_mem_mb = proc.memory_info().rss / (1024 * 1024)
    sys_mem = psutil.virtual_memory()

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        render_kpi_card("Camera / Stream Status", snap["status"], snap["source_label"])
    with c2:
        render_kpi_card(
            "Inference Device",
            m_health["device"].upper(),
            "CUDA GPU" if m_health["cuda_available"] else "CPU fallback active",
        )
    with c3:
        render_kpi_card(
            "Processing FPS",
            f"{snap['processing_fps']:.2f}",
            f"Last frame: {snap['last_inference_ms']:.1f} ms",
        )
    with c4:
        render_kpi_card(
            "Database Status",
            "Healthy" if db_ok else "Error",
            str(db.db_path.name),
            accent_color="#22C55E" if db_ok else "#EF4444",
        )

    st.divider()
    col_m, col_p = st.columns(2)

    with col_m:
        st.subheader("AI Model Loading Status")
        det_st = m_health["detection_model"]
        pose_st = m_health["pose_model"]

        st.markdown(
            f"**Detection Model (`{det_st['model_name']}`):** "
            + ("Loaded" if det_st["loaded"] else "Not Loaded Yet")
        )
        st.caption(f"Weight path: `{det_st['path']}`")
        if det_st.get("error"):
            st.error(det_st["error"])

        st.markdown(
            f"**Pose Model (`{pose_st['model_name']}`):** "
            + ("Loaded" if pose_st["loaded"] else "Not Loaded Yet (loads when Pose Fall is active)")
        )
        st.caption(f"Weight path: `{pose_st['path']}`")
        if pose_st.get("error"):
            st.error(pose_st["error"])

    with col_p:
        st.subheader("Frame & Resource Telemetry")
        st.write(f"- **Total Frames Read:** `{snap['total_frames_read']}`")
        st.write(f"- **Processed Frames:** `{snap['processed_frames']}`")
        st.write(f"- **Skipped Frames (Interval):** `{snap['skipped_frames']}`")
        st.write(f"- **Last Processed Timestamp:** `{snap['last_processed_at'] or 'None yet'}`")
        st.write(f"- **App Process RAM:** `{proc_mem_mb:.1f} MB`")
        st.write(
            f"- **System RAM Usage:** `{sys_mem.percent:.1f}%` "
            f"(`{sys_mem.used / (1024**3):.2f} / {sys_mem.total / (1024**3):.2f} GB`)"
        )
        st.markdown(
            f"- **Stream Connection Badge:** {status_badge_html(snap['status'])}",
            unsafe_allow_html=True,
        )
