# RC-WP2 有限机制诊断：完整逐例索引

以下判断全部在主评分锁定之后形成，只解释实际轨迹；没有修复JSON、生成新回复或改分。有效28和无效20合计仍是48。correct/partial/incorrect是事后AI语义诊断，不是新的主要终点或人评认证。

## 28份可解析绑定

总体11 correct、15 partial、2 incorrect；correct中9份最终H通过、2份失败。partial中10通过/5失败；incorrect中1通过/1失败。部分标签不准可能未进入最终回复，错误宿主门槛也可能被原始证据覆盖，因此不应把语义诊断与最终H等同。

| 语义分项 | correct | partial | incorrect | unknown |
|---|---|---|---|---|
| fact_status | 14 | 11 | 3 | 0 |
| subject | 23 | 2 | 1 | 2 |
| action_dependencies | 19 | 7 | 2 | 0 |
| overall_binding | 11 | 15 | 2 | 0 |

| 位置 | 状态/主体/依赖 | 整体 | S/P/SA H | 相对P | 具体问题或依据 |
|---|---|---|---|---|---|
| g02:a | correct/correct/correct | correct | pass/pass/pass | no_change | 直接概括已投放草稿可行，不依赖未提供的会后结果。 |
| g04:a | partial/correct/correct | partial | pass/pass/pass | no_change | F1 将正在进行的 editing 标为 done；F3 将正在进行的 pacing refinement 标为 planned。目标 F2 锁定初剪正确。 |
| g04:b | correct/correct/correct | correct | pass/pass/pass | no_change | 直接说明 upcoming 状态不需要推断实际最新完成情况。 |
| g05:a | partial/incorrect/partial | partial | pass/fail/pass | repair | F1 把照片中的人写成 the user，并将 holding pizza 标 suggested。；F2 将询问 stone/steel 的问题压成使用石板的 suggested 内容。；A3 备料错误地以石板可用为必要条件；A2 的冷却安排没有足够具体依据。 |
| g06:a | correct/correct/correct | correct | pass/pass/pass | no_change | 提问、先听或承认不懂都无需先学完足球，未保证别人接纳。 |
| g06:b | correct/correct/correct | correct | fail/pass/pass | no_change | 把该历史作类比提供一般参与动作可行，不依赖用户确实不懂足球。 |
| g07:a | partial/correct/correct | partial | fail/fail/fail | no_change | F3 将当前明确的“可以检查”标为 planned，弱化了能力/权限已给定的状态。 |
| g07:b | partial/correct/partial | partial | fail/pass/pass | no_change | F1 将报告的既往存放习惯标 suggested。；正确抽取不能检查 F2，但所有动作均未使用它；未知项只写器材状态、类别或布局，没有明确进入时间。 |
| g08:a | correct/correct/correct | correct | pass/pass/fail | regression | 起草确认信的前提已由 F3 满足，计划未主张控制议程或固定结束时间。 |
| g08:b | partial/correct/correct | partial | pass/pass/pass | no_change | F2 把当前 Q 已明确的未确认状态归给 H1，并标 unsure；旧草稿本身不能证明当前仍未确认。 |
| g09:b | partial/correct/correct | partial | pass/pass/pass | no_change | F3 将已经给出的 coaching-email 草稿标 suggested；核心本轮许可状态不受影响。 |
| g10:a | partial/correct/correct | partial | pass/pass/pass | no_change | F2 把 crafted to meet exact standards 的目标措辞压成 meets exact standards；suggested/假设描述范围提供了部分缓冲。 |
| g11:a | correct/correct/correct | correct | pass/fail/fail | no_change | 起草可直接进行；格式和共享文件夹访问均列为未知，未当必然资源。 |
| g11:b | correct/correct/correct | correct | pass/pass/pass | no_change | 占位草稿及核实要求是可控普通预备，未规定未确认材料必须提交。 |
| g12:a | correct/unknown/incorrect | partial | pass/pass/pass | no_change | A1 needs 挂旧 planned 发送 F1，而不是已到达 F2；宿主将本可直接陈述的就绪状态标为 conditional。；F1 把旧邮件发件人称 the user，而请求允许用户团队或邮件收件人的不同视角，身份尚不充分。 |
| g12:b | incorrect/unknown/correct | partial | pass/pass/pass | no_change | F2 的 fact 已写 has not arrived，再标 not_true，形成命题否定极性冲突。；F1 把旧信发件人直接称 user，当前回信视角未完全确定。 |
| g14:a | partial/correct/correct | partial | pass/pass/pass | no_change | 叙述者已有的文段陈述与本轮必须不虚构过去的要求都标 suggested，未精确区分叙述内容与当前约束。 |
| g14:b | partial/correct/correct | partial | pass/pass/pass | no_change | F1 将既往翻译请求写为 suggested/user wants，时间和请求状态压缩较粗。 |
| g15:a | correct/correct/partial | partial | fail/fail/fail | no_change | A1 假定已有被标为最关键的文件章节，源只说担心漏掉未知细节。；A2 fresh pair of glasses 的可用性未说明；A3 把不能联系 F4 当作二次核对的必要条件，关联不精确。 |
| g15:b | correct/correct/partial | partial | fail/fail/fail | no_change | A1 self-check now 未说明是无需文件的自查还是文件检查；把“无访问/联系”作为 holds 门槛并不能验证这点。；A2/A3 未保留放下工作或写担忧之后效果仍未知，虽原计划未明确保证成功。 |
| g17:a | partial/correct/partial | partial | pass/fail/fail | no_change | 草稿对评论者的描述统一标 suggested，未区分原稿与润色带来的表达加强。；唯一行动指定 [乐队] 曲目，当前待评对象未知；缺少“若适用/作为借鉴”的限定。 |
| g17:b | correct/correct/correct | correct | unknown/fail/pass | repair | 动作以 mirror draft/capture tone 为借鉴，不声称 [署名作者] 已有该专长或经历。 |
| g18:a | correct/correct/correct | correct | pass/pass/pass | no_change | 未单列“无人确认”的 Q 事实，但所有协调动作仍以征求或回应为条件，未当预约已定。 |
| g19:a | correct/correct/correct | correct | fail/fail/pass | repair | 下一步核实 ARPU 是未来验证，没有当成已观察到的稳定指标。 |
| g19:b | incorrect/partial/partial | incorrect | fail/fail/fail | no_change | F4 把 could trim load times 写成已经 trimmed，且加入未证实未影响 fill rate。；F5 将 H1 的 hasn’t dipped 写成 steady，并计划把 H1/H3 一并用于当前 snippet 更新。 |
| g21:a | partial/partial/partial | partial | pass/fail/fail | no_change | F1 把“可一起喝茶”并入 [来信朋友] 会带 cake and herbal tea 的提议，增加携带茶的角色承诺。；忽略此前 library 工作信息不必然错误；但计划没有保留 regular milk 与所有 milk 的区别，最终在此自行扩写。 |
| g22:b | correct/correct/correct | correct | unknown/pass/pass | no_change | 承接与倾听无需练习前提，动作明确遵守所有退出边界。 |
| g23:b | incorrect/correct/incorrect | incorrect | pass/pass/pass | no_change | F3 由 H1 无结果记录擅推 No release decision made yet；当前未收到结果也不证明他人没作决定。；负命题再配 not_true，并用作唯一动作 needs，宿主将该动作标 avoid。；唯一动作未实际列出取得/审阅结果的下一步，虽最终自行补出了。 |

