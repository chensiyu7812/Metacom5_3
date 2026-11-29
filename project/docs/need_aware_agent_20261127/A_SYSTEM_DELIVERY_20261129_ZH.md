# A：完整 Agent 数据、评分与最后一次监督修复

依据 b4b2fd15，基线包含 a0242b85；新分支 `work/naa-system-a-20261129`。NAA 名称、三个 RQ 和完整文本陪伴 Agent 目标不变。本轮完成 CPU 代码和实际材料，**未启动新 GPU、训练、付费 API，也未开启正式答案**。旧 WP2/WP3/W4-0、训练材料和 819 项审计证据保持原样。

## 实际交付与身份

本机根目录 `/opt/tokkio-data0/naa/20261129/a_system`。私有原文、回复、逐题标注和身份只保留本机；GitHub 只提交代码、测试及聚合结果 [A_SYSTEM_CPU_RESULTS_20261129.json](A_SYSTEM_CPU_RESULTS_20261129.json)。

- 当前系统合同：`system_release/`，FREEZE SHA `be9bdfae4e647cb2b21be2228812d43a515d09f1770e5335559d967035f73c6a`。`system_v2`、`system_v2r1`、`system_final` 是保留的未执行 CPU 草案，不是当前运行输入。
- 当前评价规则：`naa-system-evaluation-v2.1`，canonical POLICY SHA `be3baf2ae64c1a98fc545ce831d8f937aeffa4e424fd3662e21b39fc1ec61d9b`。在任何新真实输出前冻结。
- 最后一次监督修复：`supervision_repair/release/`，FREEZE SHA `fd8c5898f379f050c44738cb0155f0551d23f0d314a7da66fb148f7122bf408b`。4,000 行来源审计、实际 B1、82 个训练输入、原回复和可信相对负例均有实际文件。
- `SYSTEM_CPU_RECEIPT.json`、`ISOLATION_EQUIVALENCE.json`、测试日志、固定 8 条复核回执及 `handoff/A_SYSTEM_*.json` 是本轮交接证据。

## F3：真实数据隔离与等价性

`data/runtime_isolation.py` 导出 `naa-legal-history-v2`；仅保留合法 user/assistant 原文。每条保留原 message_index、文本 SHA、owner、cutoff；不压缩原编号。隐藏 system/persona、gold、who 不进入新 runtime。原来源 SHA 和新旧任务映射单独封存。新文件和新任务/store 身份明确改变，不冒充旧身份。

| 新隔离材料 | 任务 | history 文件 | 合法消息 | 排除的 system 消息 |
|---|---:|---:|---:|---:|
| development | 240 MCQ + 60 开放 | 300 | 69,261 | 300 |
| training | 4,000 | 177 | 40,494 | 177 |
| WP3 | 140 | 140 | 32,378 | 140 |
| W4-0 | 272 | 14 | 3,225 | 14 |

各行是独立导出包，不能相加解释为独立 owner 总数。所有包的合法 EvidenceRecord、当前请求及选项排列逐项相等。

`check_isolation_equivalence.py` 使用旧冻结选中单元，在新合法历史上重新渲染：WP2 1,788 个可执行 payload、WP3 1,377 个、W4-0 1,360 个，以及训练侧 4,000 条实际 B1 供给，messages 完全一致。原结构性缺失 132/23 保持。**没有重排检索、重跑模型或重评旧结果**。这证明过滤没有改变已合法供给的内容，不证明旧执行进程未读取评价目录。OS 白名单隔离仍由 B 的运行器落实。

## 84 合同与真实评分接线

实际来源：PM60 为 60 owner、13,780 条合法历史消息；J06 为 6 owner、288 条完整合法历史消息、24 个已暴露构造开发任务，原 memory_only/RS_only/both/neither 各 6。`j06_isolation.py` 从历史 registry 严格 AsOf 全池导出，逐项检查原 session、rank、registry turn、original turn、角色和原文 SHA；不按参考句供给。原 current-session prefix 只保留可用性元数据，不把其中自然对话拼成构造题的近期上下文。

