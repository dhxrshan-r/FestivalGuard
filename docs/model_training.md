# Model Training (optional; app runs on pretrained weights without it)

Baseline (works today, CPU): Ultralytics `yolov8n.pt` + `yolov8n-pose.pt` in
`models/` (auto-downloaded by Ultralytics on first use if absent and online;
offline use requires placing files manually). The app never depends on custom
training completing.

| Task | Pipeline | Status |
|---|---|---|
| Person detection fine-tune | Ultralytics YOLO training on box-annotated festival frames (no such annotations exist in-repo yet) | Not started — needs annotated data + approval to run |
| CSRNet dense counting | `notebooks/FestivalGuard_Model_Building_and_Evaluation.ipynb` — `train_csrnet_shanghaitech` (ShanghaiTech jpg/mat pairs present: 400 train / 316 val) | Existing checkpoint is a capped CPU smoke run (measured MAE 320.85, see `model_evaluation.md`). Retrain on GPU/Colab (20 epochs in notebook) before enabling `enable_csrnet`. |
| Pose fall classification | Cue thresholds in `detection/fall_detector.py:evaluate_pose_cues` calibrated on labelled pose sequences | No labelled fall dataset in-repo; heuristic cues only, human confirmation mandatory |
| Event classification | Would need time-annotated clips (none annotated yet) | Not evaluated |

8 GB RAM guidance: lightweight models, imgsz 416, small batches, early stopping,
checkpoint to `models/` (new filename — never overwrite existing weights without
approval), evaluate with `scripts/evaluate_models.py` and record results in
`docs/model_evaluation.md` before flipping any enable flag. Do not start
long-running training without explicit user approval.
