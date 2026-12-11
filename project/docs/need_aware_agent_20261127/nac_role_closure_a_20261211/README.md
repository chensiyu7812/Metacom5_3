# NAC v1.2：角色接口、独立监督与真实诊断交接

本轮实际交付 **403 个 B 唯一编译器生成、经 A 原始语义核对后准入的部分字段角色任务**，以及完整案例父对象、3,248 行用途账、独立 D/C/Y、原生偏好分组和 B 原生学习入口的 CPU 配置。**契约尚未共同冻结；新 Policy 数据和偏好学习尚未进入获准的模型训练。** A 未运行模型/GPU，也未授予执行权限。

研究主线保持 Evidence-Grounded User Assessment and Adaptive Help Planning；机制保持 Evidence-Conditioned State Revision and Plan Adaptation。A 基于 PR126 `b96003ca`；本轮观察到 B 已推进至 `a3d0c1d7`。实际编译固定使用其祖先、干净独立检出 `1502f5402ce1dda0a4f8cc15e315f00353c01bee`，契约 v2 digest `7c12f38e5206e53daa6009f250aab9cd79d195caaa351fcc46df42367ba86c72`。A 没有修改 B 实现或另写运行 prompt。

## 已进入真实角色编译与消费者的部分

| 来源 | B 实际编译 | A 准入 | 准入范围 |
|---|---:|---:|---|
| 新审阅案例 | 240 | 240 | 175 state、49 feedback、16 relation |
| 旧目标的原始父案例 | 186 | 163 | 43 state、120 feedback 目标绑定 |
| 独立 D/C/Y 案例 | 20 | 0 | 当前编译器丢失 D/C，并屏蔽独立 conditional Y，暂不训练 |

最终 403 行、169 家族：218 state、169 feedback、16 relation。旧反馈中23行由 B 正则推定闭集类别，未获本轮逐例闭集审核，因此保留旧资产但从新角色训练选择中排除。其余120行只监督目标绑定，不能称为120个完整反馈语义标签。

三批均实际调用 `compile_role_tasks.py --native`，各自 parser round-trip 全部通过且原生编码无失败。A 另将 parser 值、引用、主体、认识地位和 Revision 操作与源对象核对，发现20个 Policy 案例虽然 round-trip 通过却全部丢失已审核 D 边；其中12例还屏蔽独立 Y。**parser/native 通过不是语义通过。** 见 [语义审核](MEANING_REVIEWED.json)、[旧父对象审核](MEANING_PARENTS.json)、[Policy 阻塞](MEANING_DCY.json)。

403行只是被明确标注字段的学习资格，不表示完整 event/time 监督、模型能力或在线收益。source situation、证据顺序、来源身份、完整父对象及未映射字段仍在私有案例侧保留。一个命题需要多个引用而 B 只选一个时，不自动缩成单引用；长文本也不靠截断取得准入。

## 3,248 个原目标的用途与转换账

旧 `for_b_mixed_final_v2` 字节不变，fit SHA256 仍为 `d717a2470a2fa3d9164f9c898f46c787aa2bf25331f8970094ba149271dbd7db`。

1,165行从**精确 case hash**恢复292个父案例；其余2,083行保留完整原始对象与原资格，B无需猜测拆行重组。所有3,248行都有原行 hash、父对象或完整继承对象、用途和实际准入行映射。165个原目标取得部分字段转换；这不是165条全字段等价替换。

| 新选择用途 | 原行数 |
|---|---:|
| 当前角色候选，仍需字段级准入 | 442 |
| 共享模型辅助学习 | 1,133 |
| Generator 回放/技能/保护 | 865 |
| 独立偏好消费者所需原评分目标 | 13 |
| 诊断/评价或待语义复审 | 795 |
| 原包内尚无资格 | 0 |

B 新留出的27家族在旧包中占293行，本轮所有新训练选择均排除，旧封存不变。MSC、Personal Facts 等来源资格没有自动放宽。见 [转换总账](ORIGINAL_USE_LEDGER.json)；私有逐行账在 [artifact 索引](ARTIFACT_MANIFEST_PUBLIC.json)。

## 真实语义开发

在新保护集与原 fit 资格约束下，全量扫描 ThoughtTrace、PRISM、ESConv、WildFeedback 合法前缀，得到3,644个词法候选、1,535个家族。词法命中不产生 Gold。完成首批78个完整前缀及短纠错补充16个，合计 **94个前缀、89家族** 的逐例语义审核。ThoughtTrace 私人 Reason/Reaction 未进入输入；没有复用未经当前前缀验证的 ESCA 回顾标签。

新审阅记录35个情绪、28个认知评价、12个需求目标；12个需求中有明确请求与保留推测地位的假设。10个 inferred 目标因 B 当前会改成 explicit/report 被暂扣。新增自然关系包括2个明确纠错、2个时间变化、4个撤回、2个可共存关系；4个自然撤回中仅2个请求/行动撤回已进入消费者，2个事实性陈述撤回受 G11 阻塞。没有把犹豫、不同偏好或“actually”强标为冲突。

另有7个明确标记的受控编辑案例，补充3个未定冲突、1个临时例外、1个时间变化、1个请求撤回、1个不同月份的共存关系。它们不是自然发生记录，不增加独立家族数。最终16个已准入关系为3 temporal_change、3 retract、3 coexist、3 unresolved、2 correction、1 local_exception、1 same_or_refine。见 [供给记录](SEMANTIC_REVIEW_SUPPLY.json)。所有新增标注均为 AI silver，独立真人0。

## 独立 D/C/Y 与负控制

