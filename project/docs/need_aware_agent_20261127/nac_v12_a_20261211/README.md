# NAC v1.2：Codex A 实际交付（2026-12-11）

本轮遵循 [固定 v1.2 执行依据](https://github.com/chensiyu7812/Metacom5_3/tree/9b13bd8a53f870823c46e5fac15cd386f370c9b8/project/docs/need_aware_agent_20261127/journal_assessment_20261210)，从 A 的 `af425953` 建立独立分支，未回退 A/B 工作树。只研究 Evidence-Conditioned State Revision and Plan Adaptation。

**已实际建立 NAC-Data v0.2 专项增量：133 个 fit 家族、813 条原生训练行；另有 8 个独立 dev 家族、71 行。** 其中 60 个 fit 家族具有具体计划监督。A 已调用 B `201cbfcc` 的真实 tokenizer、reader 和 `G-task --plan-only`，813 行全部通过，未进行基础模型训练。新数据仍为 AI silver；新批次的 B 独立语义复验回执尚待返回，不能将原生编码通过写成语义验收通过。

实际 CPU 学习诊断也已完成：仅看计划文字即可在最终独立 dev 上达到 AUC 0.9531，依赖监督与 direct/stacked 同为 0.9844，不能支持机制增益。由此增加了 8 组同一计划、条件变化的受控 dev 检查，明确属于诊断后材料，不冒充确认性测试。

|产物|入口|状态与边界|
|---|---|---|
|数据卡、来源与覆盖|[DATA_CARD_ZH.md](DATA_CARD_ZH.md)、[SUPPLY_MATRIX.json](SUPPLY_MATRIX.json)|133 fit 家族包含旧家族，不是 133 个新用户|
|pilot3 独立 AI 验收与修订|[PILOT3_SEMANTIC_REVIEW_ZH.md](PILOT3_SEMANTIC_REVIEW_ZH.md)|原 32/136/14/6 全部有 B 审查；修订另建，原封存不变|
|199 条反馈实际审查|[FEEDBACK199_REVIEW_ZH.md](FEEDBACK199_REVIEW_ZH.md)|193 条 fit 合格关系，去重成 176 个前缀；其余逐项隔离|
|统一接口及实际原生验收|[INTERFACE_AND_RECEIPTS_ZH.md](INTERFACE_AND_RECEIPTS_ZH.md)|真实 tokenizer/mask/训练规划已执行；没有新模型运行授权|
|X1/X2 独立开发材料与基线|[DEV_EVALUATION_ZH.md](DEV_EVALUATION_ZH.md)|8 家族 A-only；已有实际 CPU 结果，不能作为真人 Gold|
|真人试标入口与规则|[HUMAN_REVIEW_GUIDE_ZH.md](HUMAN_REVIEW_GUIDE_ZH.md)|两份现成 20 家族离线表；收到真实人评 0 份|
|E1 全部五项锁定分析|[E1_RESULTS_ZH.md](E1_RESULTS_ZH.md)|96 条盲评后合法解盲；主终点区间跨 0|
|定向先行研究与否证条件|[PRIOR_WORK_AND_FALSIFICATION_ZH.md](PRIOR_WORK_AND_FALSIFICATION_ZH.md)|HierINT 仅 README；未宣称 BCE、增量更新或结构本身创新|
|论文主张与证据|[CLAIM_TO_EVIDENCE_ZH.md](CLAIM_TO_EVIDENCE_ZH.md)|已支持、待验证及不支持的主张分开|

私有训练行、原文、逐例标签、匿名映射与未发布的人评材料均不在 GitHub。受控变化与天然前缀分开；正式测试及 Judge 资格集继续隔离。NAC-Data v0.1、pilot3、人评原表的全部封存重验通过，见 [SEAL_VERIFICATION.json](SEAL_VERIFICATION.json)。没有合并 main。