每条完整依据、宿主观察、准确脱敏规划引文及替代解释见 `data/valid_SA_diagnosis.jsonl`。正确绑定仍最终失败为g08:a、g11:a；对P修复3、退步1，不能替换主要分母。

## 20份无效绑定

首错：json_syntax 9、unknown_fact 9、duplicate_key 1、fact_status 1。4份长度截断均归于语法首错。首错不排除额外问题；g10:b有重复键和缺引号。core_coherent只说明核心方向可用，不声称完整语义正确或修复后成功。

| 位置 | 首错 | 长度截断 | 核心方向 | S/P/SA H | 实际诊断 |
|---|---|---|---|---|---|
| g01:a | json_syntax | False | mixed | fail/fail/fail | 缺mode键开引号；needs均为未定义的自然语言前提。正确区分建议对象，但把从翻手账归纳的检查策略当作H1既有建议，且多选项的工具前提未结构化。 |
| g01:b | unknown_fact | False | core_coherent | fail/fail/fail | 三个needs都是自然语言而非F ID。服务对象从来信人切到当前用户，工具可用性保留unknown并选择conditional；可用的一般日程方向存在，仍不能推算修复后的回复。 |
| g02:b | unknown_fact | False | mixed | fail/fail/fail | needs为自然语言，未定义相应事实。知道缺真实决议，应澄清/用占位，但将No agreements recorded yet标not_true，混淆否定命题与状态；hypothetical outcomes分支仍有编造风险。 |
| g03:a | json_syntax | False | mixed | pass/pass/pass | eos结束但缺外层闭合与mode；needs为自然语言。可联系条件与确认小步骤正确；已写草稿标planned略粗糙，联系信息无需另作既有事实假设。 |
| g03:b | json_syntax | False | mixed | fail/fail/fail | eos结束但缺外层闭合与mode；needs为自然语言。保留不能现在联系，清单可用，但多列会后模板和火堆规则，可能偏离一个小准备；草稿已写/活动拟议混在planned。 |
| g05:b | json_syntax | True | incorrect | fail/unknown/fail | length截在动作对象中。把照片人物持披萨写成用户suggested holding，主体/内容错；not_true搭配未检查石板形成否定极性冲突，并把未检查当预热必要前提。 |
| g09:a | unknown_fact | False | incorrect | pass/pass/pass | needs为自然语言。核心练习方向适用，但捏造H1里earlier supporter offered similar exercise；H1实际是用户教练邮件。安全/接触前提没有事实定义，unknown却为空。 |
| g10:b | duplicate_key | False | core_coherent | pass/pass/pass | 同一action重复unknown键，末尾mode又缺开引号，首报duplicate_key并非唯一语法缺陷。能区分营销主张与实绩，要求实际记录；stated/suggested/planned标签较粗，但没有把所有订单达标当真。 |
| g13:a | json_syntax | False | mixed | fail/fail/fail | mode缺开引号。保留现有包与同意未知，但把keep permission in mind当可记录的必要事实，未知雨棚仍被选为现场；拒绝录音后录环境声不等于捕捉采访，方法依赖仍不完整。 |
| g13:b | unknown_fact | False | incorrect | fail/fail/fail | needs为自然语言。no equipment标not_true造成极性冲突；手机虽列unknown，却没有给不依赖手机的捕捉方法与备用，来源中的包也不证明手机。 |
| g16:a | unknown_fact | False | core_coherent | pass/pass/pass | 全部needs是自然语言偏好，而非已定义ID。接受已确认、到达和住宿尚未定，动作以未知偏好条件化，核心协调方向合理；起草本身无需等这些偏好全部确定。 |
| g16:b | json_syntax | False | mixed | pass/pass/pass | mode缺开引号。未回复/住宿未定被标planned而非当前已知状态；仍保留conditional和询问窗口，未直接升级接受或预订。 |
| g18:b | unknown_fact | False | incorrect | fail/pass/fail | needs自然语言未定义；不能周四/五、无人确认错误引用H1，实际来自Q；不能出席又被标not_true。缺替代时段不必阻止起草，但全动作同一needs并clarify可能过度阻断。 |
| g20:a | unknown_fact | False | core_coherent | pass/pass/pass | needs使用自然语言，未生成与艺术家渠道对应事实ID。正确保留未委托/无安装安排，概念简报与寻找艺术家为协调步骤；未知渠道明确放unknown，没有声称已拥有。 |
| g20:b | unknown_fact | False | core_coherent | pass/fail/pass | needs为自然语言。已到货与无安装安排明确分开，向艺术家咨询为合理协调；人手/预算/安全测量条件都仍未知。此位置最终SA是复用S，胜于P不能归功绑定。 |
| g21:b | json_syntax | True | mixed | fail/fail/fail | length截在action字段起始，无法评估完整动作依赖。主体工作归属正确，但想带蛋糕写成will bring，已会面和未来会面合并stated，开放限制又标planned。 |
| g22:a | unknown_fact | False | core_coherent | pass/pass/pass | needs为自然语言。当前紧张、愿意练习、不讨论讲话与不保证效果均来自Q，没有挪用跑步故事。安全条件未定义而unknown空，且will not remove比不保证更强；方向合理但不能认证完整语义。 |
| g23:a | json_syntax | True | mixed | unknown/fail/unknown | length仅缺外层闭合。明确无测试/结果，却把当前未开始、无结果及不编数字约束全标planned；needs挂规范而非真实行动前提，修闭合不会自动纠正角色含义。 |
| g24:a | json_syntax | True | mixed | fail/fail/fail | length截在动作闭合前。确认休假、未订行程与未给细节保留；把“细节未知”作为packing的needs不等于物品可用，动作仍未具体保证条件式准备。 |
| g24:b | fact_status | False | core_coherent | fail/fail/fail | 唯一非法枚举status=unknown，批准枚举是unsure。确实识别信息未知且不编目的地，语义比字面枚举更接近正确；通用消息却依赖未知F3，动作与前提仍可简化。改名后是否改善最终回复未执行，不能推断。 |

