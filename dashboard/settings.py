"""Camera, Zone, Thresholds, and User Settings page."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import cv2
import numpy as np
import pandas as pd
import streamlit as st

from config import DEFAULT_SETTINGS, DEFAULT_ZONES, SEVERITY_LEVELS
from core.notifier import NotificationDispatcher
from core.zone_manager import ZoneManager
from dashboard.styles import render_page_header
from detection.video_processor import VideoProcessor
from utils.auth import ROLES, hash_password
from utils.database import DatabaseManager


def render_settings_page(
    db: DatabaseManager,
    processor: VideoProcessor,
    settings: Dict[str, Any],
    zones: List[Dict[str, Any]],
    can_edit: bool = True,
    can_manage_users: bool = False,
    current_username: str = "admin",
    notifier: Optional[NotificationDispatcher] = None,
) -> None:
    """Configure camera source, zones, thresholds, notifications, and optional local users."""
    render_page_header(
        "Camera & Zone Settings",
        "Configure ROIs, density thresholds, AI sensitivity, notifications, and persist configuration in SQLite",
    )

    if not can_edit:
        st.warning("Your current role has read-only access to configuration settings.")

    tab_cam, tab_zones, tab_thresh, tab_notif, tab_users = st.tabs(
        [
            "Camera & Performance",
            "Zone ROIs",
            "Safety Thresholds",
            "Notifications",
            "User Management",
        ]
    )

    # 1. Camera & Performance
    with tab_cam:
        c1, c2 = st.columns(2)
        with c1:
            event_name = st.text_input(
                "Event Name (for reports)",
                value=str(settings.get("event_name", DEFAULT_SETTINGS["event_name"])),
                disabled=not can_edit,
            )
            camera_name = st.text_input(
                "Camera Name",
                value=str(settings.get("camera_name", DEFAULT_SETTINGS["camera_name"])),
                disabled=not can_edit,
            )
            rtsp_url = st.text_input(
                "Default RTSP / IP Camera URL",
                value=str(settings.get("rtsp_url", "")),
                disabled=not can_edit,
            )
        with c2:
            inf_options = [416, 640]
            curr_inf = int(settings.get("inference_size", 416))
            inf_size = st.selectbox(
                "YOLO Inference Resolution (px)",
                inf_options,
                index=inf_options.index(curr_inf) if curr_inf in inf_options else 0,
                disabled=not can_edit,
            )
            frame_int = st.slider(
                "Frame Processing Interval",
                1,
                10,
                int(settings.get("frame_interval", 2)),
                disabled=not can_edit,
            )
            pose_int = st.slider(
                "Pose Inference Interval (every N processed frames)",
                1,
                8,
                int(settings.get("pose_interval", 2)),
                disabled=not can_edit,
            )
            heatmap_alpha = st.slider(
                "Heatmap Overlay Transparency",
                0.1,
                0.8,
                float(settings.get("heatmap_alpha", 0.42)),
                step=0.05,
                disabled=not can_edit,
            )

        if can_edit and st.button("Save Camera & Performance Settings", type="primary"):
            settings.update(
                {
                    "event_name": event_name.strip() or DEFAULT_SETTINGS["event_name"],
                    "camera_name": camera_name.strip() or "Main Festival Cam 01",
                    "rtsp_url": rtsp_url.strip(),
                    "inference_size": inf_size,
                    "frame_interval": frame_int,
                    "pose_interval": pose_int,
                    "heatmap_alpha": heatmap_alpha,
                }
            )
            db.save_all_settings(settings)
            processor.update_configuration(settings, zones)
            st.success("Camera & performance settings saved to SQLite.")

    # 2. Zone Configuration
    with tab_zones:
        st.caption(
            "Zones use normalized coordinates [0.0 – 1.0]. Leave Area (m²) at 0 if unconfigured (displays people count only)."
        )
        col_zedit, col_zprev = st.columns([1.25, 1.0])

        updated_zones: List[Dict[str, Any]] = []
        with col_zedit:
            for idx, z in enumerate(zones):
                with st.expander(f"Zone {idx + 1}: {z['name']}", expanded=(idx == 0)):
                    z_name = st.text_input(
                        "Zone Name", value=str(z["name"]), key=f"zn_{idx}", disabled=not can_edit
                    )
                    a1, a2, a3 = st.columns(3)
                    enabled = a1.checkbox(
                        "Enabled", value=bool(z.get("enabled", True)), key=f"ze_{idx}", disabled=not can_edit
                    )
                    is_path = a2.checkbox(
                        "Is Pathway / Exit",
                        value=bool(z.get("is_pathway", False)),
                        key=f"zp_{idx}",
                        disabled=not can_edit,
                    )
                    area_val = a3.number_input(
                        "Area (m²)",
                        min_value=0.0,
                        max_value=10000.0,
                        value=float(z.get("area_sqm") or 0.0),
                        step=1.0,
                        key=f"za_{idx}",
                        disabled=not can_edit,
                    )
                    r1, r2 = st.columns(2)
                    x1 = r1.slider(
                        "X1 (Left)", 0.0, 0.95, float(z["x1"]), 0.01, key=f"zx1_{idx}", disabled=not can_edit
                    )
                    x2 = r2.slider(
                        "X2 (Right)", 0.05, 1.0, float(z["x2"]), 0.01, key=f"zx2_{idx}", disabled=not can_edit
                    )
                    y1 = r1.slider(
                        "Y1 (Top)", 0.0, 0.95, float(z["y1"]), 0.01, key=f"zy1_{idx}", disabled=not can_edit
                    )
                    y2 = r2.slider(
                        "Y2 (Bottom)", 0.05, 1.0, float(z["y2"]), 0.01, key=f"zy2_{idx}", disabled=not can_edit
                    )
                    updated_zones.append(
                        {
                            "name": z_name.strip() or f"Zone {idx + 1}",
                            "x1": min(x1, x2 - 0.02),
                            "y1": min(y1, y2 - 0.02),
                            "x2": max(x2, x1 + 0.02),
                            "y2": max(y2, y1 + 0.02),
                            "area_sqm": area_val if area_val > 0 else None,
                            "is_pathway": is_path,
                            "enabled": enabled,
                            "color": z.get("color", "#3B82F6"),
                        }
                    )

            if can_edit:
                b_save, b_reset = st.columns(2)
                if b_save.button("Save Zone Configuration", type="primary", use_container_width=True):
                    zones[:] = updated_zones
                    db.save_zones(zones)
                    processor.update_configuration(settings, zones)
                    st.success("Zones saved and applied.")
                if b_reset.button("Reset Default Zones", use_container_width=True):
                    zones[:] = [dict(dz) for dz in DEFAULT_ZONES]
                    db.save_zones(zones)
                    processor.update_configuration(settings, zones)
                    for k in list(st.session_state.keys()):
                        if str(k).startswith(("zn_", "ze_", "zp_", "za_", "zx1_", "zx2_", "zy1_", "zy2_")):
                            st.session_state.pop(k, None)
                    st.rerun()

        with col_zprev:
            st.markdown("**Live Zone Layout Preview**")
            snap = processor.get_snapshot()
            if snap["frame_rgb"] is not None:
                preview_bgr = cv2.cvtColor(snap["frame_rgb"], cv2.COLOR_RGB2BGR)
            else:
                preview_bgr = np.full((360, 640, 3), (32, 24, 15), dtype=np.uint8)
                for gx in range(0, 640, 64):
                    cv2.line(preview_bgr, (gx, 0), (gx, 360), (45, 38, 28), 1)
                for gy in range(0, 360, 60):
                    cv2.line(preview_bgr, (0, gy), (640, gy), (45, 38, 28), 1)
            zm_preview = ZoneManager(updated_zones)
            drawn = zm_preview.draw_zones(preview_bgr)
            st.image(cv2.cvtColor(drawn, cv2.COLOR_BGR2RGB), use_container_width=True)

    # 3. Safety Thresholds
    with tab_thresh:
        st.info(
            "Demonstration thresholds are adjustable presets for testing, not certified crowd safety standards."
        )
        t1, t2 = st.columns(2)
        with t1:
            conf_thr = st.slider(
                "Person Confidence Threshold",
                0.15,
                0.85,
                float(settings.get("confidence_threshold", 0.35)),
                0.05,
                disabled=not can_edit,
            )
            low_max = st.number_input(
                "Low Density Max (ppl/m²)",
                0.2,
                5.0,
                float(settings.get("density_low_max", 1.0)),
                0.1,
                disabled=not can_edit,
            )
            mod_max = st.number_input(
                "Moderate Density Max (ppl/m²)",
                0.5,
                8.0,
                float(settings.get("density_moderate_max", 2.0)),
                0.1,
                disabled=not can_edit,
            )
            high_max = st.number_input(
                "High Density Max (ppl/m²)",
                1.0,
                12.0,
                float(settings.get("density_high_max", 4.0)),
                0.2,
                disabled=not can_edit,
            )
            over_pers = st.number_input(
                "Overcrowding Persistence (sec)",
                1.0,
                30.0,
                float(settings.get("overcrowding_persistence_sec", 3.0)),
                0.5,
                disabled=not can_edit,
            )
        with t2:
            path_occ = st.number_input(
                "Pathway Occupancy Count Threshold",
                1,
                30,
                int(settings.get("pathway_occupancy_threshold", 3)),
                1,
                disabled=not can_edit,
            )
            path_ovl = st.slider(
                "Pathway Area Overlap Threshold",
                0.05,
                0.80,
                float(settings.get("pathway_overlap_threshold", 0.22)),
                0.02,
                disabled=not can_edit,
            )
            path_dur = st.number_input(
                "Pathway Blockage Persistence (sec)",
                1.0,
                30.0,
                float(settings.get("pathway_blockage_duration_sec", 5.0)),
                0.5,
                disabled=not can_edit,
            )
            fall_dur = st.number_input(
                "Fall Candidate Persistence (sec)",
                1.0,
                15.0,
                float(settings.get("fall_persistence_sec", 2.5)),
                0.5,
                disabled=not can_edit,
            )
            motion_sens = st.slider(
                "Optical Flow Surge Sensitivity (x baseline)",
                1.2,
                5.0,
                float(settings.get("motion_sensitivity", 2.2)),
                0.1,
                disabled=not can_edit,
            )
            cooldown = st.number_input(
                "Alert Cooldown (sec)",
                2.0,
                120.0,
                float(settings.get("alert_cooldown_sec", 10.0)),
                1.0,
                disabled=not can_edit,
            )

        if can_edit and st.button("Save Safety Thresholds", type="primary"):
            settings.update(
                {
                    "confidence_threshold": conf_thr,
                    "density_low_max": low_max,
                    "density_moderate_max": mod_max,
                    "density_high_max": high_max,
                    "overcrowding_persistence_sec": over_pers,
                    "pathway_occupancy_threshold": path_occ,
                    "pathway_overlap_threshold": path_ovl,
                    "pathway_blockage_duration_sec": path_dur,
                    "fall_persistence_sec": fall_dur,
                    "motion_sensitivity": motion_sens,
                    "alert_cooldown_sec": cooldown,
                }
            )
            db.save_all_settings(settings)
            processor.update_configuration(settings, zones)
            st.success("Safety thresholds saved.")

    # 4. Notifications
    with tab_notif:
        active_notifier = notifier or getattr(processor, "notifier", None) or NotificationDispatcher(db, settings)
        readiness = active_notifier.get_channel_readiness(settings)

        st.info(
            "Configure non-blocking outbound notifications. Secrets (`FESTIVALGUARD_SMTP_PASSWORD`, "
            "`FESTIVALGUARD_TWILIO_ACCOUNT_SID`, `FESTIVALGUARD_TWILIO_AUTH_TOKEN`, sender numbers) "
            "are loaded from `.env` and never stored in SQLite."
        )

        m_col1, m_col2 = st.columns(2)
        with m_col1:
            notif_enabled = st.checkbox(
                "Enable Automatic Outbound Notifications on New Alerts",
                value=bool(settings.get("notifications_enabled", False)),
                disabled=not can_edit,
            )
        with m_col2:
            min_sev_val = str(settings.get("notification_min_severity", "High"))
            min_sev_idx = (
                SEVERITY_LEVELS.index(min_sev_val)
                if min_sev_val in SEVERITY_LEVELS
                else 2
            )
            min_sev = st.selectbox(
                "Minimum Alert Severity to Auto-Notify",
                SEVERITY_LEVELS,
                index=min_sev_idx,
                disabled=not can_edit,
            )

        n_col1, n_col2 = st.columns(2)
        with n_col1:
            st.markdown("#### Email (SMTP / SendGrid Relay)")
            email_en = st.checkbox(
                "Enable Email Alerts",
                value=bool(settings.get("notify_email_enabled", False)),
                disabled=not can_edit,
            )
            email_recips = st.text_input(
                "Email Recipients (comma-separated)",
                value=str(settings.get("notify_email_recipients", "")),
                placeholder="controlroom@festival.org, medic@festival.org",
                disabled=not can_edit,
            )
            smtp_host = st.text_input(
                "SMTP Host (blank uses FESTIVALGUARD_SMTP_HOST)",
                value=str(settings.get("smtp_host", "")),
                placeholder="smtp.gmail.com",
                disabled=not can_edit,
            )
            s_c1, s_c2 = st.columns(2)
            smtp_port = s_c1.number_input(
                "SMTP Port",
                min_value=1,
                max_value=65535,
                value=int(settings.get("smtp_port", 587)),
                step=1,
                disabled=not can_edit,
            )
            smtp_tls = s_c2.checkbox(
                "Use STARTTLS",
                value=bool(settings.get("smtp_use_tls", True)),
                disabled=not can_edit,
            )
            smtp_user = st.text_input(
                "SMTP Username (blank uses FESTIVALGUARD_SMTP_USER)",
                value=str(settings.get("smtp_user", "")),
                disabled=not can_edit,
            )
            smtp_from = st.text_input(
                "Sender Address (blank uses SMTP user / .env)",
                value=str(settings.get("smtp_from", "")),
                disabled=not can_edit,
            )
            pw_status = "Configured in `.env`" if readiness["Email"]["password_env_set"] else "Not set in `.env`"
            st.caption(f"`FESTIVALGUARD_SMTP_PASSWORD`: **{pw_status}**")

        with n_col2:
            st.markdown("#### Webhook (Slack / Teams / Discord / Siren API)")
            webhook_en = st.checkbox(
                "Enable Webhook Alerts",
                value=bool(settings.get("notify_webhook_enabled", False)),
                disabled=not can_edit,
            )
            webhook_url = st.text_input(
                "Webhook URL (blank uses FESTIVALGUARD_WEBHOOK_URL)",
                value=str(settings.get("notify_webhook_url", "")),
                placeholder="https://hooks.slack.com/services/...",
                type="password",
                disabled=not can_edit,
            )
            st.caption(f"Resolved Webhook Target: `{readiness['Webhook']['target_masked']}`")

            st.divider()
            st.markdown("#### Twilio SMS & WhatsApp")
            sms_en = st.checkbox(
                "Enable Twilio SMS Alerts",
                value=bool(settings.get("notify_twilio_sms_enabled", False)),
                disabled=not can_edit,
            )
            sms_to = st.text_input(
                "SMS Recipients (E.164, comma-separated)",
                value=str(settings.get("notify_twilio_sms_to", "")),
                placeholder="+15551234567, +15559876543",
                disabled=not can_edit,
            )
            wa_en = st.checkbox(
                "Enable Twilio WhatsApp Alerts",
                value=bool(settings.get("notify_twilio_whatsapp_enabled", False)),
                disabled=not can_edit,
            )
            wa_to = st.text_input(
                "WhatsApp Recipients (comma-separated)",
                value=str(settings.get("notify_twilio_whatsapp_to", "")),
                placeholder="+15551234567 or whatsapp:+15551234567",
                disabled=not can_edit,
            )
            tw_ready_sms = readiness["Twilio SMS"]
            st.caption(
                f"Twilio `.env` — SID: `{'OK' if tw_ready_sms['sid_env_set'] else 'Missing'}` | "
                f"Token: `{'OK' if tw_ready_sms['token_env_set'] else 'Missing'}` | "
                f"SMS From: `{'OK' if tw_ready_sms['from_env_set'] else 'Missing'}` | "
                f"WhatsApp From: `{'OK' if readiness['Twilio WhatsApp']['from_env_set'] else 'Missing'}`"
            )

        nb1, nb2 = st.columns(2)
        if can_edit and nb1.button("Save Notification Settings", type="primary", use_container_width=True):
            settings.update(
                {
                    "notifications_enabled": notif_enabled,
                    "notification_min_severity": min_sev,
                    "notify_email_enabled": email_en,
                    "notify_email_recipients": email_recips.strip(),
                    "smtp_host": smtp_host.strip(),
                    "smtp_port": int(smtp_port),
                    "smtp_use_tls": smtp_tls,
                    "smtp_user": smtp_user.strip(),
                    "smtp_from": smtp_from.strip(),
                    "notify_webhook_enabled": webhook_en,
                    "notify_webhook_url": webhook_url.strip(),
                    "notify_twilio_sms_enabled": sms_en,
                    "notify_twilio_sms_to": sms_to.strip(),
                    "notify_twilio_whatsapp_enabled": wa_en,
                    "notify_twilio_whatsapp_to": wa_to.strip(),
                }
            )
            db.save_all_settings(settings)
            processor.update_configuration(settings, zones)
            st.success("Notification settings saved to SQLite.")

        if can_edit and nb2.button("Send Test Notification (Enabled Channels)", use_container_width=True):
            active_notifier.update_settings(settings)
            test_results = active_notifier.send_test_notifications()
            if not test_results:
                st.warning("No notification channels are currently enabled.")
            else:
                st.dataframe(pd.DataFrame(test_results), use_container_width=True, hide_index=True)

        st.divider()
        st.markdown("#### Recent Notification Delivery Log")
        notif_logs = db.get_notification_logs(limit=50)
        if notif_logs:
            st.dataframe(
                pd.DataFrame(notif_logs)[
                    ["created_at", "incident_id", "channel", "recipient", "status", "detail"]
                ],
                use_container_width=True,
                hide_index=True,
            )
        else:
            st.caption("No outbound notifications recorded yet.")

    # 5. User Management
    with tab_users:
        st.caption(
            "Local session-based authentication with bcrypt-hashed passwords in SQLite (MVP local auth, not production JWT)."
        )
        if not can_manage_users:
            st.info("Only Admin users can create or delete accounts.")
        else:
            users = db.list_users()
            if users:
                st.dataframe(users, use_container_width=True, hide_index=True)
            else:
                st.info("No local users created yet.")

            with st.form("create_user_form"):
                u_name = st.text_input("New Username")
                u_pass = st.text_input("Password", type="password")
                u_role = st.selectbox("Role", ROLES)
                submitted = st.form_submit_button("Create User")
                if submitted:
                    if len(u_name.strip()) < 3 or len(u_pass) < 6:
                        st.error("Username must be >= 3 chars and password >= 6 chars.")
                    elif db.create_user(u_name.strip(), hash_password(u_pass), u_role):
                        st.success(f"Created user '{u_name.strip()}' ({u_role}).")
                        st.rerun()
                    else:
                        st.error("Username already exists.")

            deletable = [u["username"] for u in users if u["username"] != current_username]
            if deletable:
                del_target = st.selectbox("Delete User", deletable)
                if st.button("Delete Selected User"):
                    db.delete_user(del_target)
                    st.success(f"Deleted user '{del_target}'.")
                    st.rerun()
