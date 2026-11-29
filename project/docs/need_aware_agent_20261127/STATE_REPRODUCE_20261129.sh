#!/usr/bin/env bash
# Reference commands, CPU only. Existing immutable outputs deliberately fail;
# choose a new output directory for a recomputation. No GPU/model load here.
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1 CUDA_VISIBLE_DEVICES='' HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
export PYTHONPATH=project/src
naa_cpu=/opt/tokkio-data0/tokkio_envs/naa-cpu-py311/bin/python
naa_tokens=/opt/tokkio-data0/tokkio_envs/paper1-judges-py312/bin/python
naa_state=/opt/tokkio-data0/naa/20261129/a_state
naa_old=/opt/tokkio-data0/naa/20261129/a_system

"$naa_cpu" -B -m pytest -q project/tests/test_need_aware_valid_state.py project/tests/test_need_aware_state_seal.py project/tests/test_need_aware_system_science.py
"$naa_cpu" -B project/scripts/need_aware/analyze_state_posthoc.py --root "$naa_state" --old-ratings "$naa_old/scientific_review_joint2_v1/ratings.all.private.jsonl" --out "$naa_state/posthoc_analysis_recompute"
"$naa_tokens" -B project/scripts/need_aware/prepare_state_development.py --original "$naa_old/system_release" --prior-sealed "$naa_old/model_evaluation_joint2/seal-11d2d53fce4550ab/sealed" --out "$naa_state/material_recompute" --tokenizer /opt/tokkio-data0/tokkio_models/paper1_judges/qwen35_9b --source-audit "$naa_state/source21_audit.private.jsonl"
"$naa_tokens" -B project/scripts/need_aware/check_state_cpu.py --material "$naa_state/material_recompute" --tokenizer /opt/tokkio-data0/tokkio_models/paper1_judges/qwen35_9b --out "$naa_state/cpu_recompute"
"$naa_cpu" -B project/scripts/need_aware/prepare_state_review_material.py --material "$naa_state/material_recompute" --out "$naa_state/review_material_recompute"
# Future invocation only AFTER B has a genuinely sealed, jointly bound new run:
# "$naa_cpu" -B project/scripts/need_aware/score_state_development.py --material "$naa_state/material_v4" --sealed ACTUAL_SEAL --binding JOINT_BINDING.json --prior-ratings "$naa_old/scientific_review_joint2_v1/ratings.all.private.jsonl" --ratings ACTUAL_NEW_REVIEWS.jsonl --state-reviews ACTUAL_STATE_REVIEWS.jsonl --target-reviews ACTUAL_SOURCE_REVIEWS.jsonl --out NEW_IMMUTABLE_SCORE
