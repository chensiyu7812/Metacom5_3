#!/usr/bin/env bash
# Deterministic CPU arithmetic / frozen score replay. Never launches inference.
set -euo pipefail
NAA_REPO=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
cd "$NAA_REPO"
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$NAA_REPO/project/src"
export CUDA_VISIBLE_DEVICES=''
export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
NAA_BASE=/opt/tokkio-data0/naa/20261129
NAA_REVIEW="$NAA_BASE/a_state/scientific_review_final_v1"
NAA_CPU=/opt/tokkio-data0/tokkio_envs/naa-cpu-py311/bin/python
NAA_NATIVE=/opt/tokkio-data0/tokkio_envs/paper1-judges-py312/bin/python
case "${1:-public}" in
 public)
  "$NAA_CPU" project/scripts/need_aware/analyze_state_final.py verify-public --out project/docs/need_aware_agent_20261127/state_scientific_results_20261130
  ;;
 private)
  : "${2:?Provide a NEW output directory; existing frozen scores must not be overwritten}"
  "$NAA_NATIVE" project/scripts/need_aware/score_state_development.py \
    --material "$NAA_BASE/a_state/material_v4" \
    --sealed "$NAA_BASE/agent_b/state_joint_final_v1/runs/state-joint-final-1/export" \
    --binding "$NAA_BASE/a_state/joint_final_v1/JOINT_STATE_BINDING.json" \
    --joint-overlay "$NAA_BASE/a_state/joint_evaluation_v1" \
    --bundle "$NAA_BASE/agent_b/state_joint_v4/bundle" \
    --ratings "$NAA_REVIEW/review_revision2/ratings.new127.private.jsonl" \
    --prior-ratings "$NAA_BASE/a_system/scientific_review_joint2_v1/ratings.all.private.jsonl" \
    --state-reviews "$NAA_REVIEW/state_entry1.private.jsonl" \
    --target-reviews "$NAA_REVIEW/source_targets21.private.jsonl" --out "$2"
  ;;
 derive)
  : "${2:?Provide a NEW output directory for full ledger and analysis recomputation}"
  "$NAA_CPU" project/scripts/need_aware/analyze_state_final.py derive --out "$2"
  ;;
 plots)
  "$NAA_REVIEW/plot_env/bin/python" project/scripts/need_aware/plot_state_final.py project/docs/need_aware_agent_20261127/state_scientific_results_20261130
  ;;
 tests)
  "$NAA_CPU" -m pytest -q project/tests/test_need_aware_state_scientific.py project/tests/test_need_aware_state_seal.py project/tests/test_need_aware_state_joint.py
  ;;
 *) exit 2 ;;
esac
