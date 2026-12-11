# NAC-Data v0.2 Semantic Revision & Action Applicability — r2

这是在 v0.1/pilot3 上建立的独立专项增量，不替换历史数据。实际私有封存 SHA-256 为 `8e13d175c92dad644bb3a0cd2967d43bffaec03a3afa7fe02d636c95fedf5dda`；B-training 仅 fit 视图为 `5c000027a1916721c261e9d7ccf6a19a571bdcd528fecdcfd8c60b5d915486ce`。编译器版本 `9ca0dde730713a431d8b8cdc6a2fb3d9fd99b650`。

## 实际规模

|对象|fit|独立 dev|
|---|---:|---:|
|去重源家族|133|8|
|前缀情境（含受控变体）|242|8|
|当前状态理解前缀|66|8|
|状态原子|194|24|
|新旧命题关系|29|7|
|具体计划候选|231|24|
|已标状态—计划关系|311|32|
|反馈对象／语义监督前缀|176|0|
|可接受／不可接受／unknown 候选|107 / 69 / 55|8 / 8 / 8|
|原生 semantic 训练/评价行|813|71|

133 个 fit 家族按来源为 ESConv 105、ThoughtTrace 16、PRISM 12。最终 8 个 dev 家族均为 PRISM。另 12 个 ESConv 候选 dev 因旧 B 资产曝光被隔离，见 DEV_EXPOSURE_AUDIT.json。32 个旧 pilot 家族包含在 133 内；多个前缀、受控变体及不同监督目标均不增加独立来源数。最终包 250 个情境中天然前缀 157、受控前缀 93；93 包含此前受控反馈上下文 87 及本轮明确有据的计划边变体 6。6 条 fit 计划边为 3 Change、3 Keep。

## 来源、合法可见性和划分

沿用已有来源条款、参与者/连通家族分组和曝光核查。最新 `r2_v01` 分配优先于旧父行上的 `fit` 字样；编译器强制核对绑定的权威 allocation 文件。曾发现旧反馈父行中 3 个家族在最新分配属于 validation，最初临时 reader 已撤回；这 3 个家族既未进入最终 fit，也未进入最终 dev。旧 B 训练历史是否已涉及它们仍待 B 查证，不能把这 3 个家族称为干净独立 dev。

ThoughtTrace 使用合法完整多轮前缀，所选助手上下文来自 gpt-oss-120b；PRISM 保留当时实际选择的单一分支，所选模型上下文来自 Mistral-7B-Instruct-v0.1。模型许可证已核对 [gpt-oss Apache-2.0](https://huggingface.co/openai/gpt-oss-120b/raw/main/LICENSE) 与 [Mistral 模型卡](https://huggingface.co/mistralai/Mistral-7B-Instruct-v0.1)。这不替代继承的数据来源许可及谱系检查。

ThoughtTrace 固定数据 revision `0420f3d8499e477098aac7771fe9c066f2340fb3`，PRISM 为 `18ab5cfb37456f4ec8cbc00212ce54cf7b1239f6`。私人 Reason/Reaction、survey、任务摘要不进入 evidence/持久用户状态；未来话轮截断。PRISM 原生评分未转移给新计划或新回复。历史助手文本仅作为未验证的对话上下文，不能升格为用户事实或事实性回复 Gold。所选用户话轮及与标注相关的助手上下文已审查；没有宣称对所有历史助手长答做事实核查。

## 标注语义

Assessment 的状态原子保留事实、自述、情绪、评价、目标、互动、限制、偏好、历史及未知，不按下游动作相关性删掉事实。当前 fit 明确有 emotion 2、appraisal 6，**need_hypothesis 暂无合格专项原子**，不能宣称完整覆盖所有 Assessment 能力。局部字段缺标不是“不存在”。

状态区分 explicit/inferred/unknown；已隔离 ESConv 候选 dev 的支持目标明确标为分析者推断，不能变成用户明确请求。每个状态包含主体、事件、时间、作用域、证据引用。关系依赖命题和范围判断，不能由时间顺序自动决定撤回。候选由 A 编写、受原文条件约束；多个可接受项允许并存，且候选集合不穷尽合理计划。

unknown 表示已审查但前提不足；unlabeled、not_applicable、pending_review 是不同 annotation_status。只有已标可接受/不可接受候选进入二元损失；未标依赖不补成 irrelevant。unknown 仍可作为显式语义输出目标。具体计划的 actor 明确为 assistant/user/third_party；动作执行、成功结果与计划适切性分开。

## 质量与适用边界

r2 是曝光隔离后的包版本，底层 schema 与编译器 r1 保持一致，fit 字节未变。新资产为单一 AI 作者的 silver，真实人评数 0。B 对原 pilot3 完成独立 AI 语义审查；修订后的整包独立 B 复验仍待回执。原生训练接口通过只证明可消费。第一轮 CPU dev 已发现计划措辞具有很强预测性，关系类别也严重偏斜。因此可用于小型诊断训练和错误分析，不能据此宣称状态—行动依赖改善帮助、长期效果或数学创新。

28 个新增天然多轮 fit 家族、复用反馈及 pilot 修订构成这批资产；不是从零重建整个 NAC-Data。其余初筛 216 家族、561 支持计划不是自动合格：本轮只将实际审查并进入封存的部分计入供给。下一批优先补同一具体计划跨条件变化、同一条件下语义接近的计划，以及纠错/共存/例外/非同一主体等稀缺关系，而不是按规划表凑数。
