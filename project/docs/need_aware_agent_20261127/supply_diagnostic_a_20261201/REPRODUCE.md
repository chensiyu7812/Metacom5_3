# CPU 复算与交接

本次只准备固定模型输入和评价；没有新模型回复。以下使用 A 的工作树和本机合法材料。`CUDA_VISIBLE_DEVICES=''`，只加载 tokenizer 和 CPU BGE，不加载 Generator 权重。

## 实际生成命令

```bash
cd /opt/tokkio-data0/tokkio_projects/Metacom5_3-naa-writer-pilot-a
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=project/src CUDA_VISIBLE_DEVICES='' HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  /opt/tokkio-data0/tokkio_envs/paper1-judges-py312/bin/python \
  project/scripts/need_aware/prepare_supply_diagnostic_a.py \
  --out /opt/tokkio-data0/naa/20261201/a_supply_diagnostic/material_v2 \
  --public project/docs/need_aware_agent_20261127/supply_diagnostic_a_20261201
```

已执行、退出0；冻结 SHA 为 `7f907169c646d5b85719e7b21f7eeb81731792809d8f35520de6a392b2960c37`。现有目录拒绝覆盖。需要重新推导时必须换新临时目录，不能覆盖冻结材料。BGE CPU时长会变化，故再次生成的统计/总冻结 SHA 不必相同；模型消息、tokens、来源和物理输入身份应完全相同。当前无需再次生成。

## 只读实际材料检查

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=project/src CUDA_VISIBLE_DEVICES='' HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  /opt/tokkio-data0/tokkio_envs/paper1-judges-py312/bin/python \
  project/scripts/need_aware/verify_supply_diagnostic_a.py \
  --material /opt/tokkio-data0/naa/20261201/a_supply_diagnostic/material_v2
```

已执行、退出0；输出即 `VALIDATION.json`。检查材料/source/code hash、合法 role/cutoff、真正的0/2/4消息前序、旧回复与评分、同一 system/recent/query/RS、13份 native input 和原 decode。不会启动推理。

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=project/src CUDA_VISIBLE_DEVICES='' \
  /opt/tokkio-data0/tokkio_envs/naa-cpu-py311/bin/python -m pytest -q \
  project/tests/test_need_aware_supply_diagnostic.py -p no:cacheprovider
```

已执行、7项通过。测试检查误改公共提示、前序回复、RS、残留gap、跨链/未来前序及可变列表问题会被拒绝；它们不是模型结果或质量测试。

首版 `material_v1` 的独立 prefix 检查失败。保留它供复算，并用最终检查程序确认拒绝原因为 `future or missing prehistory`；不可运行。其13份请求与修正版逐对象完全相同，差异仅在导出前序元数据及新增统计hash。修正版 runtime 的 `correct_answer`、`incorrect_answers`、`gold`、`persona`、`hidden_persona`、`who`、`rating`、`contract`、`reference_answer`、`semantic_success` 字段扫描为0。详情见 `PREPARATION_CHECK.json` 和 `FAILED_PREPARATION_V1.json`。

## GitHub 公开统计零依赖复算

```bash
python - <<'PY'
import json
from pathlib import Path
from collections import Counter
p=Path('project/docs/need_aware_agent_20261127/supply_diagnostic_a_20261201')
rows=json.loads((p/'REQUEST_INDEX.json').read_text())
summary=json.loads((p/'SUMMARY.json').read_text())
assert len(rows)==13 and len({r['model_input_sha256'] for r in rows})==13
assert Counter(r['arm'] for r in rows)=={'context_only':6,'fixed_B1':6,'direct_source_reference':1}
assert sum(r['input_tokens'] for r in rows)==36562
assert sum(r['input_tokens'] for r in rows if not r['diagnostic_only'])==35951
assert max(r['input_tokens'] for r in rows)==9297
assert sum(r['rs_supplied'] for r in summary['positions'])==1
assert len(summary['positions'])==6
assert sum(r['source_u0_delivered'] for r in summary['positions'])==2
print('13 prepared inputs; 18 main positions plus 1 separate diagnostic; no new outputs')
PY
```

公开 hash 可核对材料身份；完整源文和 native token 验证需要本机私有运行材料。未来评分继续调用未修改的 `metacom_pm.need_aware.evaluation.system_v2.validate_rating`，新回复先核对 B 唯一封存身份后再送审。执行 HEAD/manifest/资源预算由 B 接续同一申请，不从 A 材料 hash 推导虚构执行状态。
