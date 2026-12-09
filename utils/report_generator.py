"""PDF safety analysis report and CSV export generator using ReportLab."""

from __future__ import annotations

import csv
import io
import logging
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
from xml.sax.saxutils import escape as xml_escape

from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    Image as RLImage,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from config import APP_NAME, REPORTS_DIR
from utils.helpers import resolve_project_path

logger = logging.getLogger(__name__)


def generate_incidents_csv(incidents: List[Dict[str, Any]]) -> bytes:
    """Export incident records to UTF-8 CSV bytes."""
    output = io.StringIO()
    fieldnames = [
        "id",
        "incident_type",
        "severity",
        "camera_name",
        "zone_name",
        "created_at",
        "video_timestamp",
        "status",
        "assigned_to",
        "acknowledged_at",
        "resolved_at",
        "description",
        "recommended_action",
        "resolution_notes",
    ]
    writer = csv.DictWriter(output, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    for inc in incidents:
        writer.writerow(inc)
    return output.getvalue().encode("utf-8")


def generate_metrics_csv(metrics: List[Dict[str, Any]]) -> bytes:
    """Export monitoring metrics to UTF-8 CSV bytes."""
    output = io.StringIO()
    fieldnames = [
        "id",
        "timestamp",
        "camera_name",
        "people_count",
        "estimated_density",
        "motion_intensity",
        "risk_level",
        "processing_fps",
    ]
    writer = csv.DictWriter(output, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    for row in metrics:
        writer.writerow(row)
    return output.getvalue().encode("utf-8")


def generate_safety_report_pdf(
    event_name: str,
    camera_name: str,
    monitoring_duration_str: str,
    total_processed_frames: int,
    metrics: List[Dict[str, Any]],
    incidents: List[Dict[str, Any]],
    response_times: Dict[str, Optional[float]],
    output_path: Optional[Path] = None,
) -> bytes:
    """Generate a ReportLab PDF safety analysis report and return its bytes."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=36,
        leftMargin=36,
        topMargin=42,
        bottomMargin=36,
        title=f"{APP_NAME} — Festival Safety Analysis Report",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "FGTitle",
        parent=styles["Title"],
        fontSize=18,
        textColor=colors.HexColor("#0F172A"),
        spaceAfter=6,
    )
    subtitle_style = ParagraphStyle(
        "FGSub",
        parent=styles["Normal"],
        fontSize=10,
        textColor=colors.HexColor("#475569"),
        spaceAfter=14,
    )
    heading_style = ParagraphStyle(
        "FGHeading",
        parent=styles["Heading2"],
        fontSize=13,
        textColor=colors.HexColor("#1E3A8A"),
        spaceBefore=10,
        spaceAfter=6,
    )
    body_style = ParagraphStyle(
        "FGBody",
        parent=styles["Normal"],
        fontSize=9.5,
        leading=13,
        textColor=colors.HexColor("#1E293B"),
    )
    cell_style = ParagraphStyle(
        "FGCell",
        parent=styles["Normal"],
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor("#1E293B"),
        wordWrap="CJK",
    )
    cell_bold_style = ParagraphStyle(
        "FGCellBold",
        parent=cell_style,
        fontName="Helvetica-Bold",
        textColor=colors.white,
    )

    elements: List[Any] = []
    gen_date = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    elements.append(Paragraph("FestivalGuard AI — Festival Safety Analysis Report", title_style))
    elements.append(
        Paragraph(
            f"Event: <b>{xml_escape(str(event_name))}</b> &nbsp;|&nbsp; "
            f"Camera: <b>{xml_escape(str(camera_name))}</b> &nbsp;|&nbsp; Generated: {gen_date}",
            subtitle_style,
        )
    )

    # Compute summary stats from actual recorded data
    people_counts = [int(m.get("people_count", 0)) for m in metrics]
    densities = [
        float(m["estimated_density"])
        for m in metrics
        if m.get("estimated_density") is not None
    ]
    peak_crowd = max(people_counts) if people_counts else 0
    avg_crowd = round(sum(people_counts) / len(people_counts), 2) if people_counts else 0.0
    peak_density = f"{max(densities):.2f} ppl/m²" if densities else "Not Configured / N/A"

    total_inc = len(incidents)
    resolved_inc = sum(1 for i in incidents if i.get("status") == "Resolved")
    unresolved_inc = total_inc - resolved_inc

    avg_ack = response_times.get("avg_ack_seconds")
    avg_res = response_times.get("avg_resolve_seconds")
    avg_ack_str = f"{avg_ack:.1f}s" if avg_ack is not None else "N/A"
    avg_res_str = f"{avg_res:.1f}s" if avg_res is not None else "N/A"

    small_style = ParagraphStyle(
        "FGSmall",
        parent=styles["Normal"],
        fontSize=8.2,
        leading=11,
        textColor=colors.HexColor("#475569"),
        wordWrap="CJK",
    )

    def _cell(val: Any, bold: bool = False) -> Paragraph:
        return Paragraph(xml_escape(str(val)), cell_bold_style if bold else cell_style)

    elements.append(Paragraph("1. Monitoring & Executive Summary", heading_style))
    summary_data = [
        [_cell("Metric", True), _cell("Observed Value", True), _cell("Metric", True), _cell("Observed Value", True)],
        [_cell("Event Name"), _cell(event_name), _cell("Monitoring Duration"), _cell(monitoring_duration_str)],
        [_cell("Camera Source"), _cell(camera_name), _cell("Total Processed Frames"), _cell(total_processed_frames)],
        [_cell("Peak Visible Crowd"), _cell(peak_crowd), _cell("Average Visible Crowd"), _cell(avg_crowd)],
        [_cell("Peak Est. Density"), _cell(peak_density), _cell("Total Incidents"), _cell(total_inc)],
        [_cell("Resolved Incidents"), _cell(resolved_inc), _cell("Unresolved Incidents"), _cell(unresolved_inc)],
        [_cell("Avg Ack Time"), _cell(avg_ack_str), _cell("Avg Resolution Time"), _cell(avg_res_str)],
    ]
    summary_table = Table(summary_data, colWidths=[1.45 * inch, 1.9 * inch, 1.55 * inch, 1.8 * inch])
    summary_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E293B")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("BACKGROUND", (0, 1), (0, -1), colors.HexColor("#F1F5F9")),
                ("BACKGROUND", (2, 1), (2, -1), colors.HexColor("#F1F5F9")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(summary_table)
    elements.append(Spacer(1, 10))

    # Incident breakdown by type and severity
    elements.append(Paragraph("2. Incident Distribution", heading_style))
    type_counts = Counter(i.get("incident_type", "Unknown") for i in incidents)
    sev_counts = Counter(i.get("severity", "Unknown") for i in incidents)

    if incidents:
        dist_rows = [[_cell("Category", True), _cell("Label", True), _cell("Count", True)]]
        for t_name, cnt in sorted(type_counts.items()):
            dist_rows.append([_cell("Incident Type"), _cell(t_name), _cell(cnt)])
        for s_name in ("Critical", "High", "Moderate", "Low"):
            if sev_counts.get(s_name, 0) > 0:
                dist_rows.append([_cell("Severity"), _cell(s_name), _cell(sev_counts[s_name])])
        dist_table = Table(dist_rows, colWidths=[1.8 * inch, 3.4 * inch, 1.5 * inch])
        dist_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A8A")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                    ("PADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        elements.append(dist_table)
    else:
        elements.append(Paragraph("No safety incidents were recorded during this monitoring window.", body_style))
    elements.append(Spacer(1, 10))

    # Incident details table
    elements.append(Paragraph("3. Incident Details Log", heading_style))
    if incidents:
        inc_rows = [[
            _cell("ID", True),
            _cell("Type", True),
            _cell("Severity", True),
            _cell("Zone", True),
            _cell("Timestamp", True),
            _cell("Status", True),
        ]]
        for inc in incidents[:30]:
            inc_rows.append(
                [
                    Paragraph(xml_escape(str(inc.get("id", ""))[:18]), small_style),
                    Paragraph(xml_escape(str(inc.get("incident_type", ""))), small_style),
                    Paragraph(xml_escape(str(inc.get("severity", ""))), small_style),
                    Paragraph(xml_escape(str(inc.get("zone_name", ""))), small_style),
                    Paragraph(xml_escape(str(inc.get("created_at", ""))), small_style),
                    Paragraph(xml_escape(str(inc.get("status", ""))), small_style),
                ]
            )
        inc_table = Table(
            inc_rows,
            colWidths=[1.25 * inch, 1.35 * inch, 0.75 * inch, 1.1 * inch, 1.3 * inch, 0.85 * inch],
        )
        inc_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8.0),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("PADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        elements.append(inc_table)
    else:
        elements.append(Paragraph("No incidents to list.", body_style))
    elements.append(Spacer(1, 10))

    # Selected incident snapshots
    snap_items = []
    for inc in incidents:
        sp = resolve_project_path(inc.get("snapshot_path"))
        if sp and sp.exists():
            snap_items.append((inc, sp))
        if len(snap_items) >= 4:
            break

    if snap_items:
        elements.append(Paragraph("4. Selected Incident Snapshots", heading_style))
        for inc, sp in snap_items:
            try:
                elements.append(
                    Paragraph(
                        f"<b>{xml_escape(str(inc['id']))}</b> — "
                        f"{xml_escape(str(inc['incident_type']))} ({xml_escape(str(inc['severity']))}) | "
                        f"{xml_escape(str(inc['zone_name']))} at {xml_escape(str(inc['created_at']))}",
                        small_style,
                    )
                )
                elements.append(Spacer(1, 3))
                with PILImage.open(sp) as im:
                    iw, ih = im.size
                img_w = 4.2 * inch
                img_h = min(2.8 * inch, img_w * (float(ih) / max(1.0, float(iw))))
                elements.append(RLImage(str(sp), width=img_w, height=img_h))
                elements.append(Spacer(1, 8))
            except Exception as exc:
                logger.warning("Could not embed snapshot %s in PDF: %s", sp, exc)

    # Safety Recommendations & Disclaimer
    elements.append(Paragraph("5. Safety Recommendations", heading_style))
    recs = [
        "• Review all Critical and High severity alerts with on-ground safety marshals and medical teams.",
        "• Keep Emergency Exit and Main Walkway corridors clear of unattended objects and stationary congestion.",
        "• Calibrate physical zone area measurements (m²) before relying on density estimates for crowd planning.",
        "• Ensure camera mounts remain steady; camera shake or panning can trigger false optical-flow alerts.",
    ]
    for r in recs:
        elements.append(Paragraph(r, body_style))

    elements.append(Spacer(1, 10))
    elements.append(Paragraph("6. Model Limitations & Human Verification Disclaimer", heading_style))
    disclaimer = (
        "FestivalGuard AI is an experimental AI safety-monitoring prototype, NOT a certified emergency "
        "management or life-safety system. Density values are estimates derived from visible YOLOv8n "
        "detections divided by user-provided zone areas. Pose-based fall detections are heuristic "
        "candidates only, and optical flow alerts indicate elevated pixel motion rather than confirmed "
        "stampedes. All generated alerts require prompt human operator verification before field dispatch."
    )
    elements.append(Paragraph(disclaimer, small_style))

    doc.build(elements)
    pdf_bytes = buffer.getvalue()
    buffer.close()

    if output_path is None:
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_path = REPORTS_DIR / f"FestivalGuard_Safety_Report_{stamp}.pdf"
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(pdf_bytes)
    except Exception as exc:
        logger.warning("Could not write PDF copy to disk: %s", exc)

    return pdf_bytes
