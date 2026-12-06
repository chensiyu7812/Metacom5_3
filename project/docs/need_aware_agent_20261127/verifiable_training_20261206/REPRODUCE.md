# 复核与交接

本轮原始核验流程 CPU 墙钟 11.875 秒，不含获取公开数据、安装依赖与事后文档检查；模型调用、训练、GPU 均为 0。
τ-bench 实际执行参考动作 47 次及遗漏末动作诊断 23 次，共 70 次原工具调用；没有 LLM user。
私有 `results/SUMMARY_PUBLIC.json` 为原运行输出，公开汇总另增加解释字段，未改原计数。

## 无私有材料的代码检查

从仓库根目录运行：

```bash
PYTHONPATH=project/src python -m pytest project/tests/test_need_aware_verifiable_training.py -q -o addopts=
python -m compileall -q project/src/metacom_pm/need_aware/data/verifiable_training.py project/scripts/need_aware/prepare_verifiable_training.py
```

本地新增 6 个边界测试通过。尝试完整 NAA 测试时，数据核验专用环境没有 torch，产生 3 个收集错误；没有删除测试、改 skip 或修改 CI。远端既有 CPU CI 的结果另行核验，不把这次本地收集失败写成全套通过。

实际数据核验使用 Python 3.13.2；关键依赖固定为 pyarrow 23.0.1、nltk 3.9.2、langdetect 1.0.9、absl-py 2.3.1、immutabledict 4.2.2，项目测试为 pytest 8.4.2／pydantic 2.14.4。完整环境记录在私有 manifest。
没有下载模型或 NLTK 语料；入选四种验证器不需要 NLTK corpus。

## IF 子集独立复建

在单独的数据复核目录，从 [配置](CONFIG_PUBLIC.json) 的固定 revision 获得 train parquet 和 `open_instruct/IFEvalG` 三个源码文件。
必须校验配置中的 SHA256；下载操作属于未来复核者自己的操作，本准备脚本不会联网。
`IFBench_test` 和 `IFBench_multi-turn` 不能代替 IF-RLVR train。

```python
# PYTHONPATH contains project/src and the pinned upstream root.
import pyarrow.parquet as pq
from open_instruct.IFEvalG.instructions_registry import INSTRUCTION_DICT
from metacom_pm.need_aware.data.verifiable_training import build_if_subset

rows = pq.read_table("IF_multi_constraints_upto5.train.parquet").to_pylist()
selected, diagnostics, summary = build_if_subset(rows, INSTRUCTION_DICT, per_id=32)
assert summary["selected_rows"] == 128
# Compare source_row, instruction_id and target SHA256 with CANDIDATE_INDEX_PUBLIC.jsonl.
```

这里只复建既定数据和确定性检查，不调用模型。每个原生任务的 `messages` 和确定性 `target` 可直接形成普通 SFT 训练记录；结果反馈使用同一任务的原 kwargs 和显式验证器。
保留原官方 boolean 与本地大小写敏感 boolean 两列，不把本地规则标为官方分数。

## 有合法本地资产时复核整批

`prepare_verifiable_training.py --help` 列出全部显式路径参数；没有默认测试路径、自动扫描、数据下载或模型加载。
运行时提供：公开固定 upstream 根目录，PersonaMem 原 train 根目录、已封存候选和 splits，原已批准 MemCalib fit32，以及一个不存在的新输出目录。
它不会修改旧目录。公开汇总已有实际输出，本轮**无需再次运行**；未来复核也不得将新目录覆盖旧封存。

私有 runtime 和 supervision 必须分开使用：

| 文件 | 使用边界 |
|---|---|
| `IF_RUNTIME.private.jsonl` | 仅原训练 messages |
| `IF_SUPERVISION.private.jsonl` | 原生操作目标、kwargs、来源；用于监督／核验，不注入输入 |
| `PM_RUNTIME.private.jsonl` | 完整可见历史、当前问题、四个选项、现成短答案协议；无隐藏 persona |
| `PM_SUPERVISION.private.jsonl` | 原选择标签、家族和类别；只认证 MCQ |
| `MEMCALIB_NATIVE_LABELS.private.jsonl` | 原 fit32 标签及 rubric；不作为自然回复自动评分器 |
| `TAU_SELECTED_BEFORE_REPLAY`／`TAU_ACTUAL_REPLAY` | 既有 train 动作的诊断材料；没有完整确认交互，不准直接升格为 SFT 轨迹 |

数据集和代码的完整本地路径、SHA256、用途与所属封存见 [artifact manifest](ARTIFACT_MANIFEST_PUBLIC.json)；这些路径不是 GitHub 下载链接。
公开仓库不包含原始对话、完整目标、工具观测或未经批准公开的实验数据。

下一阶段学习方法、模型和预算尚未确定。此次候选交付不授权启动 SFT、RL、GPU、M1/G2 或打开任何正式评价。
