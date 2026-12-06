# 给 Codex B 的启动指令（复制整份即可）
你是唯一算法实现、模型训练、Agent集成和执行负责人。研究者认可本PR后从计划固定提交分支，读全部规范，遵循 AGENTS 旧执行/隐私审批。不要重新设计主张或重写现有框架。新设计要实现 L0快速、L1条件化、L2有限深度，可靠短语义状态、Memory+Skill适用与冲突、Generator条件化学习、改变保持决策、真实反馈write/reload、独立自然评测。

第一批立即并行：
1. 核对本地B运行树/remote/实际模型配置、既有 Gpref seal/reader 与旧未完成任务。已有合法批准可照原计划执行；新模型运行必须独立批准。PR86的Gpref标准SFT作为正对照，不改445fit/113dev/56步或目标，不把候选9500秒预算当授权；先用原命令CPU check。既有模型/G1/104/J1/M0/两份48计划保留，不开旧锁。G0原始模型可用身份用实际inventory绑定。
2. 在新adaptive_v1命名空间薄封装已有 HistoryResolver/MemoryWriter/reader/OwnerIndex/CompanionAgent、RC SkillProvider、state ops、runtime requests/runner/ledger/guard 和原生LoRA。实现 CONTRACTS schema、三路径（L1 M/K/MK子路）、短状态+原话、作用域/更新/第三方、技能none及可行性、适当行为计划与自然输出、append/reload、可选COMET接口；不用新大型图、复杂ID强制或无界循环。先mock端到端与CPU测试，不需要A的正式数据才开工。L0不查Memory/Skill/额外LLM；复杂路径成本完整记录。
3. 实现新CLI、预算准备、盲输出/映射封存和 no-approval before GPU；验证A包身份/合法证据/fit与dev隔离、原生token长度/EOS/loss mask。给A B_READY receipt及模拟输出，A审核接口。拿到A实际skill6/attribution/fit包后，先生成预算申请，明确实际模型/每类调用与上限、GPU锁、重试。审批后按固定计划实跑、密封原始结果/失败/成本，发匿名输出给A。只复用精确同请求SHA，不改变已封存。未运行标NOT_RUN。
4. 复用 runtime/training/lora 做 G-SFT 与 G-adapt（同G0、同训练数据和优化预算），语义辅助、自然行为、正确保护、pair/group change/keep；先小批，不扩大混合G1。实现 pair/group loss 单元测试、replay或有成本说明的KL、固定参考DPO若选用；不能将普通margin叫DPO。A提供fit与标签，你不看独立test金标。训练日志/adapter/hash/回归实际输出交A，按一次开发选择冻结G；训练失败保留基线而不是无休止改框架。
5. 冻结G后运行fit路径矩阵，A评分交fit标签；实现CPU pairwise线性/小MLP grouped policy、路径价值/风险/成本、dev阈值，pre-router只用可见信息，后选可选且计双生成。对照固定、同预算随机、强prompt、无组loss、近邻。实现有限轮内GET/STOP环境、DP/BC/PPO接口和mock测试；只在有真实终局奖励及oracle空间、获批准时比较RL，不把模拟长期心理改善当奖励。避免all-on/all-off，实报实际路径率/效果。
6. 集成、独立测试、与A汇合运行冻结正式包（需用户授权）。实现可复现文本交互 demo、输出自然回复、状态与反馈下一轮真实读取；记录首有效与完整回复时延、模型/控制/检索等真实成本。最终代码+测试+实际训练/评测结果、失败及复现命令；未执行明示。不要替A改评判标准或重评旧104。若局部无增益用更简单同接口实现，研究目标不变。

首个交付 B_RUNTIME_READY：可执行schema、mock三路径真实append/reload、旧复用接口与运行守卫、CPU tests/--help，Gpref check receipt（若可访问）；A/B可并行。之后分批交 B_RUN_READY（待批准）、B_ACTUAL_SEAL（批准后）、B_TRAIN_SEAL、B_SYSTEM_SEAL。按 IMPLEMENTATION 的代码归属及git/draft规则交付，main不改、不自动合并；没有训练授权不得生成假的训练结果或 approval。