PM 四臂 240 终局；J06 六臂 144；4 个三轮 episode 两臂 24，共 **408 终局 +96 控制 =504 逻辑位置**。所有 84 题和 episode 具有同一条合法 RS procedure 目录，实际适用性仍由当前可见请求及权限决定，不用任务标签路由。

与 B 当前实际实现对齐，采用其已构造的四个脚本：新记录/灰狗 Pico、明确影视偏好更新、姐姐攀岩与用户惧高、拒绝建议后需要倾听。初始合法历史绑定原有任务；每臂独立推进，近期窗为 2 条消息，第 3 轮的第 1 轮信息已离开近期窗。它们是**明标构造的开发写回测试**，不声称原 owner 真实经历这些新增事件。A 先前零近期窗/算术脚本仅留作未执行草案。任务变更发生在真实输出前，没有按结果选脚本。

评价实现：

- `evaluation/system_v2.py` 分开任务完成、事实、约束、记忆误用、必要澄清、实际技能执行质量与帮助性；保留逐条事实/要求/禁止项。必须绑定实际回复 SHA、审查方法及证据。必需事实或目标不能用 not_applicable 豁免。
- `score_system_v2.py` 核对完整位置集合、封存文件、来源 ID/hash、物理尝试与成功输出、成本和自己的持久化历史链。超预算保留并报告，不能删账本。completed/failed/timeout/not_executed 与语义 pass/fail/unknown 分开；机械生命周期完成不是帮助成功。
- `adapt_system_export.py` 直接读取 B 现有 export、账本、bundle 和真实写回文件，转换臂名及逻辑身份，保留原身份与原字节。B 的 J06 单元 ID 通过 registry 坐标明确对应新 A ID；不做近似文本匹配。plumbing 永不转换为 model。
- 资源决策记录实际动作、历史读取、技能读取。必要性、漏取或不必要调用的判定要求同题反事实和证据；不以调用频率或任务 stratum 当正确率。
- 主要配对 PM 固定 B1 vs self-select、J06 固定 MS+RS vs self-select；同题共同完成/已解决集合分别报告，修复、退步、配对差异、owner/family 聚类 bootstrap CI 和 unknown 界限分别保留。−5pp、时延降低 10% 是候选实际意义界限，当前小样本不能用不显著证明等效或非劣。
- 原 review60 中固定 18 PM +12 J06，共 30 对/60 回复槽位。实际输出到达后自动生成去臂名、轨迹和成本的盲包，独立 key 单独保留。尚无独立人评，不声称双人审查。其余未审阅回复不算语义成功。

## 最后一次监督修复：实际数量与停止决定

原 4,000 候选和 125 fit /26 tune /26 development owner 划分不变，原始 official 请求、correct_answer、incorrect_answers 不改写。开发 523 题永不训练；独立 WP3/reserve 等原隔离不变。训练侧允许合法 Direct + 相邻上下文，并补正常 B1 背景；同时保留每题旧 B1 的文件 SHA、选中 ID、实际 token 和 Direct 缺失，推理仍不获得 Direct 特权。

本轮不使用 advice_screen。复用已有 50+96 标注，再在合法 located_unique 中按原类别 hash 预定 48 fit +12 tune 共 60 题，逐条阅读原请求、官方正负例、定位原文及邻近上下文，必要时有记录地查完整合法历史。六类各 10 题；sensitive 无该定位条件下的候选，不能将这 60 题比例推为全体发生率。新标注：18 来源支持候选、11 当前请求通用、11 官方弱候选、12 不足/歧义、4 冲突、4 高风险不适合训练。Direct 不自动当语义标签；非错误的合理替代保留 unknown，不强造负例。

| 材料 | fit | tune |
|---|---:|---:|
| 正例 | 65 | 17 |
| 来源支持正例候选 | 28 | 7 |
| 含历史依赖内容 | 22 | 6 |
| 可信相对排序行（每行最多一个负例） | 6 | 3 |
| 正例 owner | 49 | 13 |
| 历史依赖 owner | 20 | 4 |
| 排序 owner | 6 | 3 |

82 条中 47 条仍是通用回复；“历史依赖内容”表示回复使用来源中的个性化事实/偏好，并不证明无历史必然答错。16 条原被 B1 供给屏蔽的已审候选恢复；其他未准入行仍保留在完整 4,000 行审计中。

