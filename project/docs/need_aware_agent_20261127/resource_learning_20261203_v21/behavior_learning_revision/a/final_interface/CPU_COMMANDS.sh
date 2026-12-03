#!/usr/bin/env bash
# CPU reproduction into a NEW directory. Never point --out at a sealed release.
set -euo pipefail
: "${SYNC_OUT:?Set SYNC_OUT to a new absolute output directory}"
A_REPO=/opt/tokkio-data0/tokkio_projects/Metacom5_3-guidance-a
B_REPO=/opt/tokkio-data0/tokkio_projects/Metacom5_3-naa-v21-exec-g1
PREP=/opt/tokkio-data0/naa/resource_learning_20261203_v21/behavior_learning_revision/a/mixed_supervision_v1
V21=/opt/tokkio-data0/naa/resource_learning_20261203_v21
PY=/home/tokkio/miniconda3/envs/distress_build/bin/python
export PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1 CUDA_VISIBLE_DEVICES='' HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
export PYTHONPATH="$B_REPO/project/src"
"$PY" "$A_REPO/project/scripts/need_aware/mixed_final_interface.py" \
  --preparation "$PREP" --old-open "$V21/a/pilot_release_v2/eval/Open-dev.runtime.private.jsonl" \
  --support-fit "$V21/a/pilot_release_v2/train/G1_G2.fit.private.jsonl" \
  --old-forbidden "$V21/behavior_learning_revision/b/g1_prep_v1/FORBIDDEN_FAMILIES_FIT.txt" --out "$SYNC_OUT"
BUNDLE="$SYNC_OUT/for_b"
"$PY" "$B_REPO/project/scripts/need_aware/resource_learning_run.py" materialize-dev-natural \
  --dev "$BUNDLE/DEV104.runtime.private.jsonl" --expect 104 \
  --fit-families "$BUNDLE/FIT_AND_CANDIDATE_FAMILIES.txt" --out "$BUNDLE/dev104_cpu"
"$PY" "$B_REPO/project/scripts/need_aware/resource_learning_run.py" materialize-guidance \
  --views "$BUNDLE/NEW_CANDIDATE_VIEWS48.private.jsonl" --conditions H0,H2 --expect-views 48 \
  --forbidden-owners "$BUNDLE/FORBIDDEN_OWNERS_DEV104.txt" \
  --forbidden-families "$BUNDLE/FORBIDDEN_FAMILIES_FIT.txt" --out "$BUNDLE/candidate96_cpu"
"$PY" "$B_REPO/project/scripts/need_aware/resource_learning_run.py" check-reader \
  --fit "$BUNDLE/G1_AUXILIARY_FIT135.private.jsonl" --plan v21 \
  --forbidden-owners "$BUNDLE/FORBIDDEN_OWNERS_DEV104.txt" --out "$BUNDLE/AUX135_B_READER_CHECK.json"
"$PY" "$A_REPO/project/scripts/need_aware/mixed_final_validate.py" --preparation "$PREP" \
  --sync "$BUNDLE" --b-runtime "$B_REPO" \
  --old-open-requests "$V21/behavior_learning_revision/b/g1_prep_v1/dev_open60_plan/requests.private.jsonl"
# No generation or training command belongs in this CPU reproduction.
