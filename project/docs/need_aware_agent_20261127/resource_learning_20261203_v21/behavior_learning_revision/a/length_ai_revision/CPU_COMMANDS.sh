#!/usr/bin/env bash
# CPU only. No inference, GPU, train command, model weights or D1 replies.
set -euo pipefail
TASK_A=/opt/tokkio-data0/naa/resource_learning_20261203_v21/behavior_learning_revision/a
TASK_B_RUNTIME=/opt/tokkio-data0/tokkio_projects/Metacom5_3-naa-v21-exec-l1024
TASK_PYTHON=/home/tokkio/miniconda3/envs/distress_build/bin/python
export CUDA_VISIBLE_DEVICES='' PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1

# Existing delivered directories are immutable. Supply a fresh output path.
: "${CPU_CHECK_OUT:?Set CPU_CHECK_OUT to a new CPU verification output directory}"
"$TASK_PYTHON" project/scripts/need_aware/mixed_ai_cpu_check.py \
  --preparation "$TASK_A/mixed_supervision_v1" \
  --sync "$TASK_A/final_interface_v1/for_b" \
  --ready "$TASK_A/length_recovery_v1/for_b" \
  --b-binding "$TASK_A/length_b_sync_v1" \
  --ai-release "$TASK_A/ai_admission_v1" \
  --b-runtime "$TASK_B_RUNTIME" --out "$CPU_CHECK_OUT"

# FUTURE FINAL COMPILE: after B sealed L1/L2 and A actually read/compared all70.
# Do not run with synthetic reviews or treat pending queue as a comparison.
# mixed_final_fit.py --admission ai retains the unchanged old human path.
# Required arguments beyond the existing --preparation/--sync/--expansion-seal/
# --b-runtime/--out:
# --ready length_recovery_v1/for_b
# --b-binding length_b_sync_v1
# --ai-release ai_admission_v1 --ai-release <actual recovery AI release>
# --recovery-seal <B L1 part seal> --recovery-seal <B L2 part seal>
# --recovery-comparison <actual RECOVERY_COMPARISON70.private.jsonl>
# --selection <actual FINAL_SELECTION.private.json>
#
# Comparison fields enforced by mixed_ai_final.validate_comparisons:
# recovery_id, category, old_request_sha256, old_output_sha256,
# new_request_sha256, new_output_sha256, original_key_behavior,
# new_task_complete, error_changes, actual_new_tokens, actual_new_stop,
# reliable_natural_target, reviewer, reviewed_at, human_judgement=false,
# reason_zh. No actual output => failed/not_executed, never success.
#
# AI recovery release: AI_REVIEW_SEAL.json inventories AI_REVIEWS*.private.jsonl.
# reviewed_record(...) binds each actually read recovery to its normal input,
# source, original B output and four substantive authored review checks.
# Selection: reviewer, reviewed_at, human_judgement=false,
# selected:[{review_id, reason_zh}]. Exactly one chosen natural version per view.
#
# Final compiler emits G1.fit, AI_REVIEW_EXPORT + full AI_REVIEWS_ALL packet,
# TOKEN_ACCOUNT, STEP_COMPOSITION, receipt and seal, after B verify_fit_v21.
# B can use its existing --ai-review / --review-packets flags on these files.
# No new trainer or training hyperparameter is introduced.
