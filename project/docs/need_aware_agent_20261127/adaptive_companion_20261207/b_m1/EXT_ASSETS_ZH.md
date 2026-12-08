# 外部资产整合与机制吸收（研究者指令 f0bd400b；B，2026-12-08）

范围：ESConv+ESCA、ESConv 真实反馈（FADO 粒度）、ESCoT、8 项先行研究。**无 GPU、无训练、无付费调用；未打开 dev 隐藏规范；候选不进入任何训练包。** 私有文本只在本地（`nac_v1/b/ext_assets_v1`），本文只含计数、哈希和路径。

来源版本：ESCA `outsider-lj/ESCA@04984f1d`（data/annotated_esconv_with_states.json sha256 `d2688c68…`）；ESCoT `TeigenZhang/ESCoT@97926a05`（train/val/test = 1,195/172/341）；ESConv 项目副本 sha256 `aa0556c5…`。

## 1. ESConv ↔ ESCA 映射与前缀核验（`esconv_esca.py`）

- **1,300/1,300 双射**：按“去空白小写全文”精确匹配，0 未匹配、0 重复键。ESCA 的顺序与 ESConv 不同（同位置仅 1 例），**按下标对齐是错误的**。ESCA 共 30,436 个轮次，全部与 ESConv 原话语按字符流对齐，说话人一致（ESCA 合并了部分连续同说话人话语）。
- 家族不增加：ESCA 只是给同一批 ESConv 对话加标签，家族仍为 `esconv_XXXX`。114 个 forbidden（dev/锁定/曝光）对话只保留 id 映射，不产生任何文本、行或统计；可用 1,186 段对话。
- **dev 核验**（`DEV_CHECK.json`）：用 B 自己的 dev 运行输入中的 persona_group 核对，dev_g 用到的 36 个 ESConv 对话、dev_skill6 用到的 40 个全部在 forbidden 列表中，因此 ESConv 候选不会接触 dev。
- **前缀核验（结论：ESCA 标签不能用作请求时目标）**：
  - ESCA 标注代码（`Annotation_full_file.split_conversation`）用滑动窗口标注 seeker 话语，窗口会向后扩展到之后的支持者话语，因此第 k 个标签可能看到其后至多 w−1 个 seeker 轮次以及对应回复。第 4 位裁决者的上下文只含前缀。
  - 实际使用的窗口无法从数据中恢复：代码默认 w4/s2，文件名写的是 win6，失败重试时窗口还会缩小。按 k 统计的 stage 变化率随 k 平滑上升，看不到任何候选窗口方案对应的周期性跳变；“边界处变化率较高”与位置相关，无法分离。
  - 处理规则：ESCA 标签只作为写入时（回顾性）的历史单元状态。输入必须覆盖最保守方案（w8/s4）下的可见范围；不作为第 k 轮的请求时目标。
- ESCA 字段分布（13,719 个 seeker 轮次，全部为 LLM 三票多数决）：stage contemplation 7,087 / precontemplation 2,832 / preparation 2,379 / action 842 / maintenance 579；behavior 中 statement-emotion 5,040 为最多。

## 2. 真实反馈（ESConv，FADO 粒度：轮次级 + 会话级）

| 指标 | 值 |
|---|---|
| 反馈点（非 forbidden） | 6,992；评分 1/2/3/4/5 = 67/169/1,003/2,077/3,676，**4–5 分占 82.3%**（全语料 82.1%） |
| 被评区块含 >1 种策略 | **80.3%**（只有 1,375 个区块是单一策略）→ 不能把一个评分绑定到单个策略 |
| 方差分解 | 总方差 0.759，对话内方差 0.345 → 约 55% 来自对话之间（评分者宽严）；354/1,186 段对话评分恒定 |
| 反应线索 vs 评分 | 致谢：均值 4.57，但 ≤3 分仍占 8.1%；拒绝线索：均值 4.11，≤3 分只占 22.5%；无线索：≤3 分占 21%（最高）→ **礼貌 ≠ 成功，负面反应 ≠ 策略错误** |
| 评分 vs LLM 情绪强度下降 | Spearman 0.017（几乎无关） |
| 会话级：轮次评分均值 vs 自报强度下降（survey） | Spearman 0.29（n=1,049） |

每条记录分别存放：区块策略序列（binding=segment_multiset_only）、众包评分、seeker 反应线索（accept/reject/correct/plan/result/gratitude，启发式）、下一轮反应、前后 LLM 状态及其曝光量，以及会话级 survey。

## 3. ESCoT（1,708 条，含 val/test）

- 对话**不是 ESConv 文本**：只有 0.6% 的话语命中，且都是通用开场白。这是 LLM 生成的对话，作为单独的合成来源，1,708 个家族，与 ESConv 无交叉。
- 策略共 13 种，含 Imagery/Specify/Immediacy/Homework/Take Responsibility 等 ESConv 没有的策略。recognized_strategy 与原策略 100% 相同，即 CoT 是在已知答案后生成的解释。
- 推断状态的文本证据（词重叠 ≥0.5）：emotion_stimuli 62.8%，emotion 45%，individual_appraisal 仅 **9.4%** → 认知评价基本超出文本，必须标为 inferred 并保留不确定性。strategy_reason 使用状态的程度：最大重叠中位数 0.375，≥0.3 的占 60.3%。

