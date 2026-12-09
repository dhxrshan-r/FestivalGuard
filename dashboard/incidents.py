"""Incident Management page with filtering, snapshots, and resolution workflow."""

from __future__ import annotations

from datetime import datetime
import html
from typing import Dict, Optional

import streamlit as st

from config import INCIDENT_STATUSES, INCIDENT_TYPES, SEVERITY_LEVELS
from core.notifier import NotificationDispatcher
from dashboard.styles import render_page_header, severity_badge_html, status_badge_html
from utils.auth import has_permission
from utils.database import DatabaseManager
from utils.helpers import resolve_project_path


def render_incidents_page(
    db: DatabaseManager,
    current_user: Dict[str, str],
    notifier: Optional[NotificationDispatcher] = None,
) -> None:
    """Render SQLite-backed incident queue and Open->Acknowledged->Assigned->Resolved workflow."""
    render_page_header(
        "Incident Management",
        "Verify, acknowledge, assign, and resolve safety alerts with timestamped audit logs",
    )

    role = current_user.get("role", "Control Room Operator")
    can_view_all = has_permission(role, "view_all_incidents")
    can_ack = has_permission(role, "acknowledge_incident")
    can_assign = has_permission(role, "assign_incident")
    can_resolve = has_permission(role, "resolve_incident")
    can_notify = has_permission(role, "send_notifications")

    # Filters
    f1, f2, f3, f4 = st.columns(4)
    with f1:
        sev_filter = st.selectbox("Severity", ["All"] + SEVERITY_LEVELS)
    with f2:
        type_filter = st.selectbox("Incident Type", ["All"] + INCIDENT_TYPES)
    with f3:
        status_filter = st.selectbox("Status", ["All"] + INCIDENT_STATUSES)
    with f4:
        search_text = st.text_input("Search ID / Zone / Keyword", "")

    d1, d2, d3 = st.columns([1, 1, 2])
    with d1:
        use_date_filter = st.checkbox("Filter by date range", value=False)
    date_from = None
    date_to = None
    if use_date_filter:
        with d2:
            start_d = st.date_input("From Date", datetime.now().date())
            date_from = f"{start_d.strftime('%Y-%m-%d')} 00:00:00"
        with d3:
            end_d = st.date_input("To Date", datetime.now().date())
            date_to = f"{end_d.strftime('%Y-%m-%d')} 23:59:59"

    assigned_filter = None if can_view_all else current_user.get("username")
    incidents = db.get_incidents(
        severity=sev_filter,
        incident_type=type_filter,
        status=status_filter,
        assigned_to=assigned_filter,
        search=search_text.strip() or None,
        date_from=date_from,
        date_to=date_to,
        limit=250,
    )

    resp = db.calculate_response_times()
    s1, s2, s3, s4 = st.columns(4)
    s1.metric("Matching Incidents", len(incidents))
    s2.metric(
        "Open / Active",
        sum(1 for i in incidents if i.get("status") != "Resolved"),
    )
    s3.metric(
        "Avg Ack Time",
        f"{resp['avg_ack_seconds']:.1f}s" if resp["avg_ack_seconds"] is not None else "N/A",
    )
    s4.metric(
        "Avg Resolution Time",
        f"{resp['avg_resolve_seconds']:.1f}s" if resp["avg_resolve_seconds"] is not None else "N/A",
    )

    st.divider()

    if not incidents:
        st.info("No incidents match the selected filters.")
        return

    for inc in incidents:
        inc_id = inc["id"]
        with st.container():
            st.markdown(
                f"""
                <div class="fg-card">
                    <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
                        <div>
                            <strong style="font-size:1.05rem;">{html.escape(str(inc['incident_type']))}</strong>
                            <span style="color:#94A3B8; font-size:0.85rem; margin-left:8px;">{html.escape(str(inc_id))}</span>
                        </div>
                        <div>
                            {severity_badge_html(inc['severity'])}
                            {status_badge_html(inc['status'])}
                        </div>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            col_info, col_snap, col_actions = st.columns([1.4, 0.9, 1.1])

            with col_info:
                st.write(f"**Camera:** `{inc['camera_name']}` | **Zone:** `{inc['zone_name']}`")
                st.write(
                    f"**Created:** `{inc['created_at']}`"
                    + (
                        f" | **Video Time:** `{inc['video_timestamp']}`"
                        if inc.get("video_timestamp")
                        else ""
                    )
                )
                st.write(f"**Description:** {inc['description']}")
                st.info(f"**Recommended Action:** {inc['recommended_action']}")
                if inc.get("assigned_to"):
                    st.write(f"**Assigned To:** `{inc['assigned_to']}`")
                if inc.get("acknowledged_at"):
                    st.caption(f"Acknowledged at: {inc['acknowledged_at']}")
                if inc.get("resolved_at"):
                    st.caption(
                        f"Resolved at: {inc['resolved_at']} | Notes: {inc.get('resolution_notes') or 'None'}"
                    )
                inc_notifs = db.get_notification_logs(incident_id=inc_id, limit=3)
                if inc_notifs:
                    summary_parts = [
                        f"{n['channel']}: {n['status']}" for n in inc_notifs
                    ]
                    st.caption("Notifications: " + " | ".join(summary_parts))

            with col_snap:
                sp = resolve_project_path(inc.get("snapshot_path"))
                if sp and sp.exists():
                    st.image(str(sp), caption="Incident Snapshot", use_container_width=True)
                else:
                    st.caption("No snapshot captured for this incident.")

            with col_actions:
                if inc["status"] == "Open" and can_ack:
                    if st.button("Acknowledge", key=f"ack_{inc_id}", use_container_width=True):
                        db.acknowledge_incident(inc_id)
                        st.rerun()

                if inc["status"] != "Resolved" and can_assign:
                    assignee = st.text_input(
                        "Assign Operator / Volunteer",
                        value=inc.get("assigned_to") or "",
                        key=f"assignee_txt_{inc_id}",
                        placeholder="e.g., volunteer_gate_a",
                    )
                    if st.button("Assign", key=f"assign_{inc_id}", use_container_width=True):
                        if assignee.strip():
                            db.assign_incident(inc_id, assignee)
                            st.rerun()
                        else:
                            st.warning("Enter an operator or volunteer name.")

                if inc["status"] != "Resolved" and can_notify and notifier is not None:
                    if st.button(
                        "Send / Escalate Alert",
                        key=f"notify_{inc_id}",
                        use_container_width=True,
                    ):
                        results = notifier.dispatch_sync(inc, force=True)
                        if not results:
                            st.warning("No outbound notification channels enabled in Settings.")
                        else:
                            sent = sum(1 for r in results if r["status"] == "Sent")
                            st.info(f"Notification run complete: {sent}/{len(results)} sent.")

                if inc["status"] != "Resolved" and can_resolve:
                    notes = st.text_input(
                        "Resolution Notes",
                        key=f"notes_{inc_id}",
                        placeholder="Verified & cleared...",
                    )
                    if st.button(
                        "Mark Resolved",
                        key=f"res_{inc_id}",
                        type="primary",
                        use_container_width=True,
                    ):
                        db.resolve_incident(inc_id, notes)
                        st.rerun()
                elif inc["status"] == "Resolved":
                    st.success("Resolved")

            st.divider()
