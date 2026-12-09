"""Risk assessment engine combining crowd, pathway, fall, and motion signals."""

from __future__ import annotations

from typing import Any, Dict, List, Optional


SEVERITY_RANK = {"Low": 0, "Moderate": 1, "High": 2, "Critical": 3}


class RiskEngine:
    """Aggregates module outputs into an overall festival zone risk level."""

    @staticmethod
    def assess(
        zone_stats: Dict[str, Dict[str, Any]],
        pathway_results: Optional[Dict[str, Dict[str, Any]]] = None,
        fall_results: Optional[List[Dict[str, Any]]] = None,
        motion_result: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Compute overall risk level, score, and contributing safety factors."""
        max_rank = 0
        risk_score = 10
        factors: List[str] = []

        # 1. Crowd density risk across configured zones
        for z_name, stat in zone_stats.items():
            level = stat.get("density_level", "Low")
            if level in SEVERITY_RANK:
                rank = SEVERITY_RANK[level]
                if rank > max_rank:
                    max_rank = rank
                if rank >= 1:
                    density_val = stat.get("estimated_density")
                    factors.append(
                        f"{z_name} density {level}"
                        + (f" ({density_val:.2f} ppl/m²)" if density_val is not None else "")
                    )
                risk_score = max(risk_score, 20 + rank * 22)

        # 2. Pathway blockage risk
        blocked_count = 0
        occupied_count = 0
        if pathway_results:
            for p_name, p_stat in pathway_results.items():
                status = p_stat.get("status", "Clear")
                if status == "Blocked":
                    blocked_count += 1
                    max_rank = max(max_rank, SEVERITY_RANK["High"])
                    risk_score = max(risk_score, 78)
                    factors.append(f"Pathway Blocked: {p_name}")
                elif status == "Partially Occupied":
                    occupied_count += 1
                    max_rank = max(max_rank, SEVERITY_RANK["Moderate"])
                    risk_score = max(risk_score, 45)
                    factors.append(f"Pathway Partially Occupied: {p_name}")

        # 3. Pose-based fall / lying posture risk
        suspected_falls = 0
        if fall_results:
            for f_item in fall_results:
                label = f_item.get("label", "Normal Posture")
                if label in ("Possible Fall", "Sustained Lying Posture"):
                    suspected_falls += 1
                    if f_item.get("confirmed_candidate", False):
                        max_rank = max(max_rank, SEVERITY_RANK["Critical"])
                        risk_score = max(risk_score, 90)
                        factors.append(f"{label} detected (Track {f_item.get('track_id', '?')})")
                    else:
                        max_rank = max(max_rank, SEVERITY_RANK["Moderate"])
                        risk_score = max(risk_score, 55)
                elif label == "Posture Monitoring" and float(f_item.get("duration_sec", 0.0)) >= 0.8:
                    max_rank = max(max_rank, SEVERITY_RANK["Moderate"])
                    risk_score = max(risk_score, 55)
                    factors.append(
                        f"Lying posture monitoring (Track {f_item.get('track_id', '?')}, "
                        f"{float(f_item.get('duration_sec', 0.0)):.1f}s)"
                    )

        # 3b. Zone max-people occupancy (when configured, independent of density)
        for z_name, stat in zone_stats.items():
            ratio = stat.get("occupancy_ratio")
            if ratio is not None and ratio >= 1.0:
                max_rank = max(max_rank, SEVERITY_RANK["High"])
                risk_score = max(risk_score, 80)
                factors.append(f"{z_name} at/over configured maximum ({stat.get('count')} people)")

        # 4. Sudden crowd movement risk
        if motion_result:
            for cf in motion_result.get("counterflow_results", []) or []:
                if cf.get("alert_triggered"):
                    max_rank = max(max_rank, SEVERITY_RANK["High"])
                    risk_score = max(risk_score, 74)
                    factors.append(f"Counter-flow in {cf.get('zone', '?')}")
            for bn in motion_result.get("bottleneck_results", []) or []:
                if bn.get("alert_triggered"):
                    max_rank = max(max_rank, SEVERITY_RANK["High"])
                    risk_score = max(risk_score, 76)
                    factors.append(f"Potential gate bottleneck in {bn.get('zone', '?')}")
            m_class = motion_result.get("classification", "Normal Movement")
            if m_class == "Possible Crowd Surge":
                max_rank = max(max_rank, SEVERITY_RANK["Critical"])
                risk_score = max(risk_score, 88)
                factors.append("Possible Crowd Surge (optical flow spike)")
            elif m_class == "Elevated Movement":
                max_rank = max(max_rank, SEVERITY_RANK["Moderate"])
                risk_score = max(risk_score, 52)
                factors.append("Elevated crowd movement")

        inv_rank = {v: k for k, v in SEVERITY_RANK.items()}
        overall_level = inv_rank.get(max_rank, "Low")

        return {
            "risk_level": overall_level,
            "risk_score": min(100, int(risk_score)),
            "factors": factors,
            "blocked_pathways": blocked_count,
            "occupied_pathways": occupied_count,
            "suspected_falls": suspected_falls,
        }
