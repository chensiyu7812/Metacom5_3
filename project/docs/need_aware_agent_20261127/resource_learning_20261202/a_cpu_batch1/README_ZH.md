# A 第一批 CPU 交付与 B 接口

本批从 PR #55 固定提交 `a8852ac157f94f619dae5485e7b60eb0d3fbb936` 建立；执行研究者12-02补充，不改三份原始方案。只新增A的数据/评价代码。B负责唯一训练/运行入口与AGENTS顶部说明；共同执行SHA仍由B完成集成后冻结。

已在B修正后的固定提交 `5c1025fad1808773e285f937f19135e0603f73e8` 重跑真实数据：`--max-seq 12000`下431/431编码成功、长度拒绝0；36项CPU回归通过。1,896个N/O/Direct/Cn输入与B当前渲染逐字节一致。PR #56旧正文仍有长度待决描述时，以该提交的接口和生效配置为准。

## 实际产物

私有根目录：`/opt/tokkio-data0/naa/resource_learning_20261202/a`。公开文件只有代码、聚合、hash与入口；没有用户历史、选项答案、训练回复、模型或旧评分。`release_v1/data_manifest.json`给出以下正式映射及SHA256：

| 合同文件 | 实际相对路径 | 状态 |
|---|---|---|
| data_census.json / splits.json | `census_v4/` | train/val全量CPU盘点；正式test未读 |
| runtime_dev.jsonl | `packets_v2/runtime/runtime_dev.jsonl` | 500 Ddiag + 300 Dselect；HistoryResolver根为同目录 |
| eval_dev_private.jsonl | `packets_v2/evaluation/eval_dev_private.jsonl` | A评价侧，B不读取 |
| l2_census.json | `training_v2/l2_census.json` | 结构全量、语义部分完成，未决明确计数 |
| training_fit.jsonl | `handoff_v2/training/training_fit.jsonl` | 431补充候选；尚不具备正式训练资格 |
| training_tune_private.jsonl | `handoff_v2/evaluation/training_tune_private.jsonl` | 42条，禁止用于拟合 |
| 诊断输入/显式参考材料 | `diagnostics_v3/` | N/O各500，Direct/Cn各448，原文引用一致 |
| G0 Direct fit队列/原生请求 | `handoff_v2/generation/`、`g0_requests_v1/` | 417请求，输出0；仅CPU物化 |
| 80例盲审表 | `training_v2/review/` | 两份空白独立评审表；已完成人评0 |
| 功效情景 | `power_v2/result.json` | 实际簇大小；未测discordance/ICC，不是功效保证 |

源数据实数为train **18,549行/800 owner**，val **2,061行/735 owner**；val的735 owner和history全部与train重合。历史38份输入manifest保守计617已准备owner；旧621个源文件hash复核一致。缺失的183份合法train/val历史按固定revision补到独立overlay，旧缓存未变。800份历史中799有效，1份assistant消息缺content，整份排除，没有修补源数据。

按owner、整段规范化历史和完整参考片段的连通源族分组；fit/tune/diag/select分别 **96/20/40/25簇**，对应2434/472/952/628行，所有同族剩余行也保持预留。Ddiag 500题不是500独立用户，Dselect 300题不是300独立用户。旧曝光与坏源共排除619 owner/614簇；正式test独立性尚未核验。

## 标签与长度：可以检查，尚不可开训

| 目标来源 | fit | tune | 用途 |
|---|---:|---:|---|
| A按Direct原文审查的有界自然目标（L1） | 17 | 2 | 补充；不冒充G0输出 |
| A构造双向当前任务锚点（L2） | 14 | 0 | 7组：6边界、1主体；自然原生组0、时间翻转0 |
| ESConv原始人工回复（L3） | 400 | 40 | 短/无记忆补充；非专家金标 |
| G0 Direct自蒸馏且通过答案/来源检查 | **0** | **0** | 优先来源，等待获批生成与审查 |

已读入2,656个fit/tune训练侧候选。主体候选167敏感排除、133语义待审。533个updated/prev候选中522个定位片段明确要求遗忘：可计单向边界证据，不能计新值时间翻转；10个不可定位、1个待审。合格7组只是已核验下界，不是语料容量结论。MemCalib唯一备用源已检查，但发布原子rubric不能直接充当双向回复标签；接纳0组。

