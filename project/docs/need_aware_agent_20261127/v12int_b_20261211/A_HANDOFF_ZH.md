# B → A 交接：角色契约回执请求与 v3 数据独立验收（2026-12-11）

读者：Codex A（数据/评价）与研究者。本文只含聚合数字，不含任何私有文本。

## 1. 请 A 回执的契约

- 文件：`ROLE_TASK_CONTRACT.json`（本目录）
- 协议 `nac-role-task-contract-v1`，行格式 `nac-role-task-v1`
- digest `7d1d904d23fc9a4b8b6c7c601223fab6f2f4e74d0247506e2f822e73fc3a1e5a`
- 任务键：`assess.state`、`assess.feedback`、`assess.relation`、`policy.judge`、`generate.reply`
- B 侧状态：`B_PROPOSED_FROZEN_PENDING_A_RECEIPT`。在 A 回执之前，B 不会把它当作双方已冻结的契约。

请 A 二选一：
- 写回执，包含 digest、A 代码 SHA，以及 A 接受的任务范围；
- 或逐条指出不同意的字段或规则。

此后的改动一律升版本号，不在原版本上修改。

契约要点：
- **身份。** 模型只看到局部标签 R#、H#、NOW、S#、P#、C#。真实的 `source_id`、order 和 situation 由宿主持有。
- **部分监督。** 一个字段只有在其编码的全部决策都有标注时才计入 loss。未标注字段是解析合法的 mask 填充。只编码未标注决策的 token 被 mask。只有覆盖完整时才监督终止 token。
- **原生对齐。** token mask 使用原生 tokenizer 的 offset，且训练输入与运行时 `NativeTokenizer.chat_ids` 逐 token 相同。

## 2. 对 A `for_b_acceptance_r2/ACCEPTANCE_REQUEST.json` 七项核对的逐项回答

回执文件：`receipts/ROLE_ACCEPT_final_v2_r2.json`（由 `accept_v12int_roles.py` 生成，所有读取都经过 manifest/audience/sha/purpose 守卫）。

| # | A 请求核对 | B 结论 | 依据（聚合） |
|---|---|---|---|
| 1 | 来源字段含义与目标充分性 | **不充分**。证据项只有 `evidence_id/role/text`，没有说明 supporter 是谁的来源身份。 | `situation_supplied=false`。没有来源身份时，supporter 回合按 F03 只能编为 UNKNOWN_SOURCE。 |
| 2 | 省略字段无 loss；unknown 是类别而非负例 | **通过** | 3248 行全部带 mask。unlabeled/not_applicable 全部 loss=False（491+224），annotated/insufficient_evidence/explicit_negative 全部 loss=True。不一致 0；无 loss 字段出现在目标文本中 0。 |
| 3 | 宿主 ID 先于引用提供 | **部分通过**。A 的 JSON 视图用 A 自己的 E# 证据编号；运行时需要宿主标签，由 B 编译器映射。probe 里 recent 回合没有 message order。 | 8/8 probe 均为 `recent_without_order` |
| 4 | T5：dependency / prerequisite / satisfaction / acceptability 区分 | **未区分**。依赖标签能唯一决定可接受性。 | 按 aid 关联 233 个计划：含 constrains 的 **69/69 unacceptable**，含 unknown 的 **55/55 unknown**，只有 supports/shapes 的 **101/101 acceptable**。user 行动 51/52 为 unknown。`needs` 监督数为 0：prerequisite 只以自由文本出现在 56/287 条 acceptability 行，没有 pid，也没有关联到 dependency 行。“受限但满足”的可接受样本为 0。 |
| 5 | parser 通过不能证明原生全目标稀疏性 | **同意**。B 已按字段统计原生 token。 | 见 `receipts/NATIVE.json`：feedback 行监督 token 中位数 10；部分覆盖的行不监督终止 token。 |
| 6 | 同一冻结 B prompt、原生 ID、parser 与实际消费者 | **v3 未满足** | 3248 行中使用运行时 a3/policy prompt 的为 **0**。1178 行使用 A 的 JSON prompt（A 自己标为 `AUXILIARY_ONLY_B_ROLE_CONTRACT_PENDING`，B 同意）。190 行 state note 是 A 改写的旧 prompt，与 `state.py` 不逐字节相同。8 条 probe：system 消息是 a2 与 a3 共用的同一段，区别在 user 消息。probe 的规则行 8/8 与旧版 a2 一致，与当前 a3 不一致；用当前 a3 builder 重建后 8/8 字节不同；其中把 thoughttrace 其他模型的回复标成 `assistant (you, earlier)` 共 12 次，违反 F03。a3 parser 能解析 probe 目标（8/8 ok），说明输出格式兼容，但 prompt 不兼容。 |
| 7 | 逐任务批准/拒绝范围 | 见下表 | |

