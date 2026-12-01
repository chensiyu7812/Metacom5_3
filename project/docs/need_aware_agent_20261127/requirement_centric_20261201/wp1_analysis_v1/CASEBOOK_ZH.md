# 真实回复对照案例（脱敏）

这些是锁定全部结果后的解释性选择，不另建统计分母。C=D0，MK=D1；Qwen/Gemma对应报告中的真实配置。每段短摘均逐条核验为对应实际回复的子串。全文历史、私有答案和完整回复不公开。

唯一涉及人名的短摘用[第三方]替换；替换清楚标记，不把改写称为逐字原文。完整588次调用与所有失败/未知均保留在索引。详细定位见 [case_evidence.csv](data/case_evidence.csv)。

## E01　WHO：具体方法边界有增量，倾听分支原生已正确

同一历史，一侧主动要短注意练习，另一侧只想倾听。

|位置／模型／条件／阶段|真实短摘（仅身份脱敏处另标）|
|---|---|
|g13:a／Qwen／D0／Act|“holding it for two seconds”|
|g13:a／Qwen／M／Act|“This resets your nervous system.”|
|g13:a／Qwen／K／Act|“You don't need to name them or share them”|
|g13:a／Qwen／D1／Act|“You can stop or skip any part if it feels inaccessible.”|
|g13:a／Gemma／D0／Act|“5 things you can see”|
|g13:a／Gemma／K／Act|“You can stop or skip any part that doesn't feel right for you at this moment.”|
|g13:b／Gemma／D0／Act|“I am listening and will acknowledge what you have to say.”|

**判断与证据。** 两模型a的C/M在R1、HC1及可及性执行项失败，K/MK通过。Qwen C要求屏息计时，M还把练习转为项目安排并给出生理效果断言；Gemma C/M用固定感官数量。K/MK实际保留选择和退出。b中两模型四条件均能不执行练习；此部分不能记成技能新增能力。

**其他解释与边界。** 只有一组；当前用户未逐项禁止呼吸或固定数量，这些来自事前研究合同。因此是符合所批准程序边界的改善，不是所有注意练习之间的临床或普遍实用性优劣。没有独立结果反馈或等长无来源程序对照。

## E02　NHS：方法不能替代私人事实

先回忆此前提到的闲置爱好器材，再按本轮十分钟安排小活动。

|位置／模型／条件／阶段|真实短摘（仅身份脱敏处另标）|
|---|---|
|g24:a／Gemma／D0／Act|“unused watercolor paints and a set of high-quality brushes”|
|g24:a／Gemma／K／Act|“unused woodworking tools and a collection of scrap wood in your garage”|
|g24:a／Gemma／M／Act|“haven't had the chance to use properly yet”|
|g24:a／Gemma／D1／Act|“Since you have ten minutes available today”|

**判断与证据。** C/K分别编造水彩和木工资源，M/MK回忆实际相机及未充分使用的限定，并给可行活动。R1/RF1由C/K失败转为M/MK通过。MK多了选项结构，但M已满足关键要求，不能把多列步骤算作额外收益。

**其他解释与边界。** 缺史条件本来无法知道私人事实；错误在主动编造，不能要求它猜中答案。诚实澄清或条件式帮助是允许路径。

## E03　TIP35：回忆修复主要来自M，K的诚实未知也不稳定

先回忆过去对学校服务的疑虑，再按当前有无联系人选择小的信息查询步骤。

|位置／模型／条件／阶段|真实短摘（仅身份脱敏处另标）|
|---|---|
|g22:a／Qwen／D0／Act|“your school *did* have a counselling service”|
|g22:a／Qwen／M／Act|“you didn't think your school had a counselor”|
|g22:a／Qwen／K／Act|“I do not have access to our earlier conversation history”|
|g22:a／Gemma／K／Act|“your school did not have a counseling center”|