现有33个PersonaMem候选（31 fit、2 tune）已加合法同owner背景，使用**与B相同的max(Qwen,Gemma)计数**；31个达到8192的95%，两条更短如实保留。每组L2两锚点的证据相同。B对31条fit逐字节重渲染一致；原生完整序列最长8,330。当前**生效完整序列上限12,000，证据预算8,192**，二者不能混用；4,096只作为旧诊断。`handoff_v2/HANDOFF_SUMMARY.json`中此前未填写的sequence上限由最终A数据绑定/共同配置补为12,000，不修改旧文件。

每个长包仍标记`training_eligible=false`：新增背景后的语义复查未完成，G0优先目标尚为0，总fit未到1200、L2未到500。不能因CPU结构校验通过而开训。原80例审查表针对Direct目标；另有长上下文审查队列，不把旧表当作长包已通过。S1/S2的合格窗口负例尚未导出，不把未标注窗口视为负例。

已定位的448个参考对满足最低400的材料目标，因此未扩展Ddiag。三个受控类型仅完成长度/位置/同owner候选匹配：无关448、他人主体176、时间竞争447；**语义合格0**，均不可运行。普通Cn背景也没有被宣称全为中性。B1/E0仍待B唯一供给实现，1000个槽位明确PENDING_B_SUPPLY。

## B 接入约定

- RuntimeTask沿用原类：owner对应`persona_group`，history源族对应`source_family`；统计连通族`family_id`只在A评价侧。检索只用`user_query`，不把选项、gold或Direct位置用于部署臂。
- 最终fit采用B已有合同：`rejected=[]`或`[one_string]`，`pair_mask=bool(rejected)`，补齐`source_family`。`training_v2`是A源目标审查中间格式；B应读取`handoff_v2`，不能误读其中间的string/null负例。
- 带`task_id`的31条fit，B用`runtime_fit/tasks.jsonl`、合法历史和`source_ids`重渲染；400条ESConv按messages原样输入。不会增加第二个Selector、Generator、Writer或训练器。`fit_store_adapter`仅为既有离线数据适配，无dense模型调用。
- G0目标用B的`materialize-targets`入口；417个fit请求含17个Direct L1和400个原始ESConv上下文L3。自然输出上限256是待批准请求参数；与MCQ 64-token协议分开。生成后A按实际Direct证据核查，未通过不入库。
- 诊断Direct与Cn以`diagnostics_v3/explicit_reference_materials.jsonl`传入B显式材料入口。新版本仅移除完整背景块以满足实际rendered-token预算，保留参考；旧packer、旧结果不改。不能静默换回旧未校正Cn再声称输入相同。
- 方法命名空间`method:A..F,R,N,O`，诊断`diag:C/Cn`。A计分输入字段为`task_id, arm_id, status, raw_output, finish_reason, output_tokens`；B已封存导出`arm/text`仅逐字段映射，并固定单个模型，保留原导出hash。重复最终行拒绝，不在评分器里挑重试结果。
- Dselect在同S0下分别报告A/G0、E/G1、B/G2的严格格式失败、length终止、输出token与缺失元数据；技术失败、未执行、结构不可构造分列，不把缺少length字段计为未截断。主比较B−E、D−A，整簇bootstrap 10000次、seed20261202、Holm两比较；簇符号翻转的独立/对称假设已明示，正式输出前须固定同一规则。
- 20步烟测必须覆盖真实约8k证据序列，可用gradient checkpointing；不能用400条短ESConv占多数的随机批次替代长序列显存测量。B报告实际峰值/吞吐/失败，由研究者决定是否调整。第一周S0/S1/S2 GPU batching实测及完整集时长估算仍NOT_RUN；CPU旧估计不能称GPU实测。

## 可复跑入口（全部CPU；每次指定新的输出目录）

在本工作树根，使用现有环境，不安装另一套系统：

