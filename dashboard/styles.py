"""Custom CSS styling and UI helper components for FestivalGuard AI."""

from __future__ import annotations

import html
import streamlit as st
import streamlit.components.v1 as components

from config import RISK_COLORS


def inject_custom_css() -> None:
    """Apply clean dark control-room styling without breaking native Streamlit widgets."""
    st.markdown(
        """
        <style>
        .stApp {
            background-color: #0B1120;
            color: #F1F5F9;
        }
        section[data-testid="stSidebar"] {
            background-color: #0F172A;
            border-right: 1px solid #1E293B;
        }
        .fg-header {
            background: linear-gradient(135deg, #0F172A 0%, #172554 100%);
            border: 1px solid #1E3A8A;
            border-radius: 12px;
            padding: 16px 22px;
            margin-bottom: 16px;
        }
        .fg-header h1 {
            margin: 0;
            font-size: 1.65rem;
            font-weight: 700;
            color: #F8FAFC;
            letter-spacing: -0.02em;
        }
        .fg-header p {
            margin: 4px 0 0 0;
            font-size: 0.92rem;
            color: #93C5FD;
        }
        .fg-card {
            background-color: #131C31;
            border: 1px solid #1E293B;
            border-radius: 10px;
            padding: 14px 16px;
            margin-bottom: 10px;
        }
        .fg-kpi-label {
            font-size: 0.78rem;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            color: #94A3B8;
            margin-bottom: 4px;
        }
        .fg-kpi-value {
            font-size: 1.65rem;
            font-weight: 700;
            color: #F8FAFC;
            line-height: 1.2;
        }
        .fg-kpi-sub {
            font-size: 0.78rem;
            color: #94A3B8;
            margin-top: 4px;
        }
        .fg-badge {
            display: inline-block;
            padding: 3px 10px;
            border-radius: 999px;
            font-size: 0.76rem;
            font-weight: 600;
            letter-spacing: 0.02em;
        }
        .fg-disclaimer {
            background-color: #172033;
            border-left: 4px solid #3B82F6;
            border-radius: 6px;
            padding: 10px 14px;
            font-size: 0.84rem;
            color: #CBD5E1;
            margin: 8px 0 12px 0;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_page_header(title: str, subtitle: str = "") -> None:
    safe_title = html.escape(title)
    safe_sub = html.escape(subtitle)
    sub_html = f"<p>{safe_sub}</p>" if safe_sub else ""
    st.markdown(
        f"""
        <div class="fg-header">
            <h1>{safe_title}</h1>
            {sub_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_kpi_card(
    label: str,
    value: str,
    subtitle: str = "",
    accent_color: str = "#3B82F6",
) -> None:
    safe_label = html.escape(str(label))
    safe_val = html.escape(str(value))
    safe_sub = html.escape(str(subtitle))
    st.markdown(
        f"""
        <div class="fg-card" style="border-top: 3px solid {accent_color};">
            <div class="fg-kpi-label">{safe_label}</div>
            <div class="fg-kpi-value" style="color: {accent_color if accent_color in RISK_COLORS.values() else '#F8FAFC'};">{safe_val}</div>
            <div class="fg-kpi-sub">{safe_sub}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def severity_badge_html(severity: str) -> str:
    color = RISK_COLORS.get(severity, "#3B82F6")
    return (
        f'<span class="fg-badge" style="background-color: {color}22; '
        f'color: {color}; border: 1px solid {color}66;">{html.escape(severity)}</span>'
    )


def status_badge_html(status: str) -> str:
    palette = {
        "Active": "#22C55E",
        "Processing": "#3B82F6",
        "Completed": "#38BDF8",
        "Offline": "#94A3B8",
        "Open": "#EF4444",
        "Acknowledged": "#EAB308",
        "Assigned": "#F97316",
        "Resolved": "#22C55E",
        "Clear": "#22C55E",
        "Partially Occupied": "#EAB308",
        "Blocked": "#EF4444",
    }
    color = palette.get(status, "#3B82F6")
    return (
        f'<span class="fg-badge" style="background-color: {color}22; '
        f'color: {color}; border: 1px solid {color}66;">{html.escape(status)}</span>'
    )


def play_alert_beep() -> None:
    """Trigger a brief WebAudio notification tone in the browser when unmuted."""
    components.html(
        """
        <script>
        try {
            const ctx = new (window.AudioContext || window.webkitAudioContext)();
            const osc = ctx.createOscillator();
            const gain = ctx.createGain();
            osc.type = 'sine';
            osc.frequency.setValueAtTime(880, ctx.currentTime);
            gain.gain.setValueAtTime(0.08, ctx.currentTime);
            gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.28);
            osc.connect(gain);
            gain.connect(ctx.destination);
            osc.start();
            osc.stop(ctx.currentTime + 0.30);
        } catch (e) {}
        </script>
        """,
        height=0,
    )
