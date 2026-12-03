# 本轮范围内的文献差异核对

2026-12-03，核对官方论文页面及对应摘要版本；不是全文复现实验，也不引入新数据下载。下表只解释已有对照的必要性，没有增加研究模块。

|已核对来源|与当前材料有关的已有工作|本轮使用边界|
|---|---|---|
|[Memory Trust Gap v2](https://arxiv.org/abs/2609.01852v2)|旧证据依赖；来源、时间和位置等呈现因素，元数据收益随模型规模不同|R0/R1必须同源同序，未知时间不造；不能把表示收益直接归为参数学习。v2不能沿用旧v1摘要结论|
|[MEME v3](https://arxiv.org/abs/2605.12477v3)|多实体与持续变化、缺失与依赖级联等任务|支持把状态与最终行为分测；不把静态选择题等同长期记忆维护|
|[STALE](https://arxiv.org/abs/2605.06527)|状态识别、错误前提及建议适配|借鉴独立合成机制；官方评价实例不训练，完整历史与8k适配协议不混|
|[MemCalib v3](https://arxiv.org/abs/2609.24259v3)|过用/不足使用、适用性及反事实贡献|复用现有原任务标签；不声称复现其RL方法，不跨任务传播金标|
|[PACMI](https://arxiv.org/abs/2610.05732)|来源与依赖支持的状态维护|记录来源和适用范围；本轮未实现在线来源图|
|[TEPA v2](https://arxiv.org/abs/2608.07429v2)|旧状态撤销与更新|“更多历史”不保证状态正确，也不是简单最后一条胜出；未新增该系统|
|[StateGraph v1](https://arxiv.org/abs/2611.02912v1)|状态变化的依赖后果及局部修订|依赖条件失效与直接文本冲突分开；不新建在线图架构|
|[Memadapter: Counterfactual Adaptation Against Memory-induced Sycophancy v2](https://arxiv.org/abs/2610.05162v2)|反事实适配、上下文反思与证据推理|属于已有推理能力参照；多次调用成本不能藏进单次Generator成本|

同名区分：上述Memadapter不是 [Fast Alignment across Agent Memory Paradigms via Generative Subgraph Retrieval](https://arxiv.org/abs/2602.08369)。引用、仓库和方法身份不能混用。既有RAFT等抗干扰SFT工作继续作为普通学习对照依据，不宣称普通SFT或排序损失本身首次原创。

实际交付是已封存数据和共同接口；这些文献核对没有成为开工或CPU编译的前置门槛。
