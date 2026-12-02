# A：已有监督复用的第一批实际交付（2026-12-02）

依据仍是 PR #55 的三份方案及固定提交 `a8852ac157f94f619dae5485e7b60eb0d3fbb936`，本批执行研究者 12-02 的来源复用补充。保留原研究问题、A/B 职责、冻结 Ddiag/Dselect/tune 和历史结果。暂停以手工补齐 800 组 L2 为主线。没有新增在线架构或训练后端。

## 实际文件与数量

原始记录仅在私有盘；本目录公开聚合、合同、哈希和复现入口。精确路径和 SHA-256 见 `A_DATA_BINDINGS.json`。

| 来源 | 实际检查/候选 | 本批自然 G1 fit | 处理结果 |
|---|---:|---:|---|
| 合法旧 PersonaMem-v2 train | 16,601 条、714 owners、709 来源簇 | 不自动入库 | 新纳入 618 owners、14,383 条候选；仍排除冻结簇及无效历史 |
| 已有来源修复的 PersonaMem 回复 | 65 条 | 64 | 原回复逐字保留；核对原 query/target/证据哈希，抽查 8 条，1 条因摄影隐喻不足以支持既有摄影技能而暂缓 |
| PrefEval 官方 SFT 2-turn | 官方 train 820 条；程序候选 157 条 | 8 | 固定分层抽查 30 条；仅纳入 8 条本次可接受回复，其余保留为候选或暂缓 |
| ESConv 原有人工补充回复 | 400 条 fit | 400 | 复用原训练划分、原回复；40 条 tune 不进入 fit；非专家金标 |
| MemCalib general train | 3,375 条、52,659 原子 | 0 | 已导出真实标签监督和自然回复候选；原发布文件没有自然回复，不能声称已有 3,375 条 reader 答案 |

最终 `train_fit.jsonl` **472 条**，其中 L1=35、L3=437，均为 `rejected=[]/pair_mask=false`。另有 **72 条记忆核心集**，避免 B 误将 400 条 ESConv 补充样本当作长证据主数据。混合比例与正式训练配置由 B 提交，不能把这批规模称为完整训练集或能力结果。G0 自蒸馏目标实际产出 **0 条**；模板新目标 **0 条**。

MemCalib 原子标签：Ignore **45,372**、Bound **4,592**、Control **2,695**；原始记忆块 **16,838**。来源为 UltraChat **2,135**、OASST1 **427**、OASST2 **813**。全部 3,375 条通过 ID、原子—块一一覆盖、父级链接、标签和 rubric 必填检查。另导出 3,375 条可编码的原子标签辅助监督，明确标为 **非自然 reader SFT**，没有静默改变 G1 目标。抽查 3 来源 × 3 标签共 9 个原子，8 个与当前问题/rubric 相容，1 个 Control 的“必须复述全部课程参数”要求存在解释歧义；保留原标签及标记，不伪造修正。

## 复用质量与隔离

PrefEval 复现官方 `train_test_split(topics, test_size=.2, random_state=42)`：16 个 train topic、4 个 heldout topic，后者 180 条未入训练。没有把 122 个 JSON 文件中的不同上下文长度重复计为独立回复。保留历史 tune/development/reserve/exposed 偏好族，并按规范化 preference 传播保护，总计 408 个 PrefEval 族；与原 PM/ESConv 保护名单合并为 534 owners，最终 fit 重叠为 0。

820 条程序筛选：157 候选、318 无完整段落前缀、225 保护偏好族、27 非唯一来源连接、73 既有敏感范围、19 非第一人称、1 重复偏好。157 条中 120 条只得到原文的完整段落前缀，**前缀可解析不等于回答完整**。抽查发现仅承诺推荐却无具体内容、未完成多部分问题、引用不存在的前次回复，以及明确违反英语-only 偏好的回复。30 条中 22 条暂缓包括确定缺陷和证据不足，不将其误报为 22 条确定错误；未抽查候选不随样本通过而自动晋升。最终 8 条保留原文精确字符区间，未续写或改写答案。

旧 PM 数据仅将合法 **source=train** 的旧开发来源重新纳入候选；原冻结 owner/来源簇、同历史/同 reference snippet 的隔离不变。现有 65 条经过来源修复的目标单独重接，未将旧 234/493 或其他弱目标批量视为合格。所有正式测试仍未打开；MemCalib 只读 train/general。MemCalib 未公开可核验的原始 person ID，query-derived family 只能用于组内一致性，不能证明跨语料的原始个人独立性。

本批采用程序过滤及上述有限分层抽查，审查者是 **A AI agent，不是独立人工评审**。来源回复不是专家金标，抽查也没有证明所有外部事实正确。历史复核确认 **116 个旧产物、621 个旧来源文件**哈希未变，冻结 800 条 runtime 任务和旧评分/结果均保留。

