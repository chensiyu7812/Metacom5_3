# Codex A M1a：原文需求、受控变化／保持与来源扩充

基于研究者固定采用的 PR87 `a6612fdbb1c83b4225f6732280298dd5e512fe2e`，接续 PR88 的真实训练首包。本批把原文需求审核落实为可执行的版本化数据更新，保留 M0 全部文件。**M1及完整NAC v1仍未完成；没有新模型调用、训练、GPU或正式测试。**

## 本批实物与边界

先读8个dev来源的完整合法输入，再编写来源需求；未读取这8例的原生候选回复或B输出。6例需求可核验，2例因医疗事实或安全语境待审而标partial。这是Codex A的AI来源审查，不是独立真人标注，也不能证明模型能完成任务。

围绕6例逐项编写12条受控输入：6个明确的当前请求／准备度变化，6个无关物品偏好的保持条件。每族为原生输入＋change＋keep，共18输入、6组。编辑内容与原文、审核身份、理由、输入SHA、比较行为和允许答法均保留在A-only文件；新增句子明示为controlled_variant，不冒称真实用户反馈。未修改历史、owner、cutoff和划分，未引入假想的用户完成行动。

运行包共有306行：M0的294项＋本批12变体。只有18项具有verified norm，生成两路径L0/L1MK的36条逻辑准备请求；52项dev原生输入缺少完整norm而未准入。另有2个预分配dev家族没有满足原定切点条件，仍不补位。因此这里不是60家族完整评价，更不是36次模型运行。

旧60筛查坐标仍未补齐，6组的原始来源曝光状态仍为unresolved。它们可供B做CPU接口与预算准备，不能声明独立未曝光测试。M0的524条训练目标原字节不变；这批dev变体及未审原生目标没有进入fit。技能六臂、新40家族、24例归因、D3扩充和正式结果仍有缺口。

## 代码与验收

新增`review_norms.py --bundle --reviews [--variants] --out`，其输入必须为已签封包。review绑定原始runtime SHA；变体继承已核验原生锚点的家族，不能通过override改family／split。引用必须在合法历史或本条current内。仅有来源norm不能把skill6／归因／多轮控制升级为verified。新目录输出、manifest最后写，旧包不覆盖。

本地51项通过：44项NAC＋7项Gpref回归，0失败／错误／跳过；9个CLI帮助入口均通过。新增检查包含原文篡改、越界引用、技能准入冒充、跨家族变体拒绝、同族change/keep及匿名准备请求。CI工作流已使用`test_nac_a_*.py`，会纳入新增测试。远端CI另见PR验收，不用本地结果代替。

接收包位于规范共享根的run ID `20261207/nac_a_v1`：

- `for_b_runtime_m1a`：306行运行输入、host索引、原有合法历史与接口文件。没有norm、受控标签、候选答案或评分。
- `for_b_requests_m1a_final`：36条逻辑请求，actual_model_status=NOT_RUN，run_authorized=false。B需按原生渲染计算物理请求、tokens与完整成本；READY不是运行授权。
- `for_b_train_m0`：继续使用原524条训练首包，SHA见[A_DATA_READY.json](A_DATA_READY.json)。

完整SHA、生成代码提交和测试XML哈希在上述receipt。B应按manifest只读校验，并返回明确accepted/rejected及reader/mock receipt；尚未收到B签收。

## 真实公开来源准备

[WildFeedback官方固定版本](https://huggingface.co/datasets/microsoft/WildFeedback/tree/8b1a3e530b949d6aacfad6ba8912e209a05bc846)已下载并核验175,852,867字节与官方LFS SHA。其card为ODC-By，要求保留归属；本次仅将计数和哈希公开。20,281条记录经实际结构验证，按规范化完整输入／足够长的共享前缀连接为14,099个组件。组件数不是独立用户数；发布配置缺少跨会话owner坐标，来源为released_unsplit，也未清除旧筛查曝光。preferred可能由模型生成，因此训练目标与偏好对准入均为0。自动闭包不代替原文近重复和语义审查。

[MSC官方项目](https://parl.ai/projects/msc/)的数据压缩包核验为51,116,516字节、固定msc_v0.1 SHA。只读取压缩包目录元数据：33个文件、6个名称为train.txt的候选成员。未打开任何成员正文、test／valid、全局persona或摘要。压缩包与项目页未找到明确数据许可，训练准入暂为0；ParlAI代码许可不自动当作数据许可。

新增`audit_public_sources.py --source-root --out`可重验文件、生成私有来源索引与签封receipt；它不自动给来源分配fit身份。后续继续实际来源审查、D3自然目标扩充、技能公平对照，以及严重风险／完整成本／评审一致性实现。完整NAC目标和已有运行授权边界保持不变。
