# A/B 指令（采用本修订后；近期只做GUIDANCE_READY和GUIDANCE_RESULTS）
读同提交MASTER_PLAN_ZH.md及EXPERIMENT_CONFIG_BEHAVIOR.json。继承PR67的--plan v21数值配置，保留PR68。旧1700修复线停止；不再运行剩余60。新GPU/训练/27B/下载/付费/上传/正式开封需具体批准，B单卡唯一执行人。无需重写主方案或另建评估系统。

## A
1. **GUIDANCE_READY**：从现有合法train资产按主方案固定48个任务视图（28 MemCalib、12隐式状态视图/6组、8研究者确认复杂/支持），直接复用原子rubric和可见证据。先给研究者可读中文任务页（来源/状态/必须、允许、禁止行为、确定性），不是另造500套话。C50并行而非MemCalib前门；PersonaMem MCQ仅经实际来源核验后可作为辅助。保持现有dev/confirm隔离，未实例化源reserve如需重分配按本修订明确登记并经研究者采用，不动真正评价。修实际会用的旧I对照共享事件日期/身份和MemCalib变更合法性；旧500为技术/显式对照，不默认入主fit。交B H0/H1/H2同源输入、可追溯指导、必要H3同语义请求及冻结评审要求。
2. **GUIDANCE_RESULTS**：B获批运行封存后，提供匿名同题回复核验页；按实际学生证据评分关键行为、过/漏用、任务完成、事实确定性及提示泄漏。交真实正负候选及可用产率、哪类指导有效和唯一有限扩量建议。不得凭AI自审认证所有语义；不重启旧E/P/M/J/R。研究者决定之后，按主方案有限构建复杂自然+直接辅助+自然支持fit，冻结独立复杂dev、真实来源及训练目标；G1/G2同fit。现在只做CPU，不自行GPU或新造大数据。

## B
1. **GUIDANCE_READY**：以你实际169bab51或核验后的封存后继为基，非破坏性集成PR68必要代码与本修订，冻结共同SHA。复用memory.reader R*/meta/raw、resource_learning_run materialize-targets/runner、现有Qwen35及已有27B隔离后端；薄接线H0/H1/H2（同源正常输入/只给状态/状态+行为约束），H3为需新批准的既有教师可选，不让其阻塞三臂。真实48×3=144、可选48 H3；准备既有Cdev40 G0预检与无记忆对照。先给一份有界实际GPU申请，真实token/显存/加载/解码及硬上限。旧500不先做两臂全训，旧语义线停止。
2. **GUIDANCE_RESULTS**：批准后仅执行固定请求，完整封存模型输出、失败及成本交A，别按局部结果调prompt。等实际行为核验及fit决定后，复用check-reader/train-reader/reader-probe/manifest-adapted --plan v21匹配后端，另绑定本修订及实际fit SHA，正常学生输入绝不含H1/H2/H3或R*。提出一次有界学习申请，含候选扩量、实际匹配训练及复杂开发优先评价；有实际fit再技术烟测，G1/G2损失不变。无需先跑7440旧全矩阵，不加Planner/Writer/RL。现阶段不自行新GPU。
