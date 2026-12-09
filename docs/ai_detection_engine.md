# AI Detection Engine

| Module | File | Method | Output / limits |
|---|---|---|---|
| Person detection + tracking | `detection/crowd_detector.py` | Ultralytics YOLOv8n (`models/yolov8n.pt`), ByteTrack (`bytetrack.yaml`), COCO person + obstruction classes | Boxes/conf/track_id; session-local entry/exit/unique counts (track disappearance/reappearance events, not identity). No face recognition. |
| Zone analytics | `core/zone_manager.py` | Bottom-center point membership; rectangle or polygon (ray casting); density = count / configured `area_sqm` | `estimated_density` is only as valid as the configured area (labelled); `max_people` occupancy fallback; Low/Moderate/High/Critical tiers are configurable defaults, not certified standards. |
| Pathway blockage | `detection/pathway_detector.py` | Occupancy count + bbox-overlap + COCO obstruction objects sustained ≥ configured duration | Clear / Partially Occupied / Blocked; emergency-route zones escalate to Potential Emergency Exit Blockage (Critical). Heuristic ROI method, not segmentation. |
| Fall / lying | `detection/fall_detector.py` | YOLOv8n-Pose keypoints; 5 cues (torso angle, bbox aspect, shoulder–hip collapse, sudden change, persistence); states NORMAL→POSSIBLE_FALL→FALL_DETECTED/SUSTAINED_LYING | Single horizontal bbox never alerts; persistence + keypoint-confidence gated; uncertainty labelled, no medical claims. |
| Motion | `detection/motion_detector.py` | Farneback dense flow at 320px, rolling baseline, per-zone dominant direction/consistency | Surge (spike+persistence), then counter-flow vs `expected_direction_deg` and gate bottleneck (sustained rising occupancy) evaluators. Camera pan inflates flow — fixed cameras + human review required. |
| Dense crowd | `detection/csrnet_detector.py` | CSRNet (notebook architecture, strict checkpoint load), 384×256 ImageNet norm, count = density sum | Measured MAE 320.9 on 32 ShanghaiTech val images (weak checkpoint) — disabled by default, experimental; degraded status reported honestly when weights fail. |
| Heatmap | `detection/heatmap_generator.py` | Decaying accumulation of real detection points, Gaussian blur, JET overlay | Detection-based occupancy visualization, explicitly **not** a learned CSRNet density map. |

Temporal validation is uniform: persistence windows, alert cooldowns, dedup by
(type, zone) in `core/alert_engine.py`, and density tiers require sustained
conditions. Inference scheduling: detection every processed frame (post
frame-skip), pose every `pose_interval`, CSRNet every `enable_csrnet_interval`
frames when enabled, flow on the (already interval-skipped) frame stream.
