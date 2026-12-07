# Codex A M1b：恢复曝光隔离与自然监督增量

按研究者提供的[PR87恢复记录](https://github.com/chensiyu7812/Metacom5_3/pull/87#issuecomment-7469514470)核查旧60来源及其连接组件；接续PR88/89，不改原封存，也不重新选择研究路线。模型／GPU／训练／正式测试仍未执行。M1尚在推进。

## 核查与修正

恢复的ESConv18来源全部匹配固定数据版本。已签封524条训练（519辅助＋5自然目标）无重叠，原包与SHA保留。原294候选运行包有4个家族命中：候选fit中的esconv_0064、esconv_0687，候选dev中的esconv_0263、esconv_0669；已先在PR87通知B隔离。私有自然目标候选池另有9个既有fit来源命中，共移除13条未准入候选及13份历史。18个来源家族统一locked，所有原文件留存。

核查继承534个禁止owner与新18来源的并集552项，旧／新训练包均无命中。835个已读来源全部属于旧版与v1.5共同train且非EvoEmo重叠，额外差集为0；只核查元数据，不重开test正文。新inventory入口显式要求两份split manifest。对可用835来源做规范化token-5gram Jaccard≥0.85的保守近重复隔离检查，新增连接0；该有限检查不证明不存在任何语义近重复。

修正版保留234个fit、56个dev原生候选，以及12条受控dev变体，共302运行输入。6个已审核change/keep组未命中；36条原逻辑请求与修正版输入SHA逐条一致，继续复用原请求包。新包内的exposure_check明确登记检查范围，不声称已知所有未记录曝光。保持原划分，不按结果补位。

WildFeedback官方同revision的user_preference文件已核验：24,070行、12,368个original_idx。30个恢复key与原行坐标全部匹配；720行筛查窗口对应387个原始key，逐例判读与prior screening/contact分别标识。完整旧datasets-server窗口响应尚无副本，因此记录为30个锚点一致下的保守接触登记。以history.User/Agent输入前缀关联已有偏好配置：17,154/20,281行能匹配原始key；直接曝光命中665行，连接闭包扩至1,253行；3,127行关联未明，仍不准入。按原始key选最长完整历史，四行含缺失User值（涉及3个key），保留缺失记录，不拼接或补写原话。

MSC仅解析官方session2/3/4的train成员以核查来源元数据：12个key在session3坐标全部匹配，跨session共26条关联记录；未打开test/valid。更早62家族表在本机指定文件名与可访问Pages搜索中未找到，保持unresolved；MSC新fit/dev准入pending，其它来源继续建设。没有把代码许可自动当数据许可。

## 实际自然监督增量

本批完整阅读16个合法fit前缀及原生目标，3准入、9失败、4unknown。新增可用目标为准确承接学业压力、条件式核查失业预案、回应分手后能否独立恢复；没有改写原文。个人经历冒充、主体错误、忽略危险表达和帮助不足等未进入训练；未核验的时效事实保留unknown。该短前缀便利批不代表总体质量比例。

累计40项来源审查：8准入、22失败、10unknown。新训练包为**527条／40来源家族：519原子辅助＋8条自然回复**。独立真人审查0，真实同输入负例0、成组训练信号0；不得将519辅助充抵300–500自然目标要求。接下来扩展真实支持／实用帮助切点、条件变化和保持组，并完成Skill六臂所需材料。

## B交接与验收

[A_DATA_READY.json](A_DATA_READY.json)提供实际计数、所有manifest SHA、源码提交及验收哈希。规范共享根run ID仍为`20261207/nac_a_v1`：

- `for_b_runtime_m1b`取代旧运行候选包，包含host-only曝光排除表。禁止把表中的family/source/split作为模型特征。
- `for_b_train_m1b`是扩充至527条的新训练包；原`for_b_train_m0`不含已知重叠，可继续保留复现。
- `for_b_requests_m1a_final`的36条请求原样复用；本地`OVERLAP_M1B_TRAIN_REQUESTS.private.json`记录逐条哈希核验。

本地58项测试通过，11个CPU CLI帮助入口通过。B原生reader实际编码527/527，超限0，序列p50/p95/max=555/1094/1105；这是CPU编码验收，不是训练预算授权。PR88/89的NAA及PM两项远端CI均已通过，本PR的CI另行核验。B签收仍待返回。

来源恢复过程保留两次失败：首次发现原始User缺失；第二次签封发现合法JSON字符串的Unicode分隔符被Python splitlines误拆。修复为按LF读取JSONL并加回归测试，成功版本为`recovered_sources_m1b_v3`，早期目录和失败凭证均保留。所有共享包均已验证manifest，无私人原文、评分或训练目标上传GitHub。