## 4. 四类候选（`ext_candidates.py`；候选 ≠ 训练行）

| 能力 | 行数 | 来源 | 使用规则 |
|---|---:|---|---|
| Semantic | 15,427 | ESCA 回顾状态 13,719；ESCoT emotion 1,708 | ESCA 仅写入时；ESCoT 为 inferred |
| Evidence Relation | 10,621 | ESConv 区块→反应 6,992（评分与线索分开；kind 需教师核验）；**本方 627 例中 213 条 H# FEEDBACK（教师已核验引语）**；ESCoT 刺激/评价→最佳支持话语 3,416 | 运行时 FEEDBACK 仍只接受 NOW；H# 反馈用于写入时状态 |
| Conditional Utilization | 3,083 | ESConv 单策略区块 1,375（前状态 × 策略 → 对话内相对评分）；ESCoT strategy_reason 1,708 | 理由只作辅助，不在运行时渲染；一条策略只是可行解之一 |
| Skill Execution | 1,708 | ESCoT 状态→策略→理由→回复，按卡映射（B：Suggestions 176 + Homework 101；A：Information 114；C 相关：Imagery 122；其余为 G） | 合成风格，低权重，不作唯一正例；ESConv 支持者文本不作目标 |

条件统计（单策略区块、对话内相对评分、n≥25）：Question 在 precontemplation 时 −0.36，在 contemplation 时 −0.23；Providing Suggestions 在 preparation 时 +0.42，在 contemplation 时 +0.15。**注意**：前状态是 ESCA 标签，可能已看到被评区块本身，所以这只是相关，不是因果；要可用，需要先对前状态做纯前缀的教师重标。

## 5. 与 train_candidate_r2 的重叠及新增能力

- 内容重叠（逐字 ≥2 句、每句 ≥40 字符）：r2 的 350 个 fit 家族中有 **279 个就是 ESConv 对话**（0 个 forbidden）；627 例语义包涉及 248 段 ESConv 对话。因此同一对话的 ESConv/ESCA 候选必须改用该 fit 家族作为键（`ESCONV_TO_FIT.private.json`），以免同一会话同时出现在家族切分两侧。约 907 段可用 ESConv 对话是 r2 未覆盖的新会话。
- r2 已有：conditioned 520、memory 519、response 311、protect 294、pair 216，skill 只有 28 行，**语义状态 0 行**。
- 新增能力：
  - 回顾性对话状态（stage/behavior/强度）；
  - 真实的历史反应证据（教师 H# 213 条 + 众包区块 6,992 条）；
  - 条件化利用统计；
  - Skill 落实示例（A/B/C 相关共 513 条）。
- 不能新增的：真实疗效；无前缀风险的请求时状态目标。

## 6. 门控消融（CPU，family-grouped 5 折；修正了弱标签折内泄漏：同一对话改键后，测试折家族的弱标签不进入训练）

| 训练标签 | A 准确率 | B 准确率 | B 否决精度/召回 |
|---|---:|---:|---|
| 仅教师 | 0.913 | 0.849 | 0.789 / 0.931 |
| + ESConv 绝对评分弱标签（≥4 记为 fits） | 0.644 | 0.544 | 1.0 / 0.041（几乎不再否决） |
| + ESConv **对话内相对**弱标签（97 行，|rel|≥0.5，剔除恒定评分的对话） | 0.895 | 0.827 | 0.842 / 0.783 |

结论：绝对评分偏正，会让门控失效；按对话内相对值去掉评分者宽严后可避免失效，但跨域查询文本在小样本下没有净收益。门控保持只用教师标签。

## 7. 先行研究机制（训练对象 / 监督 / Loss / 已证明能力 / 局限 / NAC 复用）

