#!/usr/bin/env bash
set -euo pipefail
export CUDA_VISIBLE_DEVICES='' PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PYTHONPATH=project/src
TASK_PYTHON=/home/tokkio/miniconda3/envs/distress_build/bin/python
TASK_A=/opt/tokkio-data0/naa/resource_learning_20261203_v21/behavior_learning_revision/a
TASK_N=/opt/tokkio-data0/naa/resource_learning_20261203_v21/conditional_information_learning_20261204/a
"$TASK_PYTHON" -m pytest -q project/tests/test_naa_need_diagnostic_materials.py

# Optional byte-identical rebuild. Never overwrite a delivered release.
if [[ -n "${NEED_CPU_REBUILD_OUT:-}" ]]; then
  "$TASK_PYTHON" project/scripts/need_aware/need_diagnostic_materials.py \
    --a-root "$TASK_A" --project project \
    --authored-spec "$TASK_N/need_diagnostic_inputs/AUTHORED_SPEC.private.json" \
    --out "$NEED_CPU_REBUILD_OUT"
fi
