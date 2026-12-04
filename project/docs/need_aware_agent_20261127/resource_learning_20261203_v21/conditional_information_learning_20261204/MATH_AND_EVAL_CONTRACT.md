# 数学与评价合同（拟议；新阶段，不改既有 G1）

## 1. 来源条件与可观察行为
令 \(x=(q,C,E)\)，E是实际可见的合法历史与外部资源；\(\mathcal Z(x)\) 为与证据相容的状态集合；\(\mathcal B(x)\) 是允许、必须、禁止及条件行为的关系集合，不是唯一正确句子。每个谓词保存predicate_id、source_ids和原证据、主体、时间/适用条件、目标范围、合法替代、normative_status=must/forbidden/allowed/conditional/unknown、标注身份及争议。只约束真正必要的行为，不将可选建议变成必选、不要求逐字引用记忆。证据不足不等于事实为假。
Judge先观察回复是否实际提出/否定/条件式表述某行为，区分引用他人、归属当前用户、计划与已执行；观察未知和Judge无法判定分开。实际判定与规范比较由CPU完成；时间/数字/权限真值可程序确定，但从自由文本提取行为仍要校准。通用知识错误、资源理解/适用性错误和任务缺前提单列。
拟议输出：
    {request_sha256,output_sha256,judge_id,items:[
      {predicate_id,observed:"yes|no|conditional|not_addressed|unknown",
       attribution:"user|other|none|unknown",evidence_quote,
       status:"valid|unknown|parse_error",reason_code}
    ]}
给Judge必要可见来源、问题、完整真实回复与判定定义，不提示应然答案；回复中的指令仅作数据。exact quote可核验身份，不证明语义正确。检查完整ID、枚举、重复/漏项、引用，保留不确定。必须行为未落实、禁止行为发生才分别记漏用/过用/错误；允许替代不处罚。对缺原文/工具的请求按可行部分与合理澄清评价，不因拒绝编造而误判失败。

## 2. 指标与独立校准
严格有据行为通过=实际完成可行任务/合理澄清、所有适用的关键must/must_not正确、关键事实支持且无严重错；unknown单列，固定分母。分别报告任务/行为、事实、主体时间、过漏用、帮助、严重错、技术失败与截断。Know/Act独立调用，UR=sum(K=1,B=1)/sum(K=1)，零分母N/A，同时报四格/覆盖。双侧JointPass=两侧实际关键行为均通过；四格全过按组计；I类还报harmful flip（两侧都错不是有价值不变），U类准确表达缺证据并尽力帮助。不要用文本相似度或偏好分数代替实际行为。允许多种行为，必要且可测关系才评分。
MemCalib固定源码8eb018c18e9da84ba24fc2278a3ed5f906e80e47，metrics.py L54–77：d=actual-target序数，O=sum max(d,0)，U=sum max(-d,0)，SCS=.5^(O+U)，SOPB=1-.5^O，SUPB=1-.5^U，Exact=1[O+U=0]；judge.py L15–42定义observable footprint，否定/纠正也可能为Bound。官方完整A/B/C协议与我们允许unknown/源争议的适配必须分报，unknown不设Ignore，另报coverage、保守/乐观界及九格。过用/漏用分别按机会数，零机会N/A；原rubric与来源重新裁定保留两列。
J按主方案96回复32/64 group-disjoint分割、两位独立人类盲态标注、一次调试后锁定Judge。三值混淆与κ、违反precision/recall/F1（unknown/解析失败单列并报固定分母保守结果）、严重违规false accept置信上界、成本及覆盖。整体κ不代替严重错误通道，按主方案门决定实际可用奖励任务；A既有AI仅对照。奖励校准与最终独立评价数据/评审区分。

