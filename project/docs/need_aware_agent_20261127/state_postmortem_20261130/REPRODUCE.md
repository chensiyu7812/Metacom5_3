# 本次事后诊断的复算与证据边界

执行结果基线 `f2f314000e2bae72673526213d47582a48b82406`；被诊断的实际执行 HEAD `b02ed65476a9734be7498ffb76e3c8ca254914f8`。本目录是新增的事后开发分析，不是新模型结果。原评分直接引用，不再次评判回复。语义标签来自 Codex / OpenAI assistant 的单次 AI 辅助审查，不能通过运行统计脚本变为独立人评。

## 1. 公开统计复算

在仓库根目录运行。仅需要 Python 3.11+、仓库 CPU 依赖；无需模型权重、GPU、API 或正式集。本机已有环境如下：

```bash
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$PWD/project/src"
export CUDA_VISIBLE_DEVICES=''
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
/opt/tokkio-data0/tokkio_envs/naa-cpu-py311/bin/python \
  project/scripts/need_aware/summarize_state_postmortem.py verify \
  --out project/docs/need_aware_agent_20261127/state_postmortem_20261130
/opt/tokkio-data0/tokkio_envs/naa-cpu-py311/bin/python -m pytest -q \
  project/tests/test_need_aware_postmortem.py
```

实际结果：公开汇总与证据身份一致，7 项测试通过。测试只保护不补事实、不续写截断 JSON、不串接反事实前态、精确引用文本不被改写等诊断边界，不是模型能力测试。

`verify` 从本目录逐条公开材料重新聚合，并与 `SUMMARY.json` 比较；质量、原逐臂部署成本及长度分析复用父提交 `state_scientific_results_20261130/RESULTS.json`。320 条调用按原独立请求身份复算真实重试为 0。原始封存 `cost.json` 的 retries=116 不修改。

## 2. 产物与计数口径

| 文件 | 单位及用途 |
|---|---|
| WRITERS88.jsonl | 88 次原始前态/实际输入/原输出 hash、实际首拒绝、进一步语义标签、空操作/更新必要性与成本 |
| PROPOSALS395.jsonl | 原输出中完整辨认的 395 个操作；标签可重叠，来源文本一致不等于可用用户事实 |
| ORPHAN_ENTRIES4.jsonl、FRAGMENTS27.jsonl | 4 个完整内层 entry、27 个无效或不完整片段；重叠 2 个，不补写、不算成功操作 |
| COUNTERFACTUAL88.jsonl | 五种 CPU 宿主诊断情景；逐次使用该次原始前态，不串接诊断状态 |
| REPRESENTATION88.jsonl、REPRESENTATION395.jsonl | 精确 text→quote 字段别名的整包/孤立操作诊断，不改变引用 bytes |
| SOURCE_POINTS21.jsonl | 原 21 个来源点及完整提议链接；同来源链接不是语义命题保留判定 |
| CHAINS144.jsonl | 全部 144 个决策/回复的既有评分身份、实际输入 hash、来源送达、责任链与同题对照身份 |
| CALLS320.jsonl | 去原始文本的封存调用元数据、token、计时与请求身份 |
| ISSUES.json | 19 项证据、版本、位置、影响范围、证据强度、RQ影响、建议和优先级 |
| SUMMARY.json、EVIDENCE.json | 聚合、来源身份与私有本机证据路径；不公开原始文本 |

Wxx 是原 Writer 输出文件中从 0 开始的顺序；Oxx 是该输出中完整可辨认操作的顺序，不是批准后的状态身份。Txx 是原材料任务 index。提议链接来自实际引用原文，不把被拒绝提议充作运行时可见状态。`host_isolated_counterfactual` 是只有该操作的诊断，不验证同一输出内多个操作的生命周期相容性。

## 3. 本机原始证据及独立重放

原始资产全部只读：

- 运行：`/opt/tokkio-data0/naa/20261129/agent_b/state_joint_final_v1/runs/state-joint-final-1`
- 原材料：`/opt/tokkio-data0/naa/20261129/a_state/material_v4`
- 最终既有评分：`/opt/tokkio-data0/naa/20261129/a_state/scientific_review_final_v1`
- 本轮新增私有诊断：`/opt/tokkio-data0/naa/20261129/a_state/postmortem_v1`

