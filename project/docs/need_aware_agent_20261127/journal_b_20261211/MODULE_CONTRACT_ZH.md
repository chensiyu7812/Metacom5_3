# NAC 模块职责契约 v1（B，2026-12-11）

依据：`JOURNAL_EXECUTION_UPDATE_V1_2_ZH.md` 第 3 节（@9b13bd8a）。机器可读版本见 `MODULE_CONTRACT.json`。

这里的模块是逻辑职责，不是独立部署的模型。一次模型调用可以同时承担多个职责，但各职责的输出要分别记录、分别评价，并且每个决定只有一个责任方。

## 1. 职责与代码位置

| 职责 | 负责 | 代码 | 不做 |
|---|---|---|---|
| Observation / Host | 合法可见原文、角色、主体、时间、cutoff、权限、观察身份 | `assessment.Observation / observe / Envelope.require` | 不因为引文存在就认定语义成立 |
| Assessment | 有据的目标、明确请求的互动方式、事实与自述、情绪与认知评价（作为解释）、需求假设、约束、偏好、readiness、未知；新旧命题关系判断（修订提议） | `assessment.py` a2；`revision.RELATIONS` | 不选择最终行动；不把当前行为价值当语义真值；不要求每个字段必填；不把未知解释成否定 |
| Memory | 原记录、事件与主体身份、报告时间与事件时间、作用域、版本；验证并**执行**修订；权限与撤回 | `revision.guard / revise`（宿主执行器）；`state.StateLog`；v1/v2 作为基线 | 模型不能覆盖用户许可；猜测不持久化为事实；“当前不相关”不等于失效 |
| PM（资源） | 预算内的 GET/STOP、送达证据、成本收据 | `router.py`、`agent.py` 阶段 | 不把检索相似度当事实、需求概率或行动适切性 |
| Support Skill | 候选方法、前提、步骤，允许 NONE | `skills.py` | 命中不等于必须采用 |
| Behavior Policy | 有限的具体候选计划；消费语义状态与状态—行动依赖；判断可接受性；决定计划、澄清或条件式帮助 | `dependency.py`（d1）；`acceptability.decide / p_accept_bounds` | 不编造用户事实；不把未知当 0；没有回答模型时不按阈值强行提问 |
| Generator | 用合法证据和语义状态自然地落实计划 | `render.py`、`generator_train.py` | 不违背计划前提；计划合格不证明执行合格 |
| Feedback | 把用户反应绑定到具体命题、行动和时间 | `feedback.py`、StateLog feedback | 感谢不等于执行；后续原对话的反应不归因给新回复 |
| Evaluation | 独立规范、监督资格、盲评、统计 | A 侧 | 不把 Gold 或未来信息送进部署臂 |

## 2. 接口

1. **Assessment → Memory**：新命题（绑定来源、assertion_kind、scope、report_order）加关系判断 `{new, old, relation, p}`，由 `revision.revise`（nac-revision-r1）执行。模型负责关系判断，宿主负责来源、主体、认识地位和权限校验，然后执行。
2. **Assessment → Policy（状态—行动依赖）**：命题 p_i（文本、状态 source / inferred / unknown、作用域、证据）与具体行动 a_j。D_ij = g(p_i, a_j, c) 在 Policy 侧计算（`dependency.DependencyScorer`，d1），基线是 DirectScorer 和 StackedScorer。不新增一个重复理解和决策的大模型。修订触及任何 p_i 后，对全部候选重新评分；选择性重评要等依赖覆盖和失效判断被证明可靠之后再研究。
3. **Assessment → Generator**：`render_a2` 生成的 notes，加上 `guidance_a2` 提供的信息（不是决策）。消费情况由 `assessment_trace` 和 `consumption_check` 记录。

## 3. a1 的五个问题与 a2 的处理

a1 保持原样，以便重放；a2 是新版本，配置字段 `assessment_version='a2'`。

| a1 问题（代码中可见） | a2 处理 | 测试 |
|---|---|---|
| NEED 混合了用户需求、任务域和系统策略（clarify 是系统动作） | `need_view` 拆成三部分：requested_mode（只取 explicit）、hypotheses（inferred）、task_domain；clarify 作为策略动作丢弃并记录 | `test_a2_need_view_*` |
| gaps 为空时被当成“没有关键缺失”，并生成“answer directly” | `gap_status` 只有三种取值：reported / none_reported / not_assessed，没有“complete”；空缺口不产生直答指令；部分解析记为 not_assessed | `test_a2_empty_gaps_*` |
| need 为 unknown 时触发“不转情感支持” | 只有用户**明确**请求实务帮助、且没有倾听假设时，才写这条护栏 | `test_a2_unknown_or_inferred_*` |
| 冲突判断依赖 subject + topic + scope 和关键词 | 改由 `revision.py` 做关系判断，加上宿主护栏 G1–G7；`rule_relation` 保留为关键词基线（测试显示：无提示词的改述纠错，它只能判为 unresolved） | `test_rule_relation_baseline_*` |
| 状态存在，但消费者没有正确使用 | `consumption_check` 检查约束、局部例外、撤回 / revoked、未决冲突是否进入消费者文本；在场是必要条件，不是充分条件 | `test_consumption_check_*` |

身份：E1 三个配置的 identity 重算结果不变（caaa2961 / f896f46b / 00ec4039）；a2 产生新的 identity。

## 4. 修订执行器的宿主护栏（避免清单 → 机制）

| 要避免的错误 | 护栏 |
|---|---|
| 错误合并不同事件或主体 | `unrelated` 关系；G2：不同主体之间互不修订 |
| 用新事实覆盖仍成立的历史 | temporal_change 把旧命题标为 historical 并保留；local_exception 不改写基础命题 |
| 把临时限制长期化 | G4：局部例外必须是 turn / session / window / topic 作用域，否则降级为 unresolved |
| 把一次拒绝扩展为永久偏好 | retract 只把请求标为 withdrawn，不生成持久偏好；G5：必须是用户本人的绑定原话 |
| 把模型推断写成事实 | G3：inferred / unknown 不能纠正、改变或撤回 explicit / report 命题 |
| 把未知解释成否定 | G6：值为 unknown 时不能修订任何值 |
| 时间顺序颠倒 | G7：纠错或时间变化必须晚于被修订的命题报告 |

每次拒绝或降级都写入日志并附原因，不静默执行。

## 5. 尚未完成（如实列出）

- a2 没有在任何模型上运行过（0 次调用），语义效果未测。
- Assessment 侧的关系模型未训练。`rule_relation` 只是关键词基线。
- DependencyScorer 还没有接入 agent 的回合流程。只在 pilot3 上做了离线 CPU 学习（见 `X1_X2_STATUS_ZH.md`）。