先封存证据与60个具体候选，再锁定138条 D/C，最后在不加载 D/C 标签文件的独立步骤标注 Y。8个自然案例、12个受控变体，合计20案例、8家族。此处“独立”指分阶段、分文件、没有 Y→D/C 派生；**仍是同一个 AI 标注者，不是独立多人盲标**。

Y 为32 yes、15 no、13 conditional；每项必要前提都有 pid、来源、内容、scope、独立 satisfaction 和锁定 hash。覆盖 limits+satisfied+yes、supports+其他前提 violated+no、可行但不想接受、未知但可条件式帮助、user-actor正负例、同计划条件变化及无关编辑。`violated_pids` 全空，未使用旧 Y 联合标注字段补 C。

| 留一家族控制 | 三分类准确率 | 12组变化两端均正确 |
|---|---:|---:|
| Gold D-only | 40.0% | 0 |
| C-only | 83.3% | 4 |
| position-only | 33.3% | 0 |
| plan-only | 61.7% | 0 |
| context-only | 38.3% | 1 |
| actor-only | 50.0% | 0 |

同一家族全部原生/受控/候选共同留出，向量器仅在训练家族拟合。8种 D 签名中7种对应多个 Y，12个 user-actor yes 与7个 user-actor no均存在。C仍有较强预测力；这是合理相关性和覆盖限制，不能宣称依赖机制具有独立增益。样本很小且经过定向构造，结果仅用于开发审计。完整计数见 [D/C/Y](DCY_SUMMARY.json)、[负控制](DCY_CONTROLS.json)。

## 原生偏好与下一轮学习配置

PRISM 已从库存转成 **18,198个可消费同输入偏好组，998个用户家族，46,354个原生评分，41,027个不同分值比较**。保留真实选中分支；排除158个分支歧义、19个新 heldout 前缀、789个无不同分值比较的前缀，跳过同文/平分对。每家族权重总和为1，再在前缀、候选对内均分，不把候选对当独立用户。内容偏好与表达偏好未标注，不推断；高分正回复 NLL 行数为0。[偏好回执](PRISM_PREFERENCE_GROUPS.json)。B 专用 ranking consumer 与实际训练仍待接入。

B 的真实 `train_capability.py --plan-only` 已读取最终403行并执行原生编码、mask、分组划分和 packing：

- 专项 C-cap / C-pool：相同321 fit、82内部留出，44步；只形成配置，未训练。
- 混训 C-cap：同一角色划分，从已资格化865条回放中按家族抽取42条、32家族、5,229个监督 token；49步，未训练。

内部留出是本轮已审阅材料的开发划分，不替换原8家族诊断或20家族人评。Policy 与 PRISM 排序尚未计入这些配置；共享辅助目标也不冒充角色任务。预算数值是 B 原入口估算，不是执行授权。见三份 `PLAN_*.json`。

## B9-D1 与尚未闭合的依赖

8个 A dev 家族与 B fit/heldout 无交集；24个 X2案例两臂候选、证据逐字相同，预测臂无 Gold 状态、Y或特权理由。已写 B 入口实际查找的 `D1_DEV_CONFIRMATION.json`，仅确认数据使用与来源身份；缺省 source situation 必须保持 UNKNOWN_SOURCE。当前 B 计划185项，关系上界8中实际提供7项，第8项保留缺失说明。

截至该交付快照，未收到 B 可供独立评价的封存输出。不能报告虚构的模型分数或归因。已固定 [逐环节协议](B9_EVALUATION_PROTOCOL.json)，将保留理解、主体/时间/范围、关系、修订、条件、计划及回复落实的分母、失败与 unknown。原20家族人评不扩大。

B 的启动日志实际报 `AdmissionError: data capacity`。A 将本轮自行创建的干净 B 固定检出移到系统盘并修复 worktree 注册，数据盘可用空间恢复为5,134,397,440字节，超过入口要求的4 GiB；检出提交仍为1502f540、工作区干净。没有删除任何数据、模型或封存。已将恢复回执交给B，等待其按自身已有授权核对剩余执行预算并继续；A未重试模型调用。见 [容量恢复记录](STORAGE_RELOCATION.json)。

剩余接口问题与精确失败包已经写入 B 共享交接：inferred认识地位、needs/limits/shapes输入词汇、独立conditional Y、事实性撤回、event/time与部分scope，以及偏好消费者。A运行B代码的回执不能替代B独立语义/reader验收，因此 [契约回执](ROLE_TASK_CONTRACT_A_RECEIPT.json) 明确标为部分同意、尚未共同冻结。

## 验证与复现

修复 `v02_dev_baselines.py --help` 顶层导入 NumPy/Torch/sklearn；分析依赖在解析参数后加载。277项 NAC、419项其他NAA/RC通过；另有显式阻断可选库的 CLI 回归测试和10个新增/修改命令的help检查。原 DEV 完整CPU统计重跑 `MATCH`、差异为空。19个历史seal加原混训包/原生供给/dev接口共22个seal验证通过，未修改旧研究结果。见 [验证](VALIDATION.json)、[复现步骤](REPRODUCE.md)。

代码与数据报告提交 `3f29586744d3332ef4b8ffb68df47ed4f175a62e` 的远端 NAA CPU 已成功：NAC 277通过，其他NAA/RC 357通过、6跳过（CI没有transformers），公开盲评契约22通过；本地带依赖环境的419通过单独记录，不混为远端数量。见 [远端CI收据](CI_RECEIPT.json)。该提交全部44个公开文件已从GitHub按固定SHA读回，独立重算Git blob SHA1，与本地及远端声明全部一致，见 [回读收据](GITHUB_READBACK_RECEIPT.json)。

公开文件仅含代码、统计、协议和哈希。私有原文、私人想法、训练目标、Gold及逐例评价留在本地。此PR叠在PR126，不合并main。
