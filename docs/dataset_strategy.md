# Dataset Strategy (existing data preserved; nothing here was downloaded)

## Inventory (verified 2026-12-09)

| Asset | Location | Contents |
|---|---|---|
| ShanghaiTech-style crowd pairs | `datasets/festival_crowd/images/{train,val}/{images,ground_truth}` | train: 400 jpg + 400 GT `.mat`; val: 316 + 316. `labels/` tree exists but is empty — ground truth lives beside images. Validated by `scripts/validate_datasets.py` (missing_gt=0, orphan_gt=0). |
| Demo clip | `sample_videos/demo_festival_clip.mp4` | 640×480, 12 fps, 96 frames (8 s), readable. Single clip; no scenario annotations. |
| Manifests | `datasets/manifests/*.json` | `video_manifest.json` (expected labels null = not annotated), `dataset_validation.json`. |
| Extracted frames | `outputs/extracted_frames/` | Sample extraction from demo clip (`scripts/extract_frames.py`). |

## Rules

- Demonstration videos are **evaluation/demo material, not supervised training data**.
- Expected-event labels must be human-annotated (start/end seconds) before any
  event-level precision/recall is reported; filenames never imply labels and
  inference never receives labels.
- Synthetic/AI-generated clips cannot prove real-world accuracy.
- Splits: keep recording-session/camera grouping together to prevent leakage;
  `scripts/create_dataset_splits.py` splits by source prefix with a seeded hash
  and copies (never moves) files.
- CSRNet training/eval use `.mat` point counts (see `docs/model_evaluation.md`:
  current checkpoint MAE 320.85 on 32 val images — retraining required).
- Large datasets are git-ignored (`datasets/`, `*.mat`); manifests are tracked.
- No dataset downloads or long training runs without explicit user approval.
