#!/bin/bash
# Stage 1 (decision-7 supplementary authorization): regression-50 then calibration-60, each: T1 (E,P,J,JM) -> M1 -> merge -> T2 (R,RV) -> M2 -> merge.
# Sequential on the A6000; every GPU step is guarded and refused without the stage-1 approval; any failure stops the queue.
set -u
S=/opt/tokkio-data0/naa/20261202/resource_learning_20261202/agent_b/semver; W=/opt/tokkio-data0/tokkio_projects/Metacom5_3-naa-rl-b/project
PY=/opt/tokkio-data0/tokkio_envs/naa-semver-refchecker-py311/bin/python; R="$PY -B scripts/need_aware/semver_run.py"; AP=$S/authorization/STAGE1_GPU_APPROVAL.json
ST=$S/stages/stage1; L=$ST/QUEUE.log; mkdir -p $ST; export PYTHONDONTWRITEBYTECODE=1
st(){ echo "$(date -u +%FT%TZ) $*" >> $L; }
run(){ local name=$1; shift; st "$name start"; ( cd $W && taskset -c 0-7 "$@" ) > $ST/$name.console.log 2>&1; local rc=$?; st "$name rc=$rc"; [ $rc -eq 0 ] || { st "STOP at $name"; exit 1; }; }
batch(){ local b=$1 cap1=$2 capm=$3 cap2=$4 capm2=$5; local SC=$S/scopes/$b.jsonl; local T1=$ST/${b}_t1 T2=$ST/${b}_t2 M1=$ST/${b}_m1 M2=$ST/${b}_m2
  run ${b}_t1 $R teacher --engine vllm --stage 1 --scope $SC --approval $AP --out $T1 --kinds E,P,J,JM --j-thinking off --np 24 --phase-cap-s $cap1
  run ${b}_m1 $R minicheck --stage 1 --scope $SC --approval $AP --out $M1 --group $T1/E.jsonl,$T1/P.jsonl,$T1/J.jsonl,$T1/JM.jsonl --phase-cap-s $capm
  run ${b}_merge1 $R merge --scope $SC --e-in $T1/E.jsonl --p-in $T1/P.jsonl --j-in $T1/J.jsonl --jm-in $T1/JM.jsonl --m-in $M1/M.jsonl --out $ST/${b}_merge1.jsonl --repair-ids-out $ST/${b}_repair_ids.txt
  if [ ! -s $ST/${b}_repair_ids.txt ]; then st "$b no repair candidates"; return; fi
  run ${b}_t2 $R teacher --engine vllm --stage 1 --scope $SC --approval $AP --out $T2 --kinds R,RV --j-thinking off --np 24 --repair-ids $ST/${b}_repair_ids.txt --e-in $T1/E.jsonl --p-in $T1/P.jsonl --j-in $T1/J.jsonl --jm-in $T1/JM.jsonl --phase-cap-s $cap2
  [ -s $T2/targets_rv.jsonl ] || { st "$b no revised targets"; return; }
  run ${b}_m2 $R minicheck --stage 1 --scope $SC --approval $AP --out $M2 --targets $T2/targets_rv.jsonl --group $T2/E_rv.jsonl,$T2/P_rv.jsonl,$T2/J_rv.jsonl,$T2/JM_rv.jsonl --phase-cap-s $capm2
  run ${b}_merge2 $R merge --scope $SC --targets $T2/targets_rv.jsonl --e-in $T2/E_rv.jsonl --p-in $T2/P_rv.jsonl --j-in $T2/J_rv.jsonl --jm-in $T2/JM_rv.jsonl --m-in $M2/M.jsonl --r-in $T2/R.jsonl --out $ST/${b}_merge2.jsonl
}
st "stage1 queue start"
batch regression 1300 400 1500 350
batch calibration 2000 500 2200 450
st "stage1 queue end"; touch $ST/STAGE1_DONE
