# Alert Engine (`core/alert_engine.py`, `core/notifier.py`)

Detection events → validated alerts. Every emitted alert also writes a
`detection_events` evidence row (type, zone, severity, measurements, incident id).

| Category | Trigger (all persistence-gated) | Severity |
|---|---|---|
| Overcrowding / Critical Crowd Density | Zone density tier High/Critical sustained ≥ `overcrowding_persistence_sec` (High→Critical carries the start time) | High / Critical |
| Pathway Blockage | Sustained occupancy/overlap in walkway zone (`Blocked` from PathwayDetector) | High |
| Potential Emergency Exit Blockage | Same, in an `emergency_route` zone | Critical |
| Possible Fall / Sustained Lying Posture | Pose candidate confirmed after `fall_persistence_sec` | Critical / High |
| Sudden Crowd Movement | Flow spike vs rolling baseline + persistence (MotionDetector) | High |
| Counter-Flow Movement | Dominant direction opposes configured expected direction, sustained | High |
| Potential Gate Bottleneck | Gate occupancy high/rising sustained (`bottleneck_*`) | High |
| Camera Offline | Source failure (`record_camera_offline`) | High |

Dedup/cooldown: per (type, zone) — within `alert_cooldown_sec` the existing open
incident's description/measurements are updated instead of creating duplicates.
Snapshots (JPEG) attach when a frame is available. Recommended actions come from
`config.RECOMMENDED_ACTIONS`. Notifications (email/webhook/Twilio SMS+WhatsApp)
dispatch via env-configured channels with severity filtering and DB logging;
`GET /api/settings` reports channel readiness — no credentials ⇒ in-app alerts only.
High-consequence actions (dispatch, sirens, gate actuation) are **never**
automated; an operator confirms first.
