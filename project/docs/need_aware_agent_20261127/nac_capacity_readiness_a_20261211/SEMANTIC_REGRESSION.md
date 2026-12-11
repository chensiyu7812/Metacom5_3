# B修复后的语义验收材料

本材料固定在PR128的既有源对象上。`A_ROLE_ROOT`为既有角色交付私有根；`A_READINESS_ROOT`为本轮私有回执根，精确路径在A到B的本地交接。完整前缀、父数据和训练行均复用原文件，没有新总体数据版本。当前全部新增检查均为CPU，模型调用0，旧包重新编译0。

## Policy：直接执行的源语义回归

B完成修复、固定新的干净提交后，使用原来的20个源对象编译一次，再运行以下检查。两个输出目录都必须是新目录。`--native`仅沿用B原生CPU编码检查，不表示训练批准。

```bash
PYTHONDONTWRITEBYTECODE=1 python "$B_FIXED/project/scripts/need_aware/adaptive_v1/b/compile_role_tasks.py" \
  --package "$A_ROLE_ROOT/for_b_independent_dcy_r1" --out "$B_NEW_POLICY" --native

PYTHONDONTWRITEBYTECODE=1 python project/scripts/need_aware/adaptive_v1/a/audit_saved_policy_semantics.py \
  --source "$A_ROLE_ROOT/for_b_independent_dcy_r1/concrete_fit.private.jsonl" \
  --compiled "$B_NEW_POLICY/role_tasks.private.jsonl" \
  --b-tree "$B_FIXED" --out "$B_NEW_POLICY_AUDIT"
```

退出码0仅表示这20例的保存target经B parser读回后，独立D边、needs/limits的C、Y及对应监督mask与A源对象相符；并不表示完整宿主gate/回复落实通过。退出码1表示语义或mask未闭合。脚本不调用compiler、不生成prompt、不加载tokenizer/模型，不使用B自己生成的expect作为Gold。候选行动内容、actor、案例集合和数量必须保持原样；未知不变成负例，conditional不得靠一个未监督的占位字符串冒充。

旧B `1502f5402ce1dda0a4f8cc15e315f00353c01bee` 的已有保存文件得到20/20失败：100条D边缺失、13个Y mask缺失。该compiler/revision/学习入口与D1执行提交`a3d0c1d7`中的相应文件无差异。精确逐例文件为 `semantic_acceptance/policy20_regression.private.jsonl`，包括原文件hash/行号、每个P1/P2/P3的预期边、独立C与Y、原始理由和前提、旧输出缺失位置。原始行动文本与证据通过源文件引用获取，不重复复制。

| 已定位接口 | 固定旧B位置 | 必须保持的语义 |
|---|---|---|
| D输入词汇 | `role_tasks.py:80,456` | needs/limits/shapes不能静默丢弃；总共138条D边 |
| C独立状态 | `role_tasks.py:409-425` | 原前提的独立satisfaction；不得从Y或旧violated_pids推导 |
| Y与mask | `role_tasks.py:476-489` | 读取原runtime_y/y_source；13个conditional为真实监督 |

## 暂扣对象与坐标：B独立验收对象

`semantic_acceptance/withheld_semantics.private.jsonl`逐对象提供原文件SHA、1-based行号、JSON pointer、完整源语义字段和验收要求。51个对象全部与原源对象逐字段核验一致；不生成兼容旧错误接口的替代标签。

| 对象 | 数量 | 已定位原因与正确预期 |
|---|---:|---|
| inferred | 10 | `compile_state`读取epi却按引用位置改成explicit/report；9个need假设和1个goal都需保留推测地位。当前goal接口没有完整认识地位字段，不能只修claim后声称全部通过。 |
| 多证据 | 38 | `_pick_cite`只保留一个引用；12 emotion、14 goal、5 constraint及其他7对象需保留全部必要证据。不得把联合证据命题缩成单引用目标。 |
| 事实性撤回 | 2 | `revision.py:240`的G11阻塞；应撤销旧断言的当前认可、保留来源，不推出相反事实。 |
| 主体绑定 | 1 | 原对象主体为assistant；不得强制换成user以进入关系任务。 |

`semantic_acceptance/event_time_scope.private.jsonl`引用全部242个已有state/relation对象的主体、事件、时间、范围和证据顺序。它是待共同契约确认的语义坐标，不是新增字段Gold，也不代表242个独立案例。重点包含同一主体不同月份的共存、暂时例外、后来报告与原事件时间的区别。当前`_prop_claim`统一session，relation的`order_of`来自枚举，event字段未完整进入宿主；不能仅靠relation标签和parser成功宣称时间/范围保持。

上述51个对象没有被包装成新的运行训练行。B修复后应先用源文件定位对象，在自身编译/consumer回归中按这些预期验收，再返回实际字段与reader回执。当前材料中的403行仍只保持原有已标注字段资格；A不会先关闭准入检查来让旧编译器通过。没有为B尚未修复的接口反复重新编译或复制父数据。

## 下一次学习的数据绑定

继续使用原 `for_b_role_admitted_r1/role_tasks.private.jsonl`，SHA256为`24e6421022ad13dcf1cdcf6afa9bc9d46248b73689b1ae7a956f048f4f9f06e3`；固定 `plans_r1/spec_cap/SPLIT.private.json` 与spec_pool/mixed_cap完全相同。321 fit、82内部留出，135/34家族，无交集；B新增27保护家族重叠0。不要按结果重新分配稀缺关系类别。

Assessment可用166 fit/52内部留出；Feedback可用142/27，其中闭集语义35/14，其余107/13仅目标绑定；relation可用13/3，仅关系/已审核操作部分字段。Policy目前0条准入，PRISM需独立ranking consumer，旧3,248行不整体转为角色学习。B需对精确rows/split/字段与native reader独立签收，随后绑定既有有限计划和单独执行批准。容量回执不产生训练批准。

准备脚本`prepare_role_readiness.py`只从既有文件生成源引用和覆盖统计；不要因本交付而重跑旧扫描、负控制或X2实验。5个合成测试只验证检查器能拒绝丢边和masked标签，不是B编译器验收结果。
