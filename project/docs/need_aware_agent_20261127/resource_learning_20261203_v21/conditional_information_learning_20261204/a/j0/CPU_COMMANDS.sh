#!/usr/bin/env bash
set -euo pipefail
export CUDA_VISIBLE_DEVICES='' PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
TASK_PYTHON=/home/tokkio/miniconda3/envs/distress_build/bin/python
TASK_A=/opt/tokkio-data0/naa/resource_learning_20261203_v21/behavior_learning_revision/a
TASK_J=/opt/tokkio-data0/naa/resource_learning_20261203_v21/conditional_information_learning_20261204/a
PYTHONPATH=project/src "$TASK_PYTHON" -m pytest -q project/tests/test_naa_j0_calibration.py

# Reproduction uses a fresh directory; the delivered j0_v3 is immutable.
if [[ -n "${J0_REBUILD_OUT:-}" ]]; then
  "$TASK_PYTHON" project/scripts/need_aware/j0_calibration.py \
    --source-root "$TASK_A" \
    --norm-overrides "$TASK_J/j0_authored_inputs/NORMATIVE_OVERRIDES.private.json" \
    --out "$J0_REBUILD_OUT"
fi

# Future actual human/Judge analysis, not executed by this preparation:
# j0_analyze.py --records "$TASK_J/j0_v3/FROZEN96.private.jsonl" \
#   --human-a <actual A export> --human-b <actual independent B export> \
#   --judge <one frozen locked64 Judge run> --judge-run <frozen run identity> \
#   --out <new analysis JSON>
# Without both real exports the analyzer returns pending and no enabled channel.
