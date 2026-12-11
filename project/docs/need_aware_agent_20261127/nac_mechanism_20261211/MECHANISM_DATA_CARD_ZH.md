# NAC-Data v0.2 mechanism pilot1-r3 数据卡

**已封存 32 个合法 fit 家族的专项监督小包。** 它是独立增量版本，不修改或重新发布 v0.1。当前资格为单一 AI 作者源证据审阅及第二遍复核的银标；独立语义验收、真人评审和训练尚未发生。私有 `pilot1`、`pilot2` 保留审计，最终使用 `pilot3`，各版不可拼接。

## 来源与实际供给

从 v0.1 的 561 条已准入支持计划中，先筛出原生 ESConv fit 前缀：240 条、216 家族。每家族选最长已合法准入前缀，对家族 hash 排序后的前 40 家族作有目的的机制覆盖选择，保留 32；不是随机总体质量估计。来源为原生人类支持对话，含角色扮演／指导条件，不冒称真实长期陪伴用户。没有读取 E1 输出；ATTR/GEVAL 回复未进入训练输入或目标。

32 个原父行、原输入及原目标分别绑定 hash；输入必须与父行非 system 消息逐字一致。家族及保守 source component 与 v0.1 验证分区和既有 forbidden 清单隔离。既有 source graph 的边界继承，不宣称它证明所有公开语料永无隐性近重复。

|专项监督|实际数量|可学内容及限制|
|---|---:|---|
|状态—计划关联|32 前缀，65 个状态／未知记录（33 源支持、32 未知），136 个具体候选计划|候选行为依赖哪个状态或缺失前提；不是已观测真实效用|
|可接受集合|68 个 acceptable、37 个 unacceptable、31 个 unresolved|同一输入允许多个合理行动；集合非穷尽。105 条已知二元 admissibility 视图，未知不当负例|
|行为计划目标|32 个语义 reader 行|具体动作、必要目标、禁止动作及现实前提；不是 136 条独立人类样本|
|修订|14 条，来自 12 个家族|纠正指代／解释、目标替代、局部范围、保持未知、偏好保持、时间状态和当前请求结束；不等于 14 条完整记忆写入 gold|
|自然历史适用性|64 项|necessary 31、optional 21、irrelevant 3、invalid-for-current-task 9、unknown 0；按具体命题和当前用途解释|
|受控计划 Change/Keep|6 边、5 家族：Change 3、Keep 3|旧具体计划在编辑后是否仍可接受；没有训练回复配对，没有要求文本／价值分数相同|
|同输入最终回复偏好对|新增 0|不把多种可接受计划互相排序；v0.1 原有合格对仍为 3|
|真实最终回复 Change/Keep|新增 0|本轮仅计划级关系，不能直接喂给 B 的回复 group 损失|
|真人评价|0|已准备 20 家族、两份独立候选顺序、40 份家族表；尚未收回评分|

14 条修订中有些“之前状态”是待纠正的可能解释，而非模型实际输出；均有 `prior_state_observed=false` 和范围说明。不能据此计算预测状态更新准确率。撤回当前继续建议的需求不等于删除用户长期目标；局部失败不删除一般偏好。完整持久事实撤回、跨会话冲突、真实自然反馈链仍缺。

## 质量审查得到的具体修正

第二遍审查将一项与已知条件冲突的计划从 unresolved 改为 unacceptable；删除“有保证的结果”与“可行性未知”的混淆；把历史情绪描述限制在过去时间；把并非对所有行动必要的历史降为 optional。随后增加 8 个范围敏感候选，区分未来意向与完成、当前状态与过去状态、支付渠道、接入时效以及局部尝试失败与全局禁止。没有为维持标签比例而保留错误标签。

最后复核区分“外部事实真值未知”和“历史用途未知”：三项原 unknown 分别改为一个必要条件、两个可用但非必要观点；没有为了类别配额制造 unknown。因此本批历史适用性 unknown 覆盖为 0，需要在新合法来源中补齐。全部 9 个失效标签明确限定被禁止沿用的命题范围，不把整段历史自动删去；另补一条直接约束以纠正计划依赖关联。

仍有局限：多数候选是作者构造，明显负例和措辞线索依然存在；两个 acceptable 不证明质量相等；未知可行性的方案不代表可以作为无条件建议输出。源证据引用存在不等于语义蕴含正确。当前结构检查通过不等于监督定义已经获得独立区分效度，扩大规模应等人工试标和 B 复核。

对于历史反馈，205 条未审关系中，本轮审查 6 条、4 个原生反应单元／4 家族：4 条确认但收窄范围，1 条收窄为认可加澄清，1 条从执行接受纠正为感谢／正面评价。三个变体对应同一个原生反应，不能计三个独立反馈。余 199 条待审，其中 1 条缺可绑定的 semantic-write 父行；没有生成整行替换或策略奖励。[审查收据](FEEDBACK_AUDIT_RECEIPT.json)

## 使用与验收边界

`fit.private.jsonl` 为 32 条语义 JSON 目标；`reader_fit.private.jsonl` 通过现有 A→B reader schema。`masked_admissibility` 是已知候选视图，`plan_edges` 是独立 sidecar；当前 B 通用 SFT 可读取 JSON，但不会因此自动实现候选判别损失、决策加权或计划边损失。真实 B 接收、特殊目标实现及模型训练状态分别记录。

复用时按 `parent_fit_id` 和来源家族去重／控制权重；不能简单把 32 个父计划及其新目标当新增独立家族重复扩充。B 训练导出仅含 fit、reader、计划边、空 groups、分区及收据；不含人工表映射、开发 gold、ATTR 回复或逐例评分。

CPU 构建入口：

```bash
PYTHONPATH=project/src python project/scripts/need_aware/adaptive_v1/a/mechanism_pilot.py \
  --inputs PRIVATE/nac_mechanism_a --parent PRIVATE/nac_data_a/r2_v01 \
  --protected PRIVATE/forbidden_families.private.txt \
  --annotations pilot32_annotations.r3.private.json \
  --version NAC-Data-v0.2-mechanism-pilot1-r3 --out PRIVATE/new_pilot
```

程序不创造语义标签，不调用模型；拒绝父行变化、输入改写、跨分区家族、未知被写成 acceptable 及强制表面保持。来源授权沿用 v0.1，原文与标签不公开。[质量收据](PILOT_QUALITY_RECEIPT.json) 与 [私有索引](PRIVATE_ARTIFACTS.json) 给出可核查 hash。
