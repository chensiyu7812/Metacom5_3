#!/usr/bin/env bash
set -euo pipefail
export CUDA_VISIBLE_DEVICES='' PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PYTHONPATH=project/src
TASK_PYTHON=/home/tokkio/miniconda3/envs/distress_build/bin/python
TASK_A=/opt/tokkio-data0/naa/resource_learning_20261203_v21/conditional_information_learning_20261204/a
"$TASK_PYTHON" -m pytest -q project/tests/test_naa_joint_need_constraints.py
if [[ -n "${JOINT_CPU_REBUILD_OUT:-}" ]]; then
  "$TASK_PYTHON" project/scripts/need_aware/joint_need_constraints.py \
    --m0 "$TASK_A/m0_v3" \
    --spec "$TASK_A/joint_need_constraints_inputs/AUTHORED_SPEC.private.json" \
    --out "$JOINT_CPU_REBUILD_OUT"
fi
