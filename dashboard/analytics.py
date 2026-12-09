"""Analytics & Reports page with real telemetry charts and PDF/CSV exports."""

from __future__ import annotations

from collections import Counter
from datetime import datetime
from typing import Any, Dict

import pandas as pd
import plotly.express as px
import streamlit as st

from config import EVENT_NAME_DEFAULT, RISK_COLORS
from dashboard.styles import render_page_header
from detection.video_processor import VideoProcessor
from utils.database import DatabaseManager
from utils.report_generator import (
    generate_incidents_csv,
    generate_metrics_csv,
    generate_safety_report_pdf,
)


def render_analytics_page(
    db: DatabaseManager,
    processor: VideoProcessor,
    settings: Dict[str, Any],
    can_export: bool = True,
) -> None:
    """Render recorded crowd analytics, response metrics, and downloadable reports."""
    render_page_header(
        "Analytics & Safety Reports",
        "Historical trends from recorded SQLite telemetry and downloadable ReportLab PDF / CSV reports",
    )

    metrics = db.get_metrics(limit=1000)
    incidents = db.get_incidents(limit=1000)
    resp = db.calculate_response_times()
    snap = processor.get_snapshot()

    # Summary Metrics Row
    people_vals = [int(m["people_count"]) for m in metrics] if metrics else [0]
    peak_crowd = max(people_vals)
    avg_crowd = round(sum(people_vals) / len(people_vals), 2) if metrics else 0.0
    avg_resp = resp.get("avg_resolve_seconds")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Peak Crowd Count", peak_crowd if metrics else "0")
    c2.metric("Average Crowd Count", f"{avg_crowd:.1f}" if metrics else "0.0")
    c3.metric("Total Recorded Incidents", len(incidents))
    c4.metric(
        "Avg Incident Response Time",
        f"{avg_resp:.1f}s" if avg_resp is not None else "N/A",
    )

    st.divider()

    # Export Section
    st.subheader("Export Reports & Data")
    event_name = str(settings.get("event_name", EVENT_NAME_DEFAULT))
    camera_name = str(settings.get("camera_name", "Main Festival Cam 01"))
    duration_str = snap["telemetry"].get("video_timestamp", "00:00")
    if snap["processed_frames"] == 0 and len(metrics) >= 2:
        try:
            t0 = datetime.strptime(metrics[0]["timestamp"], "%Y-%m-%d %H:%M:%S")
            t1 = datetime.strptime(metrics[-1]["timestamp"], "%Y-%m-%d %H:%M:%S")
            secs = max(0, int((t1 - t0).total_seconds()))
            mins, rem_s = divmod(secs, 60)
            duration_str = f"{mins:02d}:{rem_s:02d}"
        except Exception:
            pass
    report_frames = snap["processed_frames"] if snap["processed_frames"] > 0 else len(metrics)

    e1, e2, e3 = st.columns(3)
    with e1:
        if can_export:
            if st.button("Generate PDF Safety Report", type="primary", use_container_width=True):
                try:
                    pdf_bytes = generate_safety_report_pdf(
                        event_name=event_name,
                        camera_name=camera_name,
                        monitoring_duration_str=duration_str,
                        total_processed_frames=report_frames,
                        metrics=metrics,
                        incidents=incidents,
                        response_times=resp,
                    )
                    st.session_state["generated_pdf_bytes"] = pdf_bytes
                    st.success("PDF report generated and ready to download.")
                except Exception as exc:
                    st.error(f"PDF generation failed: {exc}")
            if st.session_state.get("generated_pdf_bytes"):
                st.download_button(
                    "Download PDF Report",
                    data=st.session_state["generated_pdf_bytes"],
                    file_name="FestivalGuard_Safety_Report.pdf",
                    mime="application/pdf",
                    use_container_width=True,
                )
        else:
            st.info("Export disabled for your role.")

    with e2:
        if can_export:
            st.download_button(
                "Download Incidents CSV",
                data=generate_incidents_csv(incidents),
                file_name="festivalguard_incidents.csv",
                mime="text/csv",
                use_container_width=True,
            )

    with e3:
        if can_export:
            st.download_button(
                "Download Telemetry Metrics CSV",
                data=generate_metrics_csv(metrics),
                file_name="festivalguard_metrics.csv",
                mime="text/csv",
                use_container_width=True,
            )

    st.divider()

    # Telemetry Charts
    if not metrics:
        st.info(
            "No monitoring metrics recorded yet. Run video analysis on the Live Monitoring page to collect real data."
        )
    else:
        df_m = pd.DataFrame(metrics)
        ch1, ch2 = st.columns(2)
        with ch1:
            st.subheader("Crowd Count Over Time")
            fig_c = px.line(
                df_m,
                x="timestamp",
                y="people_count",
                labels={"timestamp": "Timestamp", "people_count": "Visible People"},
                template="plotly_dark",
            )
            fig_c.update_traces(line_color="#3B82F6")
            fig_c.update_layout(paper_bgcolor="#131C31", plot_bgcolor="#131C31", height=300)
            st.plotly_chart(fig_c, use_container_width=True)

        with ch2:
            st.subheader("Estimated Crowd Density Trend (ppl/m²)")
            df_d = df_m.dropna(subset=["estimated_density"])
            if not df_d.empty:
                fig_d = px.line(
                    df_d,
                    x="timestamp",
                    y="estimated_density",
                    labels={"timestamp": "Timestamp", "estimated_density": "Est. Density (ppl/m²)"},
                    template="plotly_dark",
                )
                fig_d.update_traces(line_color="#F59E0B")
                fig_d.update_layout(paper_bgcolor="#131C31", plot_bgcolor="#131C31", height=300)
                st.plotly_chart(fig_d, use_container_width=True)
            else:
                st.info("No physical zone area configured for density estimation.")

        st.subheader("Optical Flow Motion Intensity Over Time")
        fig_m = px.area(
            df_m,
            x="timestamp",
            y="motion_intensity",
            labels={"timestamp": "Timestamp", "motion_intensity": "Mean Flow Magnitude"},
            template="plotly_dark",
        )
        fig_m.update_traces(line_color="#22C55E", fillcolor="rgba(34, 197, 94, 0.2)")
        fig_m.update_layout(paper_bgcolor="#131C31", plot_bgcolor="#131C31", height=270)
        st.plotly_chart(fig_m, use_container_width=True)

    st.divider()

    # Incident Charts
    if not incidents:
        st.info("No incidents recorded yet. Incident analytics will appear once alerts are triggered.")
    else:
        ic1, ic2, ic3 = st.columns(3)
        with ic1:
            st.subheader("Incidents by Type")
            tc = Counter(i.get("incident_type", "Unknown") for i in incidents)
            df_tc = pd.DataFrame([{"Type": k, "Count": v} for k, v in tc.items()])
            fig_tc = px.bar(
                df_tc, x="Type", y="Count", template="plotly_dark", color_discrete_sequence=["#3B82F6"]
            )
            fig_tc.update_layout(paper_bgcolor="#131C31", plot_bgcolor="#131C31", height=290)
            st.plotly_chart(fig_tc, use_container_width=True)

        with ic2:
            st.subheader("Incidents by Severity")
            sc = Counter(i.get("severity", "Unknown") for i in incidents)
            df_sc = pd.DataFrame([{"Severity": k, "Count": v} for k, v in sc.items()])
            fig_sc = px.pie(
                df_sc,
                names="Severity",
                values="Count",
                color="Severity",
                color_discrete_map=RISK_COLORS,
                hole=0.4,
                template="plotly_dark",
            )
            fig_sc.update_layout(paper_bgcolor="#131C31", height=290)
            st.plotly_chart(fig_sc, use_container_width=True)

        with ic3:
            st.subheader("Zone-wise Incident Count")
            zc = Counter(i.get("zone_name", "Unknown") for i in incidents)
            df_zc = pd.DataFrame([{"Zone": k, "Count": v} for k, v in zc.items()])
            fig_zc = px.bar(
                df_zc, x="Zone", y="Count", template="plotly_dark", color_discrete_sequence=["#8B5CF6"]
            )
            fig_zc.update_layout(paper_bgcolor="#131C31", plot_bgcolor="#131C31", height=290)
            st.plotly_chart(fig_zc, use_container_width=True)
