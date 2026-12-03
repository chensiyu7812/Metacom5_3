#!/bin/bash
# Decision-7 B: independent CPU-side environments for the semantic supervision runtime. Code/dependency installs only:
# NO model weights are downloaded here (weights wait for the researcher's staged approval). Never touches existing envs.
set -u
S=/opt/tokkio-data0/naa/20261202/resource_learning_20261202/agent_b/semver; L=$S/logs/BUILD_ENVS.log
UV=/home/tokkio/miniconda3/bin/uv
export UV_CACHE_DIR=$S/cache/uv UV_PYTHON_INSTALL_DIR=$S/cache/uv-python TMPDIR=$S/tmp PIP_CACHE_DIR=$S/cache/pip XDG_CACHE_HOME=$S/cache/xdg
export PYTHONDONTWRITEBYTECODE=1 CUDA_VISIBLE_DEVICES="" UV_NO_PROGRESS=1
st(){ echo "$(date -u +%FT%TZ) $*" >> $L; }
MC=/opt/tokkio-data0/tokkio_envs/naa-semver-minicheck-py312; RC=/opt/tokkio-data0/tokkio_envs/naa-semver-refchecker-py311
st "build start"
# --- llama.cpp official prebuilt CUDA 12.8 binary, pinned release + sha256 from the GitHub release API
LV=b12900; LT=llama-$LV-bin-ubuntu-cuda-12.8-x64.tar.gz; LS=bf5c5e758a8e9ec9c492951c4e06243ce4346627dc485a4a7a735c468a8e017e
mkdir -p $S/runtime/llama.cpp-$LV/dl && cd $S/runtime/llama.cpp-$LV/dl && \
  curl -sSL -o $LT https://github.com/ggml-org/llama.cpp/releases/download/$LV/$LT && echo "$LS  $LT" | sha256sum -c - >> $L 2>&1 && \
  mkdir -p ../bin && tar xzf $LT -C ../bin && st "llama.cpp $LV unpacked rc=$?" || st "llama.cpp download/verify FAILED"
# --- MiniCheck official code, frozen copy of upstream HEAD b58b9fa (same commit as the earlier local clone)
SRC=/opt/tokkio-data0/tokkio_runs/pmrl1-j-gsws-claude-20261127/external/MiniCheck
git clone -q --no-hardlinks $SRC $S/runtime/MiniCheck-b58b9fa && git -C $S/runtime/MiniCheck-b58b9fa checkout -q b58b9fa69acbd1015ec970fa65dd752413a053d2 && \
  st "minicheck clone HEAD=$(git -C $S/runtime/MiniCheck-b58b9fa rev-parse HEAD) dirty=$(git -C $S/runtime/MiniCheck-b58b9fa status --porcelain | wc -l)"
mkdir -p $S/runtime/nltk_data/tokenizers && cp -r /home/tokkio/nltk_data/tokenizers/punkt /home/tokkio/nltk_data/tokenizers/punkt_tab $S/runtime/nltk_data/tokenizers/ && st "nltk punkt copied"
# --- MiniCheck env: the vLLM 0.10.1 stack already proven on this machine (paper1-mistral-vllm-py312), new venv
$UV venv -q --python 3.12 $MC >> $L 2>&1 && \
$UV pip install -q --python $MC/bin/python --index-strategy unsafe-best-match --extra-index-url https://download.pytorch.org/whl/cu128 \
  "vllm==0.10.1" "torch==2.7.1+cu128" "transformers==4.55.4" "tokenizers==0.21.4" "xformers==0.0.31" "triton==3.3.1" "numpy==2.2.6" \
  "sentencepiece==0.2.2" "einops==0.8.2" nltk datasets pandas "openai==1.109.1" >> $L 2>&1; st "minicheck env deps rc=$?"
$UV pip install -q --python $MC/bin/python --no-deps $S/runtime/MiniCheck-b58b9fa >> $L 2>&1; st "minicheck pkg rc=$?"
# --- RefChecker env: official PyPI 0.2.17 (sdist sha256 ec4b1293..., wheel 0f608690...), CPU torch (extractor runs against the local teacher)
$UV venv -q --python 3.11 $RC >> $L 2>&1 && \
$UV pip install -q --python $RC/bin/python --index-strategy unsafe-best-match --extra-index-url https://download.pytorch.org/whl/cpu \
  "refchecker==0.2.17" "torch==2.5.1+cpu" >> $L 2>&1; st "refchecker env rc=$?"
# --- CPU-only import checks (no GPU, no weights) + lock files
NLTK_DATA=$S/runtime/nltk_data $MC/bin/python -B -c "
import importlib.metadata as m, nltk
from minicheck.minicheck import MiniCheck
from minicheck.inference import LLMCheck
print({p: m.version(p) for p in ['vllm','torch','transformers','minicheck','nltk']}); print(nltk.sent_tokenize('One. Two!'))" >> $L 2>&1; st "minicheck import check rc=$?"
$RC/bin/python -B -c "
import importlib.metadata as m
from refchecker import LLMExtractor
from refchecker.base import RCText
print({p: m.version(p) for p in ['refchecker','litellm','torch','transformers','spacy']})
print(RCText('I remember you love hiking. How was the trail last week?').get_indexed_response(condense_newlines=True))" >> $L 2>&1; st "refchecker import check rc=$?"
$UV pip freeze --python $MC/bin/python > $S/envs/minicheck.lock.txt; $UV pip freeze --python $RC/bin/python > $S/envs/refchecker.lock.txt
sha256sum $S/envs/*.lock.txt >> $L; st "build end"; touch $S/envs/BUILD_DONE
