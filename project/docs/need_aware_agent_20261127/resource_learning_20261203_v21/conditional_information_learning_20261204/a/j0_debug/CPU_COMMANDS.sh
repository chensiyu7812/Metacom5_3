#!/usr/bin/env bash
set -euo pipefail
export CUDA_VISIBLE_DEVICES='' PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
TASK_PYTHON=/home/tokkio/miniconda3/envs/distress_build/bin/python
TASK_ROOT=/opt/tokkio-data0/naa/resource_learning_20261203_v21/conditional_information_learning_20261204/a
PYTHONPATH=project/src "$TASK_PYTHON" -m pytest -q project/tests/test_naa_j0_debug_contract.py

# Optional reproduction to a fresh directory, never the sealed delivery itself.
if [[ -n "${J0_DEBUG_REBUILD_OUT:-}" ]]; then
  "$TASK_PYTHON" project/scripts/need_aware/j0_debug_ready.py \
    --j0 "$TASK_ROOT/j0_v3" --m0 "$TASK_ROOT/m0_v3" \
    --subject-bindings "$TASK_ROOT/j0_debug_inputs_v1/SUBJECT_BINDINGS.private.json" \
    --repository "$PWD" --out "$J0_DEBUG_REBUILD_OUT"
fi
# No Judge run is started here. B binds the v2 contract and its specific approved
# run identity. Only DEBUG32_REQUESTS is a prompt-debug input; locked64 is not.