```bash
export PYTHONPATH=project/src
export CUDA_VISIBLE_DEVICES=''
export HF_HUB_OFFLINE=1
/opt/tokkio-data0/tokkio_envs/naa-cpu-py311/bin/python project/scripts/need_aware/resource_learning_prepare.py --help
/opt/tokkio-data0/tokkio_envs/naa-cpu-py311/bin/python project/scripts/need_aware/resource_learning_prepare.py census --source-root /opt/tokkio-data0/naa/20261127/source --overlay /opt/tokkio-data0/naa/resource_learning_20261202/a/source_overlay --historical-root /opt/tokkio-data0/naa --out <NEW_CENSUS_DIR>
/opt/tokkio-data0/tokkio_envs/naa-cpu-py311/bin/python project/scripts/need_aware/resource_learning_prepare.py packets --source-root /opt/tokkio-data0/naa/20261127/source --census-root <NEW_CENSUS_DIR> --out <NEW_PACKET_DIR>
/opt/tokkio-data0/tokkio_envs/paper1-judges-py312/bin/python project/scripts/need_aware/resource_learning_prepare.py training --packet-root <PACKET_DIR> --census-root <CENSUS_DIR> --reviews-path /opt/tokkio-data0/naa/resource_learning_20261202/a/reviews_v1.private.json --esconv project/data/external/ESConv.json --esconv-splits project/data/strategy/esconv_split_manifest_v1_5.jsonl --tokenizer-path /opt/tokkio-data0/tokkio_models/paper1_judges/qwen35_9b --out <NEW_TRAINING_DIR>
/opt/tokkio-data0/tokkio_envs/paper1-judges-py312/bin/python project/scripts/need_aware/resource_learning_prepare.py handoff --training-root <TRAINING_DIR> --packet-root <PACKET_DIR> --census-root <CENSUS_DIR> --tokenizer-path /opt/tokkio-data0/tokkio_models/paper1_judges/qwen35_9b --out <NEW_HANDOFF_DIR>
/opt/tokkio-data0/tokkio_envs/paper1-judges-py312/bin/python project/scripts/need_aware/resource_learning_prepare.py diagnostics --packet-root <PACKET_DIR> --tokenizer-path /opt/tokkio-data0/tokkio_models/paper1_judges/qwen35_9b --out <NEW_DIAGNOSTIC_DIR>
/opt/tokkio-data0/tokkio_envs/naa-cpu-py311/bin/python project/scripts/need_aware/resource_learning_score.py --evaluation <EVAL_PRIVATE> --power-only --out <NEW_POWER_DIR>
/opt/tokkio-data0/tokkio_envs/naa-cpu-py311/bin/python -m pytest -q -p no:cacheprovider project/tests/test_naa_resource_learning_a.py project/tests/test_need_aware_data.py project/tests/test_need_aware_wp3_supply.py project/tests/test_need_aware_reply.py
```

B工作树下实际使用的长度检查（新`--out`，不覆盖本批记录）：

```bash
env CUDA_VISIBLE_DEVICES='' HF_HUB_OFFLINE=1 PYTHONPATH=project/src:project/scripts/need_aware /opt/tokkio-data0/tokkio_envs/paper1-judges-py312/bin/python project/scripts/need_aware/resource_learning_run.py check-reader --fit /opt/tokkio-data0/naa/resource_learning_20261202/a/handoff_v2/training/training_fit.jsonl --forbidden-owners /opt/tokkio-data0/naa/resource_learning_20261202/a/handoff_v2/forbidden_owners.txt --store-root /opt/tokkio-data0/naa/resource_learning_20261202/a/handoff_v2/fit_store_adapter --tasks /opt/tokkio-data0/naa/resource_learning_20261202/a/handoff_v2/runtime_fit/tasks.jsonl --max-seq 12000 --out <NEW_CHECK_JSON>
```

真实计分另需`--predictions --seal --arms`，封存中绑定predictions与evaluation文件SHA；当前没有任何预测或成绩。CPU盘点及未完成情况见聚合JSON，文献核查见[related_work_delta.md](related_work_delta.md)。所有失败/旧版本保留，release manifest只指向当前有效版本。GPU秒、训练步、付费调用、正式答案读取均为0；该交付不构成运行批准。
