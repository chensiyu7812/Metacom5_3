#!/bin/bash
# Official llama.cpp prebuilt b12900 needs GLIBC 2.38 (host: Ubuntu 22.04, glibc 2.35) -> build the SAME tag from source.
# CUDA 12.8, sm_86 only (A6000/A4500). Code only; no weights; no GPU use during the build.
set -u
S=/opt/tokkio-data0/naa/20261202/resource_learning_20261202/agent_b/semver; L=$S/logs/BUILD_LLAMACPP.log
TAG=b12900; COMMIT=441d0459869d534e94919e61c2193b4b7e8ef4a4; D=$S/runtime/llama.cpp-$TAG/src
export TMPDIR=$S/tmp CUDA_VISIBLE_DEVICES="" PATH=/usr/local/cuda-12.8/bin:/home/tokkio/.local/bin:$PATH CUDACXX=/usr/local/cuda-12.8/bin/nvcc
st(){ echo "$(date -u +%FT%TZ) $*" >> $L; }
st "start"
[ -d $D ] || git clone -q --depth 1 --branch $TAG https://github.com/ggml-org/llama.cpp.git $D >> $L 2>&1
H=$(git -C $D rev-parse HEAD); st "source HEAD=$H expected=$COMMIT"; [ "$H" = "$COMMIT" ] || { st "COMMIT MISMATCH -> stop"; exit 1; }
cmake -S $D -B $D/build -G Ninja -DCMAKE_BUILD_TYPE=Release -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=86 -DGGML_NATIVE=ON \
  -DLLAMA_CURL=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF -DBUILD_SHARED_LIBS=OFF >> $L 2>&1; st "configure rc=$?"
ninja -C $D/build -j 8 llama-server llama-bench >> $L 2>&1; st "build rc=$?"
ls -la $D/build/bin >> $L 2>&1; ldd $D/build/bin/llama-server | grep -E 'cuda|cublas|not found' >> $L 2>&1
$D/build/bin/llama-server --version >> $L 2>&1; st "version rc=$?"
sha256sum $D/build/bin/llama-server $D/build/bin/llama-bench >> $L 2>&1; st "end"; touch $S/envs/LLAMACPP_DONE
