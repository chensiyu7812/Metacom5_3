#!/usr/bin/env bash
# Existing B standard reader. Default is CPU checks; never infers GPU authorization.
set -euo pipefail
mode=${1:-check}
bundle=${2:?Usage: gpref_handoff.sh check|train BUNDLE OUT [APPROVAL]}
out=${3:?Output directory required}
repo_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd)
cd "$repo_root"
export PYTHONPATH="$repo_root/project/src${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONNOUSERSITE=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
python_exec=${GPREF_PYTHON:-/opt/tokkio-data0/tokkio_envs/paper1-judges-py312/bin/python}
case "$mode" in
  check)
    export CUDA_VISIBLE_DEVICES=''
    mkdir -p "$out"
    "$python_exec" project/scripts/need_aware/verify_gpref.py --bundle "$bundle" --out "$out/INDEPENDENT_CHECK.json"
    "$python_exec" project/scripts/need_aware/resource_learning_run.py check-reader \
      --fit "$bundle/Gpref.fit.private.jsonl" --forbidden-owners "$bundle/FORBIDDEN_FAMILIES.txt" --out "$out/CHECK_READER.json"
    ;;
  train)
    approval=${4:?Training requires a separately authorized, bounded B approval file}
    "$python_exec" project/scripts/need_aware/verify_gpref.py --bundle "$bundle"
    "$python_exec" project/scripts/need_aware/resource_learning_run.py train-reader --method Gpref \
      --fit "$bundle/Gpref.fit.private.jsonl" --forbidden-owners "$bundle/FORBIDDEN_FAMILIES.txt" \
      --out "$out" --approval "$approval"
    ;;
  *) echo 'Unknown mode; choose check or train.' >&2; exit 2;;
esac