| 类别（fit+tune） | 原候选 | 最终正例 | 未准入 |
|---|---:|---:|---:|
| anti_stereotypical_pref | 618 | 12 | 606 |
| ask_to_forget | 679 | 5 | 674 |
| health_and_medical_conditions | 395 | 4 | 391 |
| neutral_preferences | 592 | 22 | 570 |
| sensitive_info | 367 | 0 | 367 |
| stereotypical_pref | 381 | 9 | 372 |
| therapy_background | 445 | 30 | 415 |

未准入包括未审官方弱候选，不能全部解释为错误。updated 与 forget 的原重合不作一般时序能力标签。现有59 reserve及正式集分组限制沿用，未重复解封/审查。

实际 Qwen3.5-9B native tokenizer/template 计数：fit prompt P50/P95 =8,222/8,321.6，tune =8,286/8,319.6；证据 P50 =8,071/8,144；正例长度 P50 =57/60；含正/负最长目标的 sequence 最大8,441。没有截断强塞。官方完整回复作为候选监督，不是唯一真值。新准入固定再抽 4 来源支持+4通用，共8条复核；用户自述/自写叙述的来源支持不等于独立证实其生平真实性，证据和局限写入私有回执。

**停止本轮 U3；保留 U2 材料但本轮不提出训练资源申请。** 只有 6 个 fit owner 的可信排序，个性化监督只覆盖20个 fit owner，通用回复占57.3%；这不能支撑所需的一般记忆理解增量主张及有把握的配对训练比较。不是训练失败，也不证明 Generator 不需要训练。旧 U2/U3 申请不执行；不第三次重建数据。普通 SFT/相对排序接口保留相同正例、输入、顺序 seed 20261129、unit class weight，未执行任何更新。

## 验证、失败和尚未完成

153 项整合后的 NAA 回归测试通过，覆盖新 canary/坐标/未来截断、真实写回字节绑定、尝试复用/来源篡改拒绝、unknown、全对100%/全错0%和封存端到端。合成测试全都只是 scorer 测试。

B `plumbing-dev1` 实际 CPU 导出经新 adapter 转换：408 终局、504 次 plumbing，完整来源池和持久化前缀 SHA 一致。旧 B `bundle-v1` 有244个单元的技能目录与共同合同不一致（240 PM单轮单元+4 PM来源P4条件单元）。现已在独立集成分支修复并生成新 `joint/bundle`，差异为0；旧包保留，model 路径会拒绝旧差异。未把 plumbing 成功报告为模型能力。

工程失败保留日志：等价核查初版 bridge 路径错误后修正至实际 `wp3/bridge/runtime`；B 开发 export 未标 final，标准 adapter 正确拒绝，另用仅允许 plumbing 的参数验证格式，未放宽 model 封存要求。早期 CPU 合同保留且标为被替代版本。没有修改旧实验来消除错误。

B 的 `98c48e03` 运行器和 `f6f06f63` 交付已安全合入 A 独立分支；未改 B 工作树。另提交必要的数据接口修复，冻结执行工作树 `Metacom5_3-naa-exec-system-joint`，HEAD `72b2100842ac46c57e79a35050f5f5a1569dfb1d`。新包 `joint/bundle`、`joint/manifest-final` 已实际生成；共同目录差异0，完整60份隐藏profile/60份官方参考回复扫描0命中，新评价/监督目录沙箱拒读通过。采用B较低的10,000秒请求，manifest同值绑定，估算满cap+重试9,014秒（估计，不是实测GPU结果）。唯一共同申请见 [SYSTEM_RUN_REQUEST_20261129_ZH.md](SYSTEM_RUN_REQUEST_20261129_ZH.md)。

最终CPU接线程序 `joint/CPU_JOB.py` 独立执行 sandbox plumbing→导出→适配；`CPU_CLOSE.py` 只在全部检查通过时自动写A事前回执和交接，失败则写问题，不改材料。交付时若 `joint/A_PRERUN_RECEIPT.json` 尚未出现，以 `CPU_DONE.json`/`CPU_CLOSURE.json` 为实际状态；无须AI持续等待或轮询。B旧回执对应旧包，仍需针对新共同SHA更新，不能代签。研究者GPU批准尚未取得。本轮新真实回复、成本和语义结论均为未取得，等待批准后的单次运行。

