# Codex A：首个实际数据与评价交付（M0完成，M1进行中）

研究者已采用 PR87 固定提交 `a6612fdbb1c83b4225f6732280298dd5e512fe2e`。本交付实现七个 CPU CLI、来源隔离、真实数据构建、既有 B reader 适配、盲审锁定和家族配对统计。新代码仅位于 A 的目录；没有改 B 算法或旧模型。**本轮尚未完成 NAC v1，模型调用／训练／正式测试均 NOT_RUN。**

## 已有实物

- 辅助训练：519 条 MemCalib 原生原子适用性标签，来自既有明确分配的 32 个 fit 来源家族；保留原始 u_star，完整查询与记忆输入。合成记忆／来源语义标签，不是自然回复正确性金标，也不是519个独立用户。
- 自然回复训练：对既有 fit 来源的24个完整前缀与原生回复逐例 AI 审查，5准入、13失败、6 unknown。5条原文目标未改写，主体误认、无依据保证及不适合 AI 的自述经历未进入训练。这是按短上下文选取的开发便利批，不是语料质量比例估计；独立人评为0。
- 合计 **524条／37个来源家族**通过现有 B reader，拒绝分支为0，pair／change／keep 训练信号为0。自然监督距首批300–500目标仍有明确缺口，不能用519条辅助填补。
- 实际原生输入候选：236 fit、58 dev，共294个来源家族。先固定240／60分配，再构建目标切点；6个新家族没有满足预设条件的用户切点，保留排除记录，不按结果补位。另有6个旧 fit 来源未满足条件。候选原文、历史、来源索引与评价 sidecar 均已落盘。
- 旧60家族筛查坐标尚未定位。上述294项的曝光身份仍是 unresolved，**不声称未曝光／独立测试，也不准入新的自然训练目标**。既有明确 fit 的辅助及5条自然目标可以先交接。还需跨来源重叠、近重复审查；目前仅完成已知来源／owner／规范化全文的连接闭包。

实际来源读取只解码 ESConv 项目 train 且非 EvoEmo 重叠、非已知保护 owner 的835条；正式 validation/test 原文未反序列化。835条中400条是既有 fit，绝不重新进入新 dev。EvoEmo 原文未打开，其训练 owner 尚待绑定；WildFeedback／MSC 的本地版本与旧60坐标尚缺。Gpref 445条 fit 原哈希复核一致，目标与划分原封不动。没有读取旧104回复或未释放映射。

## 可执行实现与验收

[数据与评价实现](../../../../src/metacom_pm/need_aware/adaptive_v1_data/)复用 RuntimeTask、HistoryResolver、原 B reader 和 McNemar。运行输入拒绝 gold／reference／chosen／future 等递归字段，sidecar另存。`task_index.host.private.jsonl`仅供B宿主连接task、family和split，不能作为模型特征。

[冻结 rubric](../../../../configs/adaptive_v1/data_eval_rubric_v1.json)保留 pass/fail/unknown、帮助与实质风险分离；原生策略名不等于正确行为。分析实现族内平均、预定层权重、来源／层内家族bootstrap（10,000次、seed20261207）、unknown上下界及成组同时通过率。严重风险／成本、人评一致性及完整正式评价尚需后续实现和实际记录；本轮没有质量效果统计结果。

本地 **41项通过**：34项新增NAC测试＋7项Gpref回归。全部七个CLI的`--help`、匿名回复→审阅队列→评分锁定→受承诺约束的映射释放生命周期、标签泄漏、训练隔离、tamper检测和统计样例已检查。测试中的合成回复仅是工程fixture。CI新增NAC独立步骤，保留全部历史测试。远端实际状态另列于交接记录，不用本地通过冒充远端通过。

原生CPU编码：524条全部可编码，超限0，序列p50/p95/max=555/1094/1105，EOS/turn-end=248046；正常输入使用已有推理模板。旧reader计算的2epoch工作量为659,254序列token／66步，只是编码诊断，**不是新NAC训练预算或授权**。B必须绑定新的训练方法身份、实际配置和守卫。

## B接收与继续工作

[A_DATA_READY.json](A_DATA_READY.json)给出无原文的行数、SHA、代码身份与缺口。私有共享根使用规范中的 `/opt/tokkio-data0/naa/`；本次run ID为 `20261207/nac_a_v1`，训练交接子目录 `for_b_train_m0`、输入交接子目录 `for_b_runtime_m0`。完整源路径／逐文件排除清单只在本地 receipt 和 manifest 中。B可只读两个交接包；A-only norm、评分和原生候选没有导出给B。READY不是APPROVED，B签收尚待返回。

```bash
export PYTHONPATH=project/src CUDA_VISIBLE_DEVICES=''
# 只校验签封，不访问模型
python -c 'from pathlib import Path; from metacom_pm.need_aware.adaptive_v1_data.artifacts import verify; import sys; verify(Path(sys.argv[1]))' "$NAC_A_BUNDLE"
# 沿用旧B reader的CPU检查；使用已有环境与本地tokenizer
python project/scripts/need_aware/resource_learning_run.py check-reader \
  --fit "$NAC_A_TRAIN/reader_fit.private.jsonl" \
  --forbidden-owners "$INHERITED_FORBIDDEN_OWNERS" --out "$NEW_CPU_RECEIPT"
```

七个A入口在 `project/scripts/need_aware/adaptive_v1/a/`：inventory、make_families、build_supervision、build_requests、blind_review、analyze、make_handoff。每个输出目录必须新建；manifest最后写，旧包不覆盖。`build_requests`在逐例norm或技能对照未核实前不会把候选伪装为可运行批次。

后续继续M1：扩充并复核D3自然目标；追回旧60坐标并完成D4来源隔离；为新dev逐例冻结目标与允许行为，构建真实变化／保持版本、技能六臂和归因输入。B返回实际fit输出后，A按锁定规范构建真实pair／group／保护监督。M2–M5的实际生成、训练、正式测试仍由B按独立运行授权推进。旧封存与研究路线保持不变。