| 工作 | 训练对象与监督 | Loss / 优化 | 已证明 | 局限 | NAC 复用（不实现整套结构） |
|---|---|---|---|---|---|
| ESCA（AAAI26，本地代码核对） | 策略规划器（对话编码 + 情绪/行为/改变阶段/信任嵌入注意力）→ 8 种策略；软提示生成器；状态由 3 个 LLM 滑窗标注后投票 | 规划 CE、生成 CE；PPO（clip + value MSE），奖励 = LLM critic（worse −1/same −0.5/better 0.5/solved 1）+ 回复奖励（0/0.5/1） | ESConv 模拟环境下的规划成功率（LLM 用户与裁判） | 模拟器与裁判同为 LLM；状态标签有未来曝光；软提示绑定基座 | 状态变量作为写入时回顾标签（stage→READINESS，behavior→反应类型）；不移植 PPO/软提示 |
| D²RCU（SIGIR24） | 现成 DPR 检索训练集中的（策略，回复）示范；COMET Effect/Intent/Need/Want 认知；多知识融合解码 | 仅 token NLL，融合权重 softmax | ESConv：策略 ACC 35.32 vs PAL 34.51；人评胜/负 52/32 | 检索器未训练，可能检索到自身；COMET 只是假设 | 已有 BM25 卡检索 + 门控；常识只作假设，不写回事实（与既有规则一致） |
| CASE（ACL23） | COMET（xIntent/xNeed/xWant/xEffect/xReact）认知图 + ConceptNet 情绪概念图，粗到细对齐 | L = align(BOW+KL+coarse+0.2·fine) + 情绪 CE + NLL + 1.5·div | ED：情绪 Acc 0.402 vs CEM 0.373，人评胜 51.9% | ED 单场景；无 ES 策略；知识为生成 | “认知–情感对齐”转为关系一致性检查：feeling claim 需有 event/situation 锚点（用 ESCoT 绑定率评估） |
| MemCalib-RL | 记忆原子 Ignore/Bound/Control；LLM 生成标签与评分标准 | 固定回复下做原子消融，d=log p(y|M)−log p(y|M̃) 作 token 信用，GRPO 优势加权；通道奖励（部分来自摘要） | Qwen3-8B SCS 31→约 79.5（摘要所述） | 裁判/标签由 LLM 生成；需 8–16 卡 | 与本方 notes_conditioned 及类型化扰动对同构（固定回复的反事实）；可离线计算 d 作为对损失的 token 权重，无需 RL（需批准 GPU） |
| Value Reinforcement | 价值检测器（20 种价值，标签 = 分类器对 OP 下一轮的预测）；参考回复生成器（Reddit 评论 SFT）；支持者（GPT-4o-mini 模拟 SFT + DPO） | DPO；奖励 R=Σ_{k≤3} N_{t+k}(v) | 模拟评测 ES-Skills 4.87 vs 4.72（GPT-4o-mini 作裁判，部分来自摘要） | 模拟器与裁判相同；无纵向评测 | 借用标签构造：**用用户下一轮实际出现的内容作为前缀可得的目标**；对应本方 ESConv 反应记录（前缀合法） |
| ES-MemEval | 评测基准（EvoEmo）：IE/TR/CD/Abs/UM、检索 R@k/NDCG、摘要、记忆对话 | 评测协议（F1/BERTScore/LLM 0–2） | README 未写总体结论 | 许可未声明 | 类别对应：TR↔outdated_treated_as_current，CD↔correct/update，Abs↔UNKNOWN；只作外部评测，需经批准 |
| RLFF-ESC | 策略 LoRA-GRPO（输出 think + response）；未来轨迹由 Qwen2.5-72B 模拟用户 + 批评者生成；1B 未来奖励模型 | 奖励模型二元交叉熵（二值化）；GRPO + KL；R = R_fut + α·格式奖励 | ESConv 模拟成功率 41.5% vs 28.5%（ICL-AIF） | 全部为 LLM 模拟；批评者仅在 100 段对话上验证 | 可用真实 ESConv 反馈训练小型未来奖励模型，但须用对话内相对目标（否则会学到评分者宽严；且与 LLM 状态变化几乎无关） |
| ESCRAG-R1（EMNLP-F26） | 检索心理指导，生成前先推理；ESC-Preference（Client–Counselor–Judge） | GRPO（奖励细节未读到） | 摘要称优于基线 | 代码/数据承诺发布，但未核到；PDF 未能解析 | 对应本方卡检索 + METHOD needed；暂不接入 |

## 8. 可复用代码与消融建议（均需单独批准后才训练）

代码：
- `esconv_esca.py`：映射、对齐、曝光、FADO 记录；
- `ext_candidates.py`：四类候选、内容重叠、对话内相对弱标签；
- `skill_gate.py`：修正弱标签折内泄漏；
- `tests/test_nac_b_ext.py`。

消融建议，按优先级：
1. **写入时语义**：semantic_write 对比 +ESCA 回顾状态辅助（bucket 0.25），在 627 例 held-out 20% 上评 claim recall/precision；ESCA 状态只按回顾规则使用。
2. **历史反馈证据**：把 213 条 H# FEEDBACK 并入写入时缓存，对比仅 NOW；同时用教师核验 ESConv 区块→反应的一个子集，比较众包评分与反应类型分开建模和合并建模。
3. **条件化利用**：先对前状态做纯前缀教师重标（小样本，CPU 教师），再检验“阶段 × 策略 → 相对结果”能否作为门控特征（而非标签）。
4. **Skill 落实**：28 行 skill 对比 +ESCoT A/B 示例（低权重、不作唯一正例），观察风格漂移；C 相关的 Imagery 不直接映射为卡 C。
5. **token 信用（MemCalib 思想、无 RL）**：在现有对行上离线计算 d_{i,t} 作为加权，与等权对 loss 比较。
