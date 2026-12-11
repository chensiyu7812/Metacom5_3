#!/bin/bash
# NAC B9-D1 strong-prompt diagnostic queue (researcher approval 12-11): G0 Qwen3.5-9B, no adapter, <= 186 calls,
# GPU <= 1800 s over ALL stages, GPU wait <= 12 h CUMULATIVE over every launch of this queue (GPU_WAIT_SECONDS file),
# no retry, no added control. A6000 only when it has >= 40 GiB free AND no other process (never touches a foreign
# job). Per stage: wait -> prepare (CPU, d1_diag.py stage over the sealed earlier runs) -> approval (d1_approval.py,
# from the verbatim record) -> wait -> run.py -> seal. Stops on any refusal (STOP_ALL rules live in d1_diag.py).
# Resume (v2, orchestration only; prepare / approval / run code stays the exec tree): a stage is DONE only when its run
# root carries SEAL.json. A run root that holds nothing but the empty env.sh scaffold (tmp/, cache/) never opened a
# ledger (no model load, no call, 0 GPU s): its console log is kept as <root>.attemptN.console.log and the SAME prepared
# manifest + unconsumed approval run again. A run root with any other file but no seal -> stop (manual audit).
set -u
export PYTHONDONTWRITEBYTECODE=1
B=/opt/tokkio-data0/naa/20261207/nac_v1/b; EX=${D1_EXEC:?set D1_EXEC to the clean exec worktree}
PY=/opt/tokkio-data0/tokkio_envs/paper1-judges-py312/bin/python; G=$B/gpu; D=$B/d1; PLAN=$D/PLAN
CLI=$EX/project/scripts/need_aware/adaptive_v1/b; REC=${D1_RECORD:?}; Q=${D1_QUOTE:?}
GPU_UUID=GPU-ba5f65be-ecfa-7fda-b239-af9efd468db4; MAXW=43200; WAITF=$D/GPU_WAIT_SECONDS; LOG=$D/D1_QUEUE.log
st(){ echo "$(date -u +%FT%TZ) $*" >> $LOG; }
gpu_free(){ local f o; f=$(nvidia-smi --id=$GPU_UUID --query-gpu=memory.free --format=csv,noheader,nounits | tr -d ' ')
  o=$(nvidia-smi --query-compute-apps=gpu_uuid,pid --format=csv,noheader,nounits | grep -c "^$GPU_UUID")
  [ "${f:-0}" -ge 40960 ] && [ "$o" -eq 0 ]; }
wait_gpu(){ local w; w=$(cat $WAITF 2>/dev/null || echo 0)
  until gpu_free; do [ $w -ge $MAXW ] && return 1; sleep 60; w=$((w+60)); echo $w > $WAITF; done; return 0; }
st "d1 queue start exec=$(git -C $EX rev-parse HEAD) dirty_lines=$(git -C $EX status --porcelain --untracked-files=all | wc -l) waited_s=$(cat $WAITF 2>/dev/null || echo 0)"
k=0; while [ -f $B/runs/d1-s$k/SEAL.json ]; do k=$((k+1)); done
scaffold_only(){ [ -z "$(find $1 -mindepth 1 -not -path "$1/stage" -not -path "$1/stage/tmp" -not -path "$1/stage/cache" -print -quit)" ]; }
while [ $k -le 7 ]; do
  PREV=""; for ((i=0;i<k;i++)); do PREV="$PREV $B/runs/d1-s$i/stage"; done
  M=$D/stage$k; R=$B/runs/d1-s$k; O=$R/stage; AP=$B/authorization/D1_S${k}_APPROVAL.json
  if [ -e $R ]; then
    scaffold_only $R || { st "s$k: run root has files but no SEAL -> stop (manual audit; never rerun)"; break; }
    n=1; while [ -e $R.attempt$n.console.log ]; do n=$((n+1)); done
    [ -f $R.console.log ] && mv $R.console.log $R.attempt$n.console.log
    st "s$k: run root is an unopened scaffold (no ledger, no call) -> resume; attempt log kept as $(basename $R).attempt$n.console.log"
  fi
  wait_gpu || { st "s$k: A6000 not free within the 12 h cumulative wait -> stop (nothing run)"; break; }
  if [ ! -e $M ]; then
    ( cd $CLI && CUDA_VISIBLE_DEVICES= HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 $PY d1_diag.py stage --plan $PLAN --out $M --prev $PREV ) > $M.prep.log 2>&1
    rc=$?; st "s$k prepare rc=$rc $(tail -c 300 $M.prep.log | tr '\n' ' ')"; [ $rc = 0 ] || break
  fi
  if python3 -c "import json,sys;d=json.load(open('$M/STAGE.json'));sys.exit(0 if d.get('pending') else 1)"; then :; else
    E=$M.empty-$(date +%s); mv $M $E; st "s$k nothing pending -> queue end (task states kept in $E/STAGE.json)"; break; fi
  if [ ! -e $AP ]; then
    ( cd $EX && $PY $CLI/d1_approval.py $REC "$Q" $M $k $EX ) >> $LOG 2>&1 || { st "s$k approval refused"; break; }
  fi
  wait_gpu || { st "s$k: A6000 not free within the 12 h cumulative wait -> stop (approval kept, not run)"; break; }
  ( mkdir -p $R && cd $EX/project && source $G/env.sh $O mk && cd $CLI && taskset -c 0-7 $PY run.py --manifest $M --out $O --approval $AP ) > $R.console.log 2>&1
  st "s$k run rc=$?"
  [ -f $O/stage_outputs.private.jsonl ] || { st "s$k: no stage outputs -> stop"; break; }
  $PY $G/seal_batch.py $R >> $LOG 2>&1; st "s$k seal rc=$?"
  k=$((k+1))
done
st "d1 queue end"
