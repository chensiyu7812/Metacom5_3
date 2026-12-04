#!/usr/bin/env bash
set -euo pipefail
TASK_PYTHON=/home/tokkio/miniconda3/envs/distress_build/bin/python
TASK_A=/opt/tokkio-data0/naa/resource_learning_20261203_v21/behavior_learning_revision/a
TASK_M0=/opt/tokkio-data0/naa/resource_learning_20261203_v21/conditional_information_learning_20261204/a
export CUDA_VISIBLE_DEVICES='' PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PYTHONPATH=project/src
"$TASK_PYTHON" -m pytest -q project/tests/test_naa_m0_materials.py
# Set to a new path; delivered releases are immutable.
: "${M0_CPU_OUT:?Set M0_CPU_OUT to a fresh verification directory}"
"$TASK_PYTHON" project/scripts/need_aware/m0_materials.py \
  --a-root "$TASK_A" \
  --b-runtime /opt/tokkio-data0/tokkio_projects/Metacom5_3-naa-v21-exec-l1024 \
  --authored-spec "$TASK_M0/m0_v3/AUTHORED_SPEC.private.json" \
  --out "$M0_CPU_OUT"
