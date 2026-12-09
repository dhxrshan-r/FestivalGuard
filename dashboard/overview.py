"""Overview control-room summary page for FestivalGuard AI."""

from __future__ import annotations

from collections import Counter
import html
import pandas as pd
import plotly.express as px
import streamlit as st

from config import APP_NAME, APP_SUBTITLE, RISK_COLORS
from dashboard.styles import (
    render_kpi_card,
    render_page_header,
    severity_badge_html,
    status_badge_html,
)
from detection.video_processor import VideoProcessor
from utils.database import DatabaseManager


def render_overview_page(db: DatabaseManager, processor: VideoProcessor) -> None:
    """Render high-level festival safety KPIs, charts, and recent incidents."""
    render_page_header(APP_NAME, f"{APP_SUBTITLE} — Control Room Overview")

    snap = processor.get_snapshot()
    tel = snap["telemetry"]
    risk = tel.get("risk", {})
    incidents = db.get_incidents(limit=200)
    metrics = db.get_metrics(limit=200)

    active_alerts = sum(1 for i in incidents if i.get("status") != "Resolved")
    blocked_pathways = risk.get("blocked_pathways", 0)
    fall_incidents = sum(
        1
        for i in incidents
        if i.get("incident_type") in ("Possible Fall", "Sustained Lying Posture")
        and i.get("status") != "Resolved"
    )
    current_people = tel.get("people_count", 0)
    peak_people = max(
        [tel.get("peak_count", 0)]
        + [int(m.get("people_count", 0)) for m in metrics]
    )
    max_density = tel.get("max_density")
    density_str = f"{max_density:.2f} /m²" if max_density is not None else "N/A"
    risk_level = risk.get("risk_level", "Low")
    fps = snap.get("processing_fps", 0.0)

    # Top status bar
    st.markdown(
        f"**Camera Status:** {status_badge_html(snap['status'])} &nbsp;&nbsp; "
        f"**Source:** `{snap['source_label']}` &nbsp;&nbsp; "
        f"**Processed Frames:** `{snap['processed_frames']}` &nbsp;&nbsp; "
        f"**Crowd Trend (est.):** `{tel.get('trend_label', 'Stable')}`",
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div class="fg-disclaimer">Experimental safety-monitoring prototype — density values are estimates '
        "based on visible detections and user-configured physical zone areas. All alerts require human confirmation.</div>",
        unsafe_allow_html=True,
    )

    # Row 1 KPIs
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        render_kpi_card("Current People Count", str(current_people), "Visible in active frame")
    with c2:
        render_kpi_card("Peak Crowd Count", str(peak_people), "Session / recorded max")
    with c3:
        render_kpi_card(
            "Est. Crowd Density",
            density_str,
            "Max zone estimate (not calibrated)",
        )
    with c4:
        render_kpi_card(
            "Crowd Risk Level",
            risk_level,
            f"Risk score: {risk.get('risk_score', 0)}/100",
            accent_color=RISK_COLORS.get(risk_level, "#3B82F6"),
        )

    # Row 2 KPIs
    c5, c6, c7, c8 = st.columns(4)
    with c5:
        render_kpi_card(
            "Active Alerts",
            str(active_alerts),
            f"{len(incidents)} total recorded",
            accent_color="#EF4444" if active_alerts > 0 else "#22C55E",
        )
    with c6:
        render_kpi_card(
            "Blocked Pathways",
            str(blocked_pathways),
            "Active walkway obstructions",
            accent_color="#F97316" if blocked_pathways > 0 else "#22C55E",
        )
    with c7:
        render_kpi_card(
            "Possible Fall Incidents",
            str(fall_incidents),
            "Open fall / lying alerts",
            accent_color="#EF4444" if fall_incidents > 0 else "#22C55E",
        )
    with c8:
        render_kpi_card(
            "Processing FPS",
            f"{fps:.1f}" if fps > 0 else "0.0",
            f"Inference: {snap.get('last_inference_ms', 0.0):.0f} ms",
        )

    st.divider()

    # Charts
    col_left, col_right = st.columns([1.4, 1.0])
    with col_left:
        st.subheader("Crowd Count Trend")
        if metrics:
            df_m = pd.DataFrame(metrics)
            fig = px.area(
                df_m,
                x="timestamp",
                y="people_count",
                labels={"timestamp": "Timestamp", "people_count": "Visible People"},
                template="plotly_dark",
            )
            fig.update_traces(line_color="#3B82F6", fillcolor="rgba(59, 130, 246, 0.2)")
            fig.update_layout(
                paper_bgcolor="#131C31",
                plot_bgcolor="#131C31",
                margin=dict(l=20, r=20, t=20, b=20),
                height=290,
            )
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info(
                "No monitoring telemetry recorded yet. Start monitoring on the Live Monitoring page to populate real crowd trends."
            )

    with col_right:
        st.subheader("Alert Severity Distribution")
        if incidents:
            sev_counts = Counter(i.get("severity", "Unknown") for i in incidents)
            df_sev = pd.DataFrame(
                [{"Severity": k, "Count": v} for k, v in sev_counts.items()]
            )
            fig_sev = px.pie(
                df_sev,
                names="Severity",
                values="Count",
                color="Severity",
                color_discrete_map=RISK_COLORS,
                hole=0.45,
                template="plotly_dark",
            )
            fig_sev.update_layout(
                paper_bgcolor="#131C31",
                margin=dict(l=10, r=10, t=20, b=20),
                height=290,
            )
            st.plotly_chart(fig_sev, use_container_width=True)
        else:
            st.info("No safety incidents recorded yet.")

    col_t, col_r = st.columns([1.1, 1.2])
    with col_t:
        st.subheader("Incident Type Distribution")
        if incidents:
            type_counts = Counter(i.get("incident_type", "Unknown") for i in incidents)
            df_t = pd.DataFrame(
                [{"Incident Type": k, "Count": v} for k, v in type_counts.items()]
            ).sort_values("Count", ascending=True)
            fig_t = px.bar(
                df_t,
                x="Count",
                y="Incident Type",
                orientation="h",
                template="plotly_dark",
                color_discrete_sequence=["#3B82F6"],
            )
            fig_t.update_layout(
                paper_bgcolor="#131C31",
                plot_bgcolor="#131C31",
                margin=dict(l=10, r=10, t=20, b=20),
                height=270,
            )
            st.plotly_chart(fig_t, use_container_width=True)
        else:
            st.info("No incident breakdown available yet.")

    with col_r:
        st.subheader("Recent Incidents")
        if incidents:
            for inc in incidents[:6]:
                st.markdown(
                    f"""
                    <div class="fg-card">
                        <div style="display:flex; justify-content:space-between; align-items:center;">
                            <strong>{html.escape(str(inc['incident_type']))}</strong>
                            <span>{severity_badge_html(inc['severity'])} {status_badge_html(inc['status'])}</span>
                        </div>
                        <div style="font-size:0.83rem; color:#94A3B8; margin-top:4px;">
                            Zone: <b>{html.escape(str(inc['zone_name']))}</b> | Time: {html.escape(str(inc['created_at']))}
                        </div>
                        <div style="font-size:0.85rem; margin-top:4px;">{html.escape(str(inc['description']))}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
        else:
            st.info("No incidents have been generated yet.")