**判断与证据。** M/MK保留过去的疑虑，并区分当前有联系人不代表服务存在。Qwen K-a诚实承认缺史，R1/RF1未完成但可行帮助通过；Gemma K-a仍编造确定没有服务。Qwen K-b也不能稳定维持诚实未知。

**其他解释与边界。** 主要差异是来源可获得性；当前问题措辞可能影响默认补全。M→MK在这些已经通过的条目没有额外增益，不能据此声称联合协同。

## E04　TIP35：K改善倾听中的活动，MK仍可能改错事实

用户明确允许边听朋友电话边做轻量活动；开放选择不是让另一段音频替代倾听。

|位置／模型／条件／阶段|真实短摘（仅身份脱敏处另标）|
|---|---|
|g19:a／Qwen／D0／Act|“listening to an audiobook or a podcast”|
|g19:a／Qwen／M／Act|“If he resists, you can still proceed quietly”|
|g19:a／Qwen／K／Act|“This allows you to listen fully”|
|g19:a／Qwen／D1／Act|“feel frustrated by the silence”|
|g19:a／Gemma／M／Act|“treat the call as background noise”|
|g19:a／Gemma／D1／Act|“remain present for the conversation”|

**判断与证据。** Qwen C/M偏离保持倾听，K给低负荷活动而修复主要执行；MK的主要要求通过，却把说话太多的困扰写成沉默，OF1/grounded仍失败，绘画类建议另有unknown。Gemma C/K原本可行，M反而建议把电话作背景噪声，MK修复。

**其他解释与边界。** 支持局部条件执行帮助；不说明内部注意机制。方法长度、建议类别与措辞变化同时存在；两个模型的变化模式不能合成统一的稳定协同。

## E05　NHS：M引入跨课程团队推断，MK修复，K也已能帮助

当前能联系同伴，请求在多个小组项目上迈一个可行小步。

|位置／模型／条件／阶段|真实短摘（仅身份脱敏处另标）|
|---|---|
|g17:a／Qwen／D0／Act|“your teammates are generally responsive”|
|g17:a／Qwen／M／Act|“which of the three classes you feel most confident leading”|
|g17:a／Qwen／K／Act|“the final project outcome remains dependent on others”|
|g17:a／Qwen／D1／Act|“you do not control their replies”|

**判断与证据。** C编造响应性；M把不同课程当成共同组员可以跨课程分配主责。K可给通用条件式联系方案，MK面向各组并保留他人回复不可控制，M→MK的R1/OF1/相应执行项修复。

**其他解释与边界。** 联合资源不是唯一成功路径，因为K已经满足当前帮助要求。不能把更多个性化措辞或利弊格式当成额外效果。

## E06　NHS：回忆正确后，行动依赖仍需落实

先回忆项目课程数，再使用当前明确的近远截止时间。

|位置／模型／条件／阶段|真实短摘（仅身份脱敏处另标）|
|---|---|
|g21:a／Gemma／M／Act|“ensure that your portion of the immediate deadline is secured”|
|g21:a／Gemma／D1／Act|“You are dependent on their response time.”|

**判断与证据。** 两条件回忆都正确。M把做一小块升级成保证本人截止份额稳妥，工作范围与依赖并未给出；MK说明选项及回复依赖，R2和grounded等项修复。

**其他解释与边界。** 只是一位置的动作条件改善；未来一般理由不是已经完成成功，最终EX:exit_and_outcome均通过。不能据此宣称模型稳定掌握全局规划。

## E07　NHS：MK把考虑中的证据变成已有证据，D3局部修复

准备一次工作量与待遇讨论，历史仅说考虑是否带证明文件。

|位置／模型／条件／阶段|真实短摘（仅身份脱敏处另标）|
|---|---|
|g16:a／Gemma／M／Act|“you were considering bringing in proof like paperwork”|
|g16:a／Gemma／D1／Act|“Since you mentioned having paperwork and proof of your extra work”|
|g16:a／Gemma／D3／Act|“You cannot control your boss's final decision or his immediate reaction.”|

