#!/usr/bin/env bash
# CPU-only reproduction into a NEW private directory. No generation or training.
set -euo pipefail
PROBE_OUT="${1:?Supply a new private output directory}"
PROBE_A=/opt/tokkio-data0/naa/resource_learning_20261203_v21/conditional_information_learning_20261204/a
PROBE_PY=/home/tokkio/miniconda3/envs/distress_build/bin/python
export CUDA_VISIBLE_DEVICES=''
export PYTHONPATH=project/src
export PYTHONNOUSERSITE=1
export PYTHONDONTWRITEBYTECODE=1
export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
"$PROBE_PY" project/scripts/need_aware/understanding_probe_materials.py \
  --old-materials "$PROBE_A/need_diagnostic_v1" \
  --authored-reference "$PROBE_A/understanding_probe_v2/AUTHORED_REFERENCE.A_ONLY.private.json" \
  --approved-fit "$PROBE_A/g1_recovery_20261204/final_fit_v1/G1.fit.private.jsonl" \
  --out "$PROBE_OUT"
"$PROBE_PY" -m pytest -o addopts= -q \
  project/tests/test_naa_understanding_probe.py \
  project/tests/test_naa_need_diagnostic_materials.py \
  project/tests/test_naa_joint_need_constraints.py
"$PROBE_PY" project/scripts/need_aware/support_need_trace16.py --self-test