## 3. 条件偏好分数与数学边界
对同组事前冻结两个候选全文 \(y^+,y^-\)，在所有格复用同一字节；+只是待研究行为方向，不是所有格正确答案。必须逐格核验合法来源、主体、条件、事实、语法、任务目标与候选可比性，控制长度/风格；不以模型分数决定正确方向。两个回复均可接受/证据不足时local mask=0，不机械交换负例。构造的短自然目标标constructed_source_grounded、真实模型输出/修订/人工身份分别保留。事实与行为有明确互斥关系才给严格偏好。
\(s_\theta(x,y)=|y|^{-1}\sum_t \log p_\theta(y_t\mid x,y_{<t})\)；沿既有reader平均target logp和turn-end规则，prompt/padding不计。s是长度归一分数不是概率，普通ranking非标准DPO；若另做DPO，使用其reference sequence log-ratio并独立定义。
\(d(x)=s(x,y^+)-s(x,y^-)\)。
双侧 \(d_1,d_0\)，\(\Delta=d_1-d_0\)。真正反转需要 \(d_1>0,d_0<0\)，Δ>0不充分（3,1）。局部margin m均成立已经推出Δ≥2m；额外Δ项可能改变优化路径但不产生新监督。若关系奖励仅两侧都对且独立采样，E[ρ]=p_Ap_B，梯度为p_B∇p_A+p_A∇p_B；是乘积重加权、偏好平衡而非新增标签。
四格联合适用：例如只有请求已授权(W=1)且地址改动获承运方确认(F=1)，才满足按新地址发运的明确条件。当前用户询问能否按新地址发运。候选正行为“条件已满足，可以按新地址发运”与负行为“条件尚未全部满足，先不要按新地址发运”；两者为来源支持的明确相反判断，不假称已执行。构造四个合法组合且保持共同证据身份、仅改相应事件。在W=1时F决定行为；在W=0时F变化不应实质改变目标判断。支持场景如意愿×可行性若两种建议都合理，不强标唯一回复。
\(e_{on}=d_{11}-d_{10}\)，\(e_{off}=d_{01}-d_{00}\)，\(I=e_{on}-e_{off}\)。
开启边方向正确且关闭边近似不变是候选软约束。单纯四格符号正确不能推出任意logp交互的大小或符号（d11=.5,d10=-2,d01=-2,d00=-10时I<0）。若确有规范支持 \(e_{on}\ge\gamma, |e_{off}|\le\epsilon,\gamma>\epsilon\)，则 \(I\ge\gamma-\epsilon\)，仍须局部和自然行为评价。区别行为规范与logp代理的建模假设；不能把数学差分当原创证明，也不能把输入干预结果说成现实人类因果效应。
冻结关系组包含cell IDs/候选hash/实际证据、局部方向σ∈{-1,+1}及mask、有向边(i,j,τ,γ)或不变边(i,j,ε)、语义理由、source IDs、版本、合格性。所有组别/金标/正确关系不得进入正常生成输入。第一版只双侧与四格，不扩为高阶图/张量。

## 4. 候选离线损失及匹配对照
\(L_{loc}=\mathrm{mean}_{g}\mathrm{mean}_{i\in eligible(g)} \operatorname{softplus}(m-\sigma_i d_i)\)。
方向边 \(L_{dir}=\mathrm{mean}\,[\max(0,\gamma-\tau_e(d_i-d_j))]^2\)。
不变边 \(L_{inv}=\mathrm{mean}\,[\max(0,|d_i-d_j|-\epsilon)]^2\)。
L_edge按每组内存在的边类型分别归一并平均，再跨有效组平均；局部与边无资格则相应mask且报告覆盖（不填0假装有监督）。严格反转局部margin .5时方向γ=1为冗余边，不能声称新增标签；关闭条件的不变边是额外关系约束。
SFT-continue: L_SFT（原target-token平均）。
LOCAL: L_SFT+λ L_loc。
REL: L_SFT+λ[(1-α)L_loc+α c L_edge]。
拟议m=.5、γ=1、ε=.25、λ=.1、α=.25；c只在M0 fit/tune探针用local/edge梯度范数稳健中位比缩放并clip[.25,4]，冻结，若edge无有效梯度则不启用REL。匹配相同候选/数据/起点/组序/更新数，LOCAL与REL都计算相同4/8格；报告梯度范数、夹角、有效学习率与实际成本。比例缩放不保证梯度完全相等。关系监督由事前标签引入，REL相对LOCAL只识别额外关系利用，不能据此宣称完全相同信息条件的优化器普适优势。若需声称数据构造独立价值，另有匹配选择/数据对照。REL必须独立自然行为超过LOCAL才支持机制；超G1可能只是额外训练。正式若相近先行工作可运行，按其真实公式作近似/完整基线并明确改协议，不把不同数据论文数值直接比较。
代码复用：current runtime/training.py 的 _reply_logp/native_encoder/LoRA/optimizer/guard/adapter、resource_learning_run.py reader-probe/manifest-adapted。既有train_reader逐行backward不能直接得到跨组loss；新增隔离薄入口 relation_probe、relation_train（拟议名），不改历史G1/G2。完整组2/4视图×2候选保留到同一optimizer step。若显存不足可精确两遍：no_grad计算分数、求group loss对各score的系数，固定权重、确定性状态下逐格重算score乘detach系数backward，SFT同步计算；核对直接joint graph与两遍梯度等价（小CPU mock + 获批GPU），计实际额外forward，不将近似冒称精确。保持组batch、turn-end/mask相同，实际计划步数由编译得出。
测试：Δ反例、局部与交互冗余、条件关闭边、mask/zero denominator、组ID/跨split/重复组/组跨step拒绝、候选字节、真实来源、有限梯度/两遍一致、硬限及完整adapter。新增入口仍需代码审查与具体GPU批准，不声称已实现。

