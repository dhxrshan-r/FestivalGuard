# Risk Assessment Engine (`core/risk_engine.py:RiskEngine.assess`)

Inputs per frame: zone stats (count, estimated density, density level, occupancy
ratio vs `max_people`), pathway results, fall results, motion result (surge /
counter-flow / bottleneck). Output: overall `risk_level`
(Low/Moderate/High/Critical), heuristic `risk_score` 0–100, contributing factors.

Key rules (all thresholds are configurable engineering defaults in
`config.py:DEFAULT_SETTINGS`, **not** scientifically validated/certified limits):
- Density tier per zone drives the floor (High/Critical zone ⇒ at least that level).
- Blocked pathway ⇒ ≥High; emergency-route blockage handled at alert level as Critical.
- Confirmed fall candidate (Possible Fall) ⇒ Critical; monitoring posture ⇒ Moderate.
- Possible Crowd Surge ⇒ Critical; counter-flow/gate-bottleneck alerts ⇒ ≥High.
- Zone at/over `max_people` ⇒ ≥High even when density is unconfigured.

The score is a transparent heuristic aggregation for triage — it is not a
calibrated probability and is labelled as a score in the UI. Temporal
persistence/cooldown/dedup live in `AlertEngine`, so risk level can move
immediately while alerts only fire after sustained conditions.
