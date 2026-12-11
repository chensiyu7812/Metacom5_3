# A/B 接口与回执

统一对象为 `nac-concrete-action-v1`：合法 evidence 前缀、propositions、actions、稀疏 dependencies、带 before/after pid 的 relations。主体、事件、有效时间、scope、证据、认知状态与标注状态分别保存。状态理解保持开放；具体动作只是它的一个消费者。

|字段|解释|
|---|---|
|proposition.pid / subject_ref / event_ref / attribute / value|稳定对象引用与语义对象；不能把系统动作记成用户事实|
|status / annotation_status|explicit、report、inferred、unknown 与 annotated、unlabeled、not_applicable、pending_review 分开|
|action.aid / actor / target / content / time|被判断的具体计划；不是抽象行为族|
|y / y_mask / unknown_type|已知二元可接受标签与 mask；unknown 不转成负例|
|dependency(pid, aid, relation, evidence, scope)|supports、constrains、prerequisite、context、irrelevant、uncertain；本批没有填充所有类型|
|plan_edges|before/after case 与编译 fit_id、同一 aid；Change/Keep 的具体原因|

LM 视图使用 B 已实现的 `nac-fit-v1`，task_type 为 semantic，origin.task 区分 X1_state/relation/feedback 和 X2_applicability/dependency。输入只放合法 evidence 与任务问题；标签、评审理由、目标关系不复制进输入。未知标签可以是语义目标，二元计划损失则被 mask。groups 为空，不伪造偏好对；pair_mask=false。B-training 导出不含 dev Gold。

## 已取得的真实回执

1. B `201cbfcc` 对原 pilot3 的独立 AI 审查及缺陷回执；A 已答复并按具体案例修订。
2. A 调用 **B 原生** `train.py --method G-task --plan-only`：813 行/epoch，原生 chat IDs 与 inference 一致，seq_max=4225，over_cap=0，两 epoch 131 steps。该规划器实际完成 tokenizer、mask 与 objective accounting；不是模拟 reader。详见 [NATIVE_READER_RECEIPT.json](NATIVE_READER_RECEIPT.json)。
3. A 使用 B 已有 `dependency.py` 在 CPU 上完成 direct/stacked/dependency/noD 三种子训练，另有 plan-only、position-only 和 X1 TF-IDF 基线。没有基础模型推理、GPU 调用或新模型运行授权。
4. 修订后的 fit-only 私有包、6 条准确链接边、manifest、请求及曝光修正已通过既有私有 handoff 交给 B。最终 fit 字节与原生验收输入完全相同；dev 隔离修正只改变 A-only 评价包及父封存引用。

**尚缺的回执**：B 对新 133 家族包的独立语义复验，以及 B 本人确认新 bundle 的消费状态。A 运行 B 代码的回执明确署名 A，不能冒充 B 人工回执。旧父行的 exposure 问题已独立扫描并隔离；B 对更早实际训练历史的确认仍待回。

## 可复核代码入口

- [编译器](../../../src/metacom_pm/need_aware/adaptive_v1_data/state_action_v02.py)；[CLI](../../../scripts/need_aware/adaptive_v1/a/state_action_v02.py)。必须提供权威 allocation，不能只相信行内 split。
- [CPU dev 诊断](../../../scripts/need_aware/adaptive_v1/a/v02_dev_baselines.py)：使用 B 固定实现及私有 bundle；dev 只用于评分，unknown 被 mask。
- [E1 编号对应验证](../../../scripts/need_aware/adaptive_v1/a/e1_reconcile_ids.py)：以原 STAGE 绑定的 B arm 哈希和已锁 A 请求建立双射；不读映射、不改评分，再由原释放检查器验证所有 salted commitments。

所有实际调用、数据 manifest、代码 SHA 和保留/撤回状态均可从本目录收据及私有交接核验。原 v0.1、pilot3 与人评表未被覆盖。