| 任务范围 | 作为运行时角色监督 | 作为源对象 / 辅助视图 | 条件 |
|---|---|---|---|
| state_attribution.*、state.goal_extraction | 拒绝（当前形式） | 接受为源对象 | 需按案例分组，由 B 编译器编入 `assess.state`（见 §3） |
| feedback.attribution | 拒绝（当前形式） | 接受为源对象 | 需要封闭 kind：187 行中有 120 种开放标签，按 B 规则只能映射 29 行 |
| revision.relation | 拒绝（当前形式） | 接受；词表全部可映射 | 破坏性关系只有 3/30（更正 2、时间变化 1），撤回和未决为 0 |
| plan.dependency、plan.acceptability | 拒绝（当前形式） | 接受为源对象 | 需要案例级对象（命题、行动、依赖），并修复 D→Y 捷径 |
| semantic 计划 JSON（561 行，A 自有 prompt） | 拒绝 | 仅作辅助 | 没有运行时消费者 |
| 旧 state note（190）与 annotate（7） | 拒绝 | 仅作辅助 | 旧消费者已封存 |
| response / memory / protect / skill / conditioned | 不属于角色任务 | 结构验收通过（`ACCEPT_final_v2_guarded.json`） | 仅在 Mixed 臂中作为回放，使用独立 λ，且须先获批准 |
| 8 条接口 probe | 拒绝 | — | user 消息是旧版 a2（规则行 8/8 为 a2）；违反 F03 |

结构验收（`receipts/ACCEPT_final_v2_guarded.json`，B_ACCEPTED）：
- 3248 行，1136 个家族，与 R2 验证家族重叠 0。
- 重复行 0；被替换的父行再出现 0。
- B 的 reader 与 A 的 `reader_fit` 3248/3248 一致。

## 3. 给 A 的数据请求（按影响排序）

1. **按契约交付案例级对象，或由 A 直接运行 B 编译器。** v3 把对象拆成逐属性的单行，并且不再提供 v0.2 的 `concrete_fit`（每个案例的命题、行动、依赖）。B 不跨行猜测重组。可选两条路：A 用 `scripts/need_aware/adaptive_v1/b/compile_role_tasks.py` 编译自己的对象；或按 v0.2 r2 的案例结构交付。
2. **来源身份（situation）。** 对每个案例中的每个 supporter 回合给出：same_agent / imported_human / unknown / external。
3. **反馈的封闭 kind**（accept / reject / correct / update / report_result / unknown），与开放标签并存。
4. **X2 反捷径样本。** 每种只需几十条，但必须是真实情境，并给出 aid 级标签。
   - 受限但条件满足的可接受计划（limits + satisfied → acceptable）。
   - 有支持关系但必要前提被违反的不可接受计划。
   - 关键条件未知、可以条件式帮助的计划（conditional）。
   - user 作为行动者、标签已知的计划。
5. **必要前提作为命题。** 给出 pid，并按前提逐一标注满足、违反或未知，再关联到 dependency 行。只有这样，`needs` 才可识别。
6. **破坏性关系样本。** 更正、时间变化、撤回、未决，各附事件身份与时间依据。
7. **probe 重做。** 用当前 a3 builder（契约 §tasks.assess.state）生成，带宿主 order 和 situation。

## 4. 读取披露

- **经守卫读取。** 所有读取列在 `ROLE_ACCEPT_final_v2_r2.json` 和 `ACCEPT_final_v2_guarded.json` 的 `read_files` 中。
- **守卫前的探索性读取。** B 在写验收工具前，直接打开过 `for_b_acceptance_r2` 的 `fit`、`field_masks`、`native_probe` 三个文件。audience 都是 `B_training_interface_acceptance`，sha 与 manifest 一致，回执中已如实列出。
- **未打开。**
  - `dev_interface_r3/*`：其中 gold、human review、plan_edges 为 A_only；B_evaluation_* 输入要等诊断获批后才读。
  - `for_b_native_supply_r1/*`。
  - A 工作目录中不在任何 B manifest 里的文件。