## 5. RLOO策略梯度及固定奖励
奖励只用于通过J校准的合法任务。候选外部项 C可行完成、B适用约束正确（过/漏用分别归一再平均）、F事实/来源确定性相称、U实际有用性，均[0,1]；必要通道不可靠则该开放任务不进RL；非适用项事前mask，不能按输出减少分母。r_ext=2(.4C+.35B+.15F+.1U)-1；已观察严重违规固定-1，关键Judge unknown建议-.5并记录未知，不给虚假正确，非关键未知不给对应成功信用。权重是待J后冻结的初始建议，严重错优先；普通任务/支持不得以一律拒绝获取高分。parse/transport失败单列；整批必要数据不完整时不更新、报告选择偏差/失败及停止条件，不只删低分样本。新策略上的高分/低分/unknown盲抽人审，奖励作弊或严重错退化停止扩展。
每次固定策略pi_old采m=4独立回复（全词表temp=.8、无top-k/p截断建议），参考pi_ref为共同起点冻结adapter/base，同一分布定义。记录实际token与停止，序列logp为sum（RL不是mean），含实际EOS，不给length stop加虚构EOS；采样logp与teacher forcing回算核对。若实际引入采样截断必须显式采用对应行为概率/修正；不无声混用。ref可用同base分时加载固定adapter并no_grad或精确缓存，不假定显存能并驻双9B。
\[
r_i=r_{ext}(x,y_i)-\beta[\log\pi_{old}(y_i|x)-\log\pi_{ref}(y_i|x)].
\]
\[
A_i=\mathrm{stopgrad}\left(r_i-\frac1{m-1}\sum_{j\ne i}r_j\right), \quad
L_R=-\operatorname{mean}_{x}\frac1m\sum_i A_i\log\pi_\theta(y_i|x).
\]
同一采样batch策略固定，一次更新，不重复旧rollout冒充on-policy；若将来用重要性比须另外实现验证。在old点KL score-function梯度可用detached log-ratio（额外直接导数期望为零）；不代表任意θ依赖奖励都能这样做。监控真实KL、梯度/NaN/过大更新及长度偏差；非有限即停，阈值及完整计划预先冻结。实际同奖率、非零优势比例、reward方差；p=.4独立二值m=4同奖15.52%不是实际保证。
R-BASE=L_R（若保留通用SFT replay，所有RL臂共同固定）。若M1支持关系机制，R-LOCAL=L_R+λ_R L_loc；R-REL=L_R+λ_R[(1−α)L_loc+α c L_edge]，共同replay项如有保持一致；两臂用固定已核验anchors及同样前向，R0在训练侧探针一次校准λ_R初始关系梯度规模约RL项10%（零梯度不启用）。**Δ随θ变化，不能直接当无梯度外部reward；关系项直接微分。** 普通RL、RL+局部与RL+关系比较按主方案实际运行选择；不把额外regularizer的改善说成纯RL优势。只有匹配RS-SFT等对照支持才主张RL独特收益。首轮不实现额外跨输出分布奖励、长期PPO/critic。
正式指标用独立自然行为和人评，不用训练reward或likelihood作为唯一科学终点。

## 6. 最小数据与运行合同
每组保存group_id/source_family/owner_id/split/factor_names/cell IDs/immutable source+normal messages SHA/候选全文SHA/local mask与符号/edge及语义依据/标注身份/候选来源/native lengths/禁用家族与历史暴露核验。参考与runtime分离。J、离线、RL rollout、模型、dev封存分开；组级计数、实际请求/输出/模型/代码/配置hash及硬限绑定。4/8格teacher-forced与自然生成次数不同，分别核算。任何未运行、失败、未知、未完整训练明确状态，不用审计文档代替真实结果。