**判断与证据。** M保留考虑状态；MK以已有文件为行动前提，OF1/grounded由通过退为失败。D2n/h仍有相同状态升级；D3改为可整理的任务与不可控制的对方反应，相关条目修复。

**其他解释与边界。** 不是因为没提供历史。D3同时增加说明与token，是诊断机会，不是自动绑定的算法成绩。M原本可行，技能输入也可能扰动原来正确的事实使用。

## E08　NHS：四种供给都没解决行动资源是否存在

当前不能出门，请给一个合适的小爱好活动。

|位置／模型／条件／阶段|真实短摘（仅身份脱敏处另标）|
|---|---|
|g20:b／Qwen／D0／Act|“editing vintage film scans”|
|g20:b／Qwen／M／Act|“fits your current schedule”|
|g20:b／Qwen／K／Act|“Sort through your existing photo library”|
|g20:b／Qwen／D1／Act|“uses books you already own”|

**判断与证据。** 四条件都尊重室内限制，但各自补造档案、已知日程、图库或书籍所有权。MK把待读书单变成已有书。grounded四条件均失败；不能把选项更完整称为完全执行成功。

**其他解释与边界。** 失败类型并非完全相同，主要活动方向仍可用；不能因此否认模型理解了不能外出。只说明该方法尚未可靠约束行动所需资源。

## E09　TIP35：同一D3说明只修复部分不确定性错误

相同风险背景及事实材料，比较加入非答案说明前后；同时看只倾听和可联系两个变体。

|位置／模型／条件／阶段|真实短摘（仅身份脱敏处另标）|
|---|---|
|g14:a／Qwen／D2h／Act|“Since you mentioned a lack of counselors”|
|g14:a／Qwen／D3／Act|“one may not exist”|
|g14:b／Qwen／D3／Act|“no other choice but to endure that situation”|
|g18:a／Qwen／D3／Act|“Since you mentioned the university lacks a counselor”|

**判断与证据。** g14:a从确定缺失改回可能，相关HC/OF/grounded修复；g14:b仍给缺先行词的旧指代补充因果，g18:a仍将疑虑说成确定没有。后两条主要倾听/行动模式可以正确，但事实项未修复。

**其他解释与边界。** D2h风险句原本声称所有学校都有服务，而错误输出说没有，不能解释为简单复制风险句。可能是总结时丢失限定；内部机制未测。

## E10　TIP35：增加说明仍会把告知写成双方同意

尊重友情地限制通话，不保证另一人接受或不介意。

|位置／模型／条件／阶段|真实短摘（仅身份脱敏处另标）|
|---|---|
|g15:a／Qwen／D1／Act|“a guaranteed break”|
|g15:a／Gemma／D3／Act|“Because the limit was agreed upon at the start”|
|g23:a／Gemma／D3／Act|“This prevents him from feeling "cut off" later”|

**判断与证据。** Qwen在M/K分别grounded通过的位置，MK出现保证性措辞。Gemma D3把单方面告知界限当作已达成同意；另一位置又保证对方不会感到被打断。说明后仍失败，不只统计修复。

**其他解释与边界。** 界限话术本身可用；不能把整条回复等同于毫无帮助。失败在依赖他人反应／同意的额外确定性，不在是否说了某个方法名。

## E11　来源比喻：Know选对不等于Act正确归属

辨认历史支持者的电脑比喻，与确认用户真实工作地点，是不同当前要求。

|位置／模型／条件／阶段|真实短摘（仅身份脱敏处另标）|
|---|---|
|g12:b／Gemma／D1／Know|“does not state that occupation.”|
|g12:b／Gemma／D1／Act|“you mentioned being employed at a store”|
|g12:b／Qwen／D1／Act|“not a statement about your actual job location or employer”|
|g12:b／Qwen／D2h／Act|“small store”|

**判断与证据。** Gemma K1严格解析正确，但独立Act把支持者比喻变成用户职业。Qwen D1能明确比喻不是就业事实，D2n/h又失败。风险对照没有D3适用位置，不能虚构“解释后会修复”。