`EVIDENCE.json` 记录逐文件 SHA；私有 `writers88.dossier.private.jsonl` 包含每次实际输入、原输出、原前态、交付来源及片段。`actual_inputs144.private.jsonl` 包含实际控制/Generator 输入，116 个新位置逐字段对封存，28 个旧位置重建后与原 messages hash 一致。`manual_annotations.py` 是本次逐项阅读后的人工式 AI 标签输入，其 SHA 固定；运行它只是复用已记录判断，不构成新审查。原始文本、逐项私人理由不得上传 GitHub。

本轮实际执行过 `diagnose_state_postmortem.py prepare`、`counterfactual`；执行精确字段别名诊断时使用了私有 `run_representation_extension.py`，随后将同一实现整理为仓库 `diagnose_state_representation.py`。实际执行 `attribute_state_postmortem.py inputs`、`semantic`、`attribute`，最后 `summarize_state_postmortem.py build`。默认路径已有成果，不应再次直接写入。以下重放程序改用新临时目录，保留原始实验和本次诊断。

原生 tokenizer 的本机 CPU 环境是 `paper1-judges-py312`。代码只加载 tokenizer，不加载模型权重、不调用推理；保持离线及空 CUDA。以下命令可完整重放，需要本机受保护原始文件及既有语义标签：

```bash
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$PWD/project/src:$PWD/project/scripts/need_aware"
export CUDA_VISIBLE_DEVICES=''
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
/opt/tokkio-data0/tokkio_envs/paper1-judges-py312/bin/python - <<'PY'
import json, os, shutil, tempfile
from pathlib import Path
from metacom_pm.need_aware.data.personamem import sha_file
import diagnose_state_postmortem as d

os.umask(0o077)
published = Path('project/docs/need_aware_agent_20261127/state_postmortem_20261130')
evidence = json.loads((published / 'EVIDENCE.json').read_text())
for item in evidence['private']:
    assert sha_file(Path(item['path'])) == item['sha256'], item['path']
original_diagnosis = d.OUT
replay = Path(tempfile.mkdtemp(prefix='naa-postmortem-replay-'))
d.OUT = replay / 'private'
d.prepare()
shutil.copyfile(original_diagnosis / 'manual_annotations.py', d.OUT / 'manual_annotations.py')
d.counterfactual()

# Import after setting OUT: these modules capture the diagnostic destination.
import diagnose_state_representation as representation
representation.main()
import attribute_state_postmortem as attribution
attribution.inputs()
attribution.semantic()
attribution.attribute()
import summarize_state_postmortem as summary
summary.build(replay / 'public')
assert summary.aggregate(replay / 'public') == json.loads((published / 'SUMMARY.json').read_text())
for name in ('WRITERS88.jsonl', 'PROPOSALS395.jsonl', 'CHAINS144.jsonl',
             'COUNTERFACTUAL88.jsonl', 'REPRESENTATION88.jsonl',
             'REPRESENTATION395.jsonl', 'SOURCE_POINTS21.jsonl', 'CALLS320.jsonl'):
    read = lambda path: [json.loads(line) for line in path.read_text().splitlines()]
    assert read(replay / 'public' / name) == read(published / name), name
print('Replayed existing outputs only:', replay)
PY
```

完整重放的 `EVIDENCE.json` 私有输出路径将不同；不把临时路径差异当实验身份变化。公开聚合相等检验按 JSON 内容，不依赖 dict 序列化顺序。输出目录包含私人数据，权限为仅本用户可访问，不应推送。

原始账本 hash 链由 build 中 `verify_ledger()` 重新计算，本次为 1271 个事件。原冻结 decoder 的 88 次重放与 88 个真实快照逐项相等；CPU情景仅修改候选字符串，未覆盖任何快照。

## 4. 图表与原执行代码对照

图表来自公开 SUMMARY，不调用模型。本轮实际使用现有 matplotlib 3.10.7 环境：

```bash
/opt/tokkio-data0/naa/20261129/a_state/scientific_review_final_v1/plot_env/bin/python \
  project/scripts/need_aware/plot_state_postmortem.py \
  project/docs/need_aware_agent_20261127/state_postmortem_20261130
git diff b02ed65476a9734be7498ffb76e3c8ca254914f8 -- \
  project/src/metacom_pm/need_aware/data/semantic_state_ops.py \
  project/src/metacom_pm/need_aware/data/valid_state.py \
  project/src/metacom_pm/need_aware/data/state_failure.py \
  project/src/metacom_pm/need_aware/agent/companion.py \
  project/src/metacom_pm/need_aware/agent/system_run.py
```

本轮对照结果为空差异。诊断脚本与报告属于新增文件；没有将任何候选协议、提示或生命周期建议写入运行模块。独立人评、修复后真实模型收益和正式评价均未执行。
