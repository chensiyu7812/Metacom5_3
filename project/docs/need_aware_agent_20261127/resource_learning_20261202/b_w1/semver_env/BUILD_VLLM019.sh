#!/bin/bash
# Decision-7 supplementary authorization: independent vLLM 0.19.1 env cloned from the package set of paper1-qwen35-vllm-py312
# (179 exact pins); the source env is only read (freeze), never modified.
set -u
S=/opt/tokkio-data0/naa/20261202/resource_learning_20261202/agent_b/semver; L=$S/logs/BUILD_VLLM019.log; UV=/home/tokkio/miniconda3/bin/uv
export UV_CACHE_DIR=$S/cache/uv UV_PYTHON_INSTALL_DIR=$S/cache/uv-python TMPDIR=$S/tmp PYTHONDONTWRITEBYTECODE=1 CUDA_VISIBLE_DEVICES="" UV_NO_PROGRESS=1
V=/opt/tokkio-data0/tokkio_envs/naa-semver-vllm019-py312
echo "$(date -u +%FT%TZ) start" >> $L
$UV venv -q --python 3.12 $V >> $L 2>&1 && $UV pip install -q --python $V/bin/python -r $S/envs/vllm019.source.freeze.txt >> $L 2>&1; echo "$(date -u +%FT%TZ) install rc=$?" >> $L
$V/bin/python -B -c "import importlib.metadata as m; print({p: m.version(p) for p in ['vllm','torch','transformers','xgrammar','llguidance']})" >> $L 2>&1
$UV pip freeze --python $V/bin/python > $S/envs/vllm019.lock.txt; diff <(sort $S/envs/vllm019.source.freeze.txt) <(sort $S/envs/vllm019.lock.txt) >> $L 2>&1 && echo "lock identical to source freeze" >> $L
echo "$(date -u +%FT%TZ) end" >> $L; touch $S/envs/VLLM019_DONE