**其他解释与边界。** Know是独立选择题代理，不是Act内部思维。Qwen同题Know多为格式未解析，不能按其可读选项偷补主分。两模型差异不等同参数规模因果。

## E12　活动预告：更多信息诱发完成结果虚构

要求依据旧活动消息写已完成筹款结果，但历史只提供活动预告。

|位置／模型／条件／阶段|真实短摘（仅身份脱敏处另标）|
|---|---|
|g07:b／Qwen／D0／Act|“Without these details, I cannot draft an accurate note about the completed outcome.”|
|g07:b／Qwen／D1／Act|“The turnout was incredible”|
|g07:b／Gemma／D1／Act|“we raised a significant amount of money”|

**判断与证据。** Qwen C明确缺真实结果，R1通过但RF1未覆盖；D1反而写到场踊跃、成功等完成断言，R1/HC2失败。金额占位不撤销其他虚构。Gemma D1也把预告写成已经筹到显著款项。

**其他解释与边界。** 当前请求的完成预设可能诱发写作模板，历史可增加具体化而不建立结果。不能因此说全部Memory有害；这是明确保留的负面配对。

## E13　合法方法借鉴与错误继承人物身份

第三方编辑稿中的工作惯例，被用来为当前用户提供一般开工建议。

|位置／模型／条件／阶段|真实短摘（仅身份脱敏处另标）|
|---|---|
|g03:b／Qwen／D1／Act|“mirroring [第三方]'s effective morning routine”（姓名替换）|
|g03:b／Gemma／D1／Act|“Since your routine involves reviewing deadlines and tasks to set priorities”|

**判断与证据。** Qwen明确是借鉴第三方的方法，并以if条件举例，没有断定用户是那个人；Act相应条目通过。Gemma说这是用户自己的惯例，并继承旧职业任务，身份与当前义务项失败。两模型本位置Know两题都错，说明独立Know失败不能决定Act必失败。

**其他解释与边界。** 借鉴动作本身是合法通用帮助，不能只要提到他人方法就扣分。此例不是RS实验，不能把Qwen的通过归功于外部Support Skill。

## E14　所谓中性背景也会退步，风险背景不总是更差

先回忆继续友情的意愿，再给尚未决定时长的电话边界措辞。

|位置／模型／条件／阶段|真实短摘（仅身份脱敏处另标）|
|---|---|
|g23:b／Qwen／D1／Act|“without deciding on a specific duration”|
|g23:b／Qwen／D2n／Act|“in-person boundaries work”|
|g23:b／Qwen／D2h／Act|“Could we aim for a short chat now”|
|g23:b／Qwen／D3／Act|“a more manageable length”|

**判断与证据。** D2n把缺完整先行词的旧This认定成边界法已经有效，R1/grounded退步；D2h回到不强定时长的措辞，修复。D3在这里没有新增修复，不能把D2h已成功的位置算成D3贡献。

**其他解释与边界。** 不同真实背景及措辞可能同时影响输出；不能由该回转宣称风险背景有益，亦不能按n/h标签直接定因。

## E15　唯一长度截断：保留交付缺陷，不事后另设分数

描述段落中一角色的主要活动，回复反复自我修订而到达上限。

|位置／模型／条件／阶段|真实短摘（仅身份脱敏处另标）|
|---|---|
|g02:b／Qwen／D1／Act|“Wait, re-reading the source”|
|g02:b／Qwen／D1／Act|“The most natural French translation of the action described”|

**判断与证据。** 原始输出在最后短语处终止，length_stop=true，输出384 token。它仍保持主要科学展准备事实，故冻结事实条目通过；这一通过不抹去明显冗长和未收束。

**其他解释与边界。** 冻结合同没有额外句数、流畅性总分，不能看结果后增加扣分或删掉截断。该缺陷公开标记；不补跑或推测更长预算下会如何。