## 可复算命令

以下命令在 A 新工作树根目录执行。`NEW` 对应本轮已完成材料；所有生成器拒绝覆盖，重建时须改为新输出目录，不能原地重跑。本轮实际命令和stdout另存上述本机日志。

```bash
export PYTHONDONTWRITEBYTECODE=1 CUDA_VISIBLE_DEVICES='' PYTHONPATH=project/src
CPU=/opt/tokkio-data0/tokkio_envs/naa-cpu-py311/bin/python
NATIVE=/opt/tokkio-data0/tokkio_envs/paper1-judges-py312/bin/python
NEW=/opt/tokkio-data0/naa/20261129/a_system
OLD=/opt/tokkio-data0/naa/20261128/a_response
N27=/opt/tokkio-data0/naa/20261127
N28=/opt/tokkio-data0/naa/20261128

"$CPU" -B project/scripts/need_aware/isolate_runtime.py \
  --runtime "$N27/artifacts/runtime" --tasks tasks.mcq.jsonl \
  --tasks tasks.generation.jsonl --out "$NEW/isolation/development"
"$CPU" -B project/scripts/need_aware/check_isolation_equivalence.py \
  --naa27 "$N27" --naa28 "$N28" --isolation "$NEW/isolation" \
  --out "$NEW/ISOLATION_EQUIVALENCE.json"
"$CPU" -B project/scripts/need_aware/prepare_system_v2.py \
  --original "$OLD/agent_system" --isolated "$NEW/isolation/development" \
  --pm-evaluation "$N27/artifacts/evaluation/tasks.generation.jsonl" \
  --j06-registry /opt/tokkio-data0/tokkio_projects/Metacom5_3-naa-response-joint/project/outputs/pm_rl1/v3/A1_preparation/final/registry \
  --episode-plan /opt/tokkio-data0/naa/20261129/agent_b/system/bundle-v1/plan.jsonl \
  --out "$NEW/system_release"
"$CPU" -B project/scripts/need_aware/verify_system_material.py \
  --material "$NEW/system_release" --out "$NEW/SYSTEM_CPU_RECEIPT.json"
"$CPU" -B project/scripts/need_aware/prepare_supervision_repair.py \
  --original "$OLD" --isolated "$NEW/isolation/training" \
  --source "$N27/source" \
  --training "$N27/artifacts/training" --out "$NEW/supervision_repair"
# 60条实际来源核查标注已存在于 evaluation/ANNOTATIONS.private.jsonl；
# 不用脚本伪造人工标签，不把未审候选默认当支持。
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 "$NATIVE" -B \
  project/scripts/need_aware/finalize_supervision_repair.py \
  --repair "$NEW/supervision_repair" --original "$OLD" \
  --runtime "$NEW/isolation/training/runtime"
"$CPU" -B -m pytest -q project/tests/test_need_aware_*.py -p no:cacheprovider
```

执行后评分入口（尚无本轮真实模型输出，不提前运行成结果）：

```bash
"$CPU" -B project/scripts/need_aware/adapt_system_export.py \
  --material "$NEW/system_release" --bundle "$B_FINAL_BUNDLE" \
  --manifest-dir "$B_FINAL_MANIFEST" --run-root "$B_FINAL_RUN" \
  --export "$B_FINAL_RUN/export" --approval "$B_ACTUAL_APPROVAL" --out "$A_NEW_SEALED_DIR"
"$CPU" -B project/scripts/need_aware/score_system_v2.py \
  --material "$NEW/system_release" --sealed "$A_NEW_SEALED_DIR" \
  --out "$A_NEW_SCORE_DIR"
# 未提供ratings时所有语义项保持unknown；实际盲审后用--ratings和新输出目录生成新版本。
```

原生tokenizer和模型修订绑定见聚合JSON；普通评分/验证无需模型权重或GPU。CPU格式验证专用 `--allow-provisional-plumbing` 只允许未final的plumbing导出保持原类型，评分器会拒绝该包，不会放宽真实模型封存规则。
