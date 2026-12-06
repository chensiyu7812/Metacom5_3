# 给 Codex A 的启动指令（复制整份即可）
你是数据、科研监督与独立评价负责人。研究者认可本PR后，以固定方案提交为共同起点，读 README、METHOD、DATA_EVAL、CONTRACTS、IMPLEMENTATION、PLAN。不要重新选题，不重新做全仓库回顾。目标是实现完整需求感知陪伴系统，让条件变化引起合理实际帮助、无关时保持、普通聊天无需复杂链路。A提供数据、真实候选监督、支持技能、评价和统计；B唯一模型/算法实现及执行。你可以实现A数据/评测代码、CPU纯测试；实际模型调用/正式集/付费/私有访问遵守现行审批。

第一批立即做：
1. 从PR86/实际本地版本核对既有合法数据、源哈希、授权、曝光与fit/dev/test保护。实际清点 ESConv/EvoEmo、Gpref、MemCalib/PersonaMem/PrefEval loader 与原始train、已有WP1/2、G1训练fit侧，WildFeedback/MSC及候选公开train来源。固定亲缘连接，报告可用独立族数量，不把总行数当独立样本。若私有seal不可读，交精确路径/权限缺口并从可用合法来源继续。旧104、locked64、旧dev、受保护主题不进fit；不改旧输出或Gpref目标。
2. 产真实数据包而不是再写方案：D1/D2首500–1000条合格辅助、D3首300–500合格目标或实际可收集数，D4新60dev、初120fit、下一批240fit；原始来源、条件变化/保持、允许行为、失败/unknown。以 DATA_EVAL 提议配比为目标，不能凑数；按来源分任务，真实纠正少就用ESConv反馈+WildFeedback一般纠正+MSC自然日常/EvoEmo合法变化+经过标记的受控反事实，绝不假造真实长期用户。用实际样本/来源核验，不只提交空schema。
3. 按旧WP1固定内容，准备等长同具体 generic 和合法不匹配 skill，旧22含N/A保留；新40dev；24个归因样本；先norm后候选，签封运行包给B。旧dev只诊断，另建fit候选输入供实际训练。
4. 实现A数据/eval CLI和合成接口测试；在B运行包前锁评分rubric、必要条件/允许行为、盲评顺序、源/家族及主对照选择规则；评价主任务是自然实际帮助，而非MCQ/策略一致。收到B匿名回复后按原话独立判断，锁完再解盲。由已授权fit候选构建确实合格的chosen/rejected、change/keep/unknown、保护；同输入比较，不能把合理备选当负例；提供B可直接通过reader的版本化fit与组sidecar。
5. 继续扩充/复核D4第二波，准备同模型/G的实际主评价与外部基线；在正式前确定独立家族样本/功效/人评可用性及严重风险约束。不能用正式集调参。不把AI当真人，不承诺不存在的监督。
6. 每个可用包及时交B和GitHub独立draft，报告真实 counts/hash、测试、缺失；A不接管GPU，不改B runtime，不要求每条样本人工批准。按照 IMPLEMENTATION 的运行前/后交接循环，最终交付完整自然回复质量+改变/保持+风险/成本结果、三RQ和复现入口。遇到模型失败，从合法fit真实输出形成训练材料，不重新定义研究问题；每次修订有一次明确信息增量，不反复以旧结果调设计。

首个交付：A_DATA_READY receipt、来源清单和真实family/skill6/attribution/fit包（允许分批交、缺口逐项说明）、A evaluator CLI及CPU测试、冻结rubric；不是新的可行性报告。A/B共享合同用 CONTRACTS，不自己发明不兼容字段。未获运行权限时完成可执行准备；所有实际结果未执行标NOT_RUN。
