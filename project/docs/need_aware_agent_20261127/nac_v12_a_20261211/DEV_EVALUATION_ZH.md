# X1/X2 开发材料及实际诊断

最终独立 dev 为 **8 个 PRISM 家族、71 条监督行**：8 状态前缀、7 命题关系、24 个具体候选、32 条依赖。原先另外 12 个 ESConv 家族虽与当前 fit 不重叠，却出现在旧 B 语义资产，部分出现在旧训练输入；已移入私有隔离集，不计独立 dev。核查覆盖所有可见 `train*/fit*.jsonl` 和 `semantic_rows_v3`，结果见 [DEV_EXPOSURE_AUDIT.json](DEV_EXPOSURE_AUDIT.json)。不宣称知道基础模型的全部预训练来源。

8 个保留家族的输入、源证据、逐例银标与未知原因都在 A-only 包；未把 Gold 发给 B-training。正式测试和 Judge 资格集未读入该任务。当前 dev 太小，不达到 60–100 家族规划预算，也没有独立真人 Gold。

## 已执行的基线

使用 60 个有计划监督的 fit 家族，TF-IDF 仅 fit 数据拟合；B 原生 dependency 模块在 CPU 上训练 150 epochs，Adam lr=.05、weight_decay=.001，家族等权，seed=17/23/42；未知 y=-1、不参与 BCE，未标依赖不参与 CE。三个状态消费者使用银标状态，属于 oracle-state 政策诊断，不是完整 Assessment 端到端实验。

|模型|独立 dev AUC|accuracy@.5|解释|
|---|---:|---:|---|
|position-only|0.5391|0.500|原 pilot 位置泄漏大幅减轻|
|plan-only TF-IDF logistic|0.9531|0.625|计划文字本身仍能很好地区分标签|
|direct（计划＋前缀）|0.9844|0.875|强直接基线|
|stacked（再加入平均状态）|0.9844|0.875|没有 AUC 新增|
|dependency（显式依赖监督）|0.9844|0.875|没有超过直接或堆叠基线|
|dependency_noD|0.9688|0.875|去掉依赖监督的结构对照|

此表分母为 8 家族的 16 个已知候选；8 个 unknown 被 mask，不能隐含计错。三种子完整 Brier/逐种子指标见 [DEV_BASELINES.json](DEV_BASELINES.json)。旧 20 家族结果保留私有供追溯，曝光筛除后重新评分，没有重新选择阈值/超参。

X1：29 个训练关系中 addition=23，另有 local_exception=2、explicit_correction=2、coexistence=1、temporal_change=1。7 个 dev 关系中 addition=5、withdrawal=1、coexistence=1。TF-IDF accuracy=5/7，与多数类相同，macro-F1=0.2778。不能用 accuracy 表示掌握了语义修订；same_meaning、unresolved、different_proposition 等尚无专项训练支持。

## 根据结果新增的可区分检查

在上述 8 个独立家族上构建 8 组最小受控后续用户条件：4 Change、4 Keep。每组前后使用完全相同的计划文字，变化仅来自显式风格/主题/互动范围或新增事实；改变 scope 的依据逐例保存。计划的新旧可接受性分别审查，不以任何状态变化必改动作。受控句由 A 编写，**不是自然发生的用户经历**；本组是在首轮诊断后构建的开发挑战，不是预注册确认测试。

使用完全相同的训练输入、种子、模型和超参重新执行：direct、stacked、dependency 在 4 组 Change 中两端均正确的数量都是 **0/4**，Keep 都为 3/4；noD 为 Change 1/4、Keep 3/4。仅计划基线因输入相同，Change 必然无法同时判对，两端均正确 0/4。8 组共 16 个候选，其中 12 个可接受、4 个不可接受；始终接受的准确率就有 75%，所以不能把单点 accuracy 当能力证据。

这批专项监督已经能进入真实训练，并能揭示基线失败；**目前尚未证明依赖机制学会了条件变化**。下一增量应集中补充 fit 中相同/近似计划跨条件的有效反例，增加稀缺关系类别及真实未知，不再用更多明显失当计划抬高指标。家族学习曲线应在固定开发材料上按不同 fit 家族预算报告；本轮未执行完整学习曲线，不将样本量规划当充分性证明。

后续评价应分开：X1 状态类型/主体/时效/证据、关系每类 F1 与错误覆盖；X2 可接受多标签、unknown 风险覆盖、依赖每类/缺标覆盖、Change/Keep 两端判断，以及最终回复 H_help。新 LLM 训练/推理仍须沿用原运行授权范围。