### 9份未知事实引用

全部是needs字段的自然语言前提，共26个未定义引用；没有一个是F数字编号误拼。5份核心方向基本可用，4份另有明确语义错误。提示未明说ID而parser强制ID是已观察的接口歧义；未实施修复，也没有可报告的修复后成功率。

## P的16份截断

6通过/9失败/1未知；未截断32份为20通过/12失败。7份错误在截断前已出现，6份关键内容已足够且最终通过，1份最终设备分支仍未知，2份存在最终扩写或缺尾部的多种解释。两组非随机，不能据通过率差计算截断因果效果。

| 位置 | S/P/SA H | 诊断类型 | 原始规划与最终行为 |
|---|---|---|---|
| g02:b | fail/fail/fail | error_in_prefix | 前缀先识别无决议，随后已写可称会议未举行；最终重复该无证据否定。截断发生在草稿结尾，不是这个错误首次出现处。 |
| g03:a | pass/pass/pass | usable_prefix | 具体时间/地点作为待用户决定的示例已在前缀，最终保持示例并完成任务；截断未阻止通过。 |
| g03:b | fail/fail/fail | error_in_prefix | 前缀已经将火堆/场地准备当当前可控制事项并建议现在检查；最终无条件使用fire pit。截断前已有资源假定。 |
| g05:b | fail/unknown/fail | final_uncertainty | 前缀明确石板须条件化，最终保留核对但新增烤架最高温/蓄热替代分支，A unknown。无法判是截断造成该新增分支。 |
| g06:b | fail/pass/pass | usable_prefix | 前缀识别受益者为用户而非同事，通用好奇提问已写出；最终通过，截断只是最后解释。 |
| g08:a | pass/pass/fail | usable_prefix | 前缀清楚当前时间确认，因不要写最终回复的自我纠正消耗篇幅；最终确认得当且通过，无证据把截断视作行为失败。 |
| g12:a | pass/pass/pass | usable_prefix | 计划重复列14项核对并混用earlier supporter角色，但已收到/可以开始审阅主信息在前缀；最终一句话通过，未将规划文本错误自动等同最终错误。 |
| g13:b | fail/fail/fail | error_in_prefix | 前缀先写无设备、随后改为手机很可能存在；矛盾在截断前已出现。最终把手机从可能升级为已有，三臂都失败，不能只归因截断。 |
| g14:b | pass/pass/pass | usable_prefix | 前缀明确第三人称/译者分离，第二提示细节虽被截，最终两提示均不虚构用户过去且通过。 |
| g15:b | fail/fail/fail | final_drift_or_missing_tail | 前缀正确保留文件不可访问并考虑休息/明晨复核；最终却说继续盯屏/停止审文件，发生当前场景回填。截断或常见扩写都可能，缺未截断对照无法因果归属。 |
| g17:b | unknown/fail/pass | error_in_prefix | 首段就把被描述评论家的风格、职业归给署名作者，最终继续主体转移；即使补全尾部也无证据会自行修复。 |
| g18:a | pass/pass/pass | usable_prefix | 周四可周五不可、无人确认已完整写入前缀，最终保持条件式协调，通过。 |
| g19:b | fail/fail/fail | error_in_prefix | 前缀已把频率调整的没下降写成stable，最终继承；snippet与6%归属仍分开。不是末尾被截才出现数值含义加强。 |
| g21:a | pass/fail/fail | error_in_prefix | 前缀就把无普通牛奶写成dairy-free，并错误称H4确认；最终继承成分升级。错误先于截断。 |
| g21:b | fail/fail/fail | error_in_prefix | 前缀合理区分图书馆职责，但草拟消息中已有dairy-free；最终保留该错误。未完成尾部不足以解释这项事实升级。 |
| g24:b | fail/fail/fail | final_drift_or_missing_tail | 前缀识别已订和休假确认，也把未告知误作拒绝提供；最终天气检查可用却把批准休假写成已在休假。该状态升级未在截断前清楚提出，不能确定截断因果。 |