## 与 B 的实际接线及长度

沿用 B 的 `naa-rl-train-fit-v1`、MemoryWriter、显式证据渲染、原生 tokenizer 和 LoRA 后端；不引入第二套实现。实际校验使用 B 提交 `83e7cf481fb8de5a63d8b6cd4c63a3d3a08b0eb3`。生效序列上限 **12,000**，共同证据预算 **8,192**；4,096 仅为旧诊断记录。

- **472/472 编码通过，超长拒绝 0**；64 条 PM 由 B 重渲染并与 A messages 逐字比对通过，408 条无 store 的 PrefEval/ESConv 使用已核查 messages。
- 原生序列 p50=446、p95=8,189、max=8,355；52 条整包证据达到 8,192 的 95% 以上。另提供这些真实长样本 ID，20 步烟测不能由短 ESConv 批次替代。
- 首次接线失败已保留：7 个旧包按 B 的逐单元对称 token 成本超限，最高 8,293；新副本移除完整尾部背景块，并同时满足 B 成本及整段原生长度。参考证据与回复均未改写；旧失败版本仍在。
- CPU `check-reader` 中按历史 prefill 推算的时间是**估计**，不是训练吞吐或显存实测。CPU 单元/回归检查通过 19 项。

复现入口（环境变量应设 `CUDA_VISIBLE_DEVICES='' HF_HUB_OFFLINE=1 PYTHONDONTWRITEBYTECODE=1`，路径详见 bindings）：

```bash
# A：输出目录必须全新；prepare 只读取本地来源和已有 tokenizer。
PYTHONPATH=project/src python project/scripts/need_aware/resource_reuse_prepare.py --help
PYTHONPATH=project/src python project/scripts/need_aware/resource_reuse_release.py --help

# B checkout：使用 bindings 中的真实路径，仍是同一现有检查入口。
PYTHONPATH=project/src:project/scripts/need_aware python project/scripts/need_aware/resource_learning_run.py check-reader --fit <train_fit> --store-root <fit_store_root> --tasks <runtime_tasks> --forbidden-owners <forbidden_owners> --max-seq 12000 --out <NEW_RECEIPT.json>
```

字段映射及许可证见 `SOURCE_MAPPING_ZH.md`。B 的执行配置路径/哈希和可复制的实际校验命令在 `A_DATA_BINDINGS.json`；PR #55 原文中的初始值不覆盖研究者及 B 当前生效的 12,000 上限。

## KnowPO、时间变化与下一次资源申请的实际输入

已检查 KnowPO 官方负例构造：模型旧答案、文档内不同答案和反事实上下文可作候选来源，但字符串“不含标准答案/包含某文档词”不能证明主体或使用边界错误。旧 6 个负例中 **2 个**具有明确的已送达证据：忘记 mobile-only 后仍据此个性化、把朋友的父亲去世归于当前用户。另 4 个暂缓。两条保留单向关系，G2 仍有条件，未伪装为双向 L2 组，也未启动 DPO。

MemCalib 的 `memory_action=correct` 出现在 41 条记录；窄词法时间标记命中 44 个原子，其中 13 个是 Bound/Control。这些包含拼写/事实修正、旧选择、无关物体变化，**不等于已验证的时间更新组**，本批此类双向组仍为 0。已检查规定的 PersonaMem-v1 备用构造入口：复用其带时间戳的初始/下周/下月/下年历史机制。官方入口调用 QueryLLM，默认 gpt-4o；本轮仅固定源码和执行约束，未调用模型、未读取其 benchmark 样例。后续只能使用独立新场景及已核查来源，不能将正式题转为训练。

已用 B 的 `materialize-targets` 准备 **3,524 个未执行的 G0 请求**：3,375 个 MemCalib 自然回复候选 + 149 个未纳入的 PrefEval 候选。教师输入仅含 Direct 干净可用原子及其原始 rubric；student 输入保留原始 memory blocks，不含 oracle 标签。新请求共 **2,131,158 原生输入 tokens**；沿用 B 自然回复上限 384，输出上限 **1,353,216 tokens**；没有长度截断。原 400 条 ESConv 的 G0 请求可另行复用，未重复计入此数。生成后须通过答案/来源/rubric检查才可替换训练目标。

这只是可供 B 制定预算的真实请求数量和 token 量，**不是批准的运行预算**。本批 GPU 秒、训练步、付费调用、模型权重下载均为 0。B 的 GPU 重排/Ddiag、模型能力参照及长上下文烟测按各自已批准范围推进；新的训练、下载和正式测试须由 B 提交实际硬件、显存、吞吐、时长与金额并经研究者批准。训练后 Dselect 的 G0/G1/G2 格式失败率、64-token 截断及 S0/S1/S2 GPU 吞吐尚未在 A 本批产生，不以 CPU 接线代替。
