# Model Evaluation (measured 2026-12-09, CPU)

Reproduce: `.\.venv\Scripts\python.exe scripts\evaluate_models.py --max-samples 32`
Raw JSON: `outputs/evaluation/evaluation_20261209_185434.json`

> Rule: metrics without ground truth are reported as **NOT EVALUATED**, never estimated.

## CSRNet dense crowd counting — ShanghaiTech val (n=32)

Checkpoint `models/csrnet_shanghaitech_best.pth` (lightweight CSRNet, notebook-trained),
device CPU, input 384×256 ImageNet-normalized, count = density-map sum vs `.mat` point count.

| Metric | Measured |
|---|---|
| Samples | 32 (val split, first 32 pairs) |
| Mean ground-truth count | 528.06 |
| Mean predicted count | 289.88 |
| **MAE** | **320.85 people** |
| **RMSE** | **492.41 people** |
| Bias (mean signed error) | −238.19 (systematic under-prediction) |
| Mean latency | 185.2 ms/frame (CPU) |

Failure analysis: predictions are nearly constant (~270–330) regardless of true
count (172–1232 in the sample), i.e. this checkpoint does not meaningfully rank
scene density. Per the training notebook it was produced by a capped CPU run
(2 epochs / 64 images); it is a load-verified smoke checkpoint, **not** a
production density model. CSRNet is therefore **disabled by default**
(`enable_csrnet=false`), labelled experimental in UI/API, and must be retrained
(e.g. GPU/Colab per `docs/model_training.md`) and re-evaluated before any
operational reliance. Density overlays from it must not be presented as calibrated.

## YOLOv8n person detection — demo clip smoke (no GT)

`yolov8n.pt` (COCO person) on `sample_videos/demo_festival_clip.mp4`, sampled frames:
people counts `[2, 2, 2, 2, 3]`. Precision/recall/mAP: **NOT EVALUATED** — no
bounding-box annotations exist for this clip. Counts are real model output on
real frames (see `scripts/run_demo.py` full run: 96 frames, 2–3 visible people,
191 ms/frame mean with pose enabled).

## End-to-end pipeline latency (CPU, this machine)

`VideoProcessor.process_single_frame`, pose disabled, 8 frames of demo clip:
mean 117.8 ms, median 96.9 ms (~8.5 FPS). With pose enabled (`run_demo.py`,
96 frames): mean 191 ms/frame. Alert latency = frame processing + configured
persistence windows (e.g. 3 s overcrowding, 5 s pathway, 10 s bottleneck), so
the PDF "<3 s end-to-end" goal is **not guaranteed** on CPU and is reported as a
target only. Recommended CPU config: imgsz 416, frame_interval 2, pose_interval ≥2.

## Fall / pathway / motion event metrics

Event-level precision/recall: **NOT EVALUATED** — no time-annotated ground truth
exists for any clip in this repo (`datasets/manifests/video_manifest.json` records
null expected labels). Module logic is unit-tested with synthetic fixtures
(`tests/test_risk_engine.py`, `tests/test_m_features.py`); synthetic accuracy is
never reported as real-world accuracy.

## Known limitations

- Demo clip is short (8 s, sparse, synthetic); default zones are not calibrated to it.
- Optical flow reacts to camera pan/tilt — counter-flow/surge need a fixed camera
  or operator verification (alerts are labelled *Potential* / require review).
- CSRNet checkpoint requires retraining before operational use (above).
