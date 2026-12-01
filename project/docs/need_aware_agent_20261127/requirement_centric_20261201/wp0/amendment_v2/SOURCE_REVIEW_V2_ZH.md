# v2 实际来源内容核查

本轮有限深读形成三份程序。没有按来源数凑技能数；交叉依据、术语和观察案例不算独立可执行程序。

| 来源与实际读取范围 | 对内容建设的作用 | 权利与范围结论 |
|---|---|---|
| [TIP35](https://www.ncbi.nlm.nih.gov/sites/books/NBK571071/)：完整 EPE 段、第 6 章 `ch6.s2.1` 完整小节；出版说明 | 将旧孤立的 permission 等动作组织成信息交换和条件式计划；单轮反馈可选是明确改编 | 出版说明的 public domain 范围排除第三方直接引用材料；不复制量表/展品/图片，不收费发行原书。旧 front HTML 实为 challenge，未作许可依据；官方 web 出版说明与本地章节 footer 已核 |
| [Problem solving 原页面](https://www.nhs.uk/every-mind-matters/mental-wellbeing-tips/self-help-cbt-techniques/problem-solving/)：完整 8 节，方法仅取 1/2/3/4/7 | 区分可控部分、选项及资源、行动、尝试后复盘；不拼入 worry time、放松和日记 | [条款 3.3–3.6](https://www.nhs.uk/our-policies/terms-and-conditions/) 允许范围内文本 OGL 改编；改编使用通用 OGL 署名、不冠机构名称或暗示临床认可，出处仅作独立取证元数据 |
| [WHO DWM 原版 PDF](https://iris.who.int/server/api/core/bitstreams/65bb7c04-5180-4773-a0d8-0d5be2cc35a0/content)：完整文件已获，细读 Grounding、Values、版权/前言、工具总结 | 注意练习是一条不同序列；Values 与计划重叠，只作交叉依据。练习不是消除情绪，呼吸警示促使本候选排除呼吸操 | PDF 自身 CC BY-NC-SA 3.0 IGO；完整派生正文仅在私有包并逐文件标注署名、非认可、中文翻译/改编声明与相同许可。旧 403 保留。未宣称全书各章都已细读 |
| [VA Moving Forward 工作表](https://www.veterantraining.va.gov/apps/movingforward/resources/worksheet/index.html)及指南的用途/角色边界 | 核对可行性、对他人影响、具体计划与复盘。工作表假设已经做过行动，不能复制成单轮事实 | 网站政府性质不自动清除第三方内容；关于页明确部分测验经许可使用。只作交叉核查，不加入运行来源 |
| [BCTO 实际 OWL](https://github.com/HumanBehaviourChangeProject/ontologies/blob/master/BehaviourChangeTechniques/bcto.owl)：7 个选定定义 | 区分目标、行动计划、复盘目标与复盘计划；不是 7 个新技能或疗效证据 | 仓库 CC BY 4.0 依据用于其自编选定定义；不外推 imported ontology 权利，不建新本体引擎 |
| [AnnoMI 原作者说明](https://www.mdpi.com/1999-5903/15/3/110)与既有 12 案例审核记录，实查 3 个片段及一个争议片段上下文 | 示例可帮助检查信息交换；一条旧“easy”负例在逐字上下文中有转录/语用歧义，新版为 unknown，停止把它作明确负向监督 | 作者对发布的数据文本说明 Public Domain License；原视频/形象权另论。保留旧 12 条及其标签，不新增语料或运行案例 |

已取得 WHO 英文 PDF 132 页，SHA256 `5413685924bf3041a4b1fdd14bcad9a640dac2cf823c6e840ade5862400ef5c2`。本地完整文件可复核不代表每页都经人工审查；具体读取覆盖与 AI 身份在 [机器审计](SOURCE_CONTENT_AUDIT_V2.json) 中逐项列明。WHO/ITU chatbot 的组织方式仍可参照，但其 BHBM message library 受另一套申请/分发条款约束，本轮未申请、未纳入。

来源五权利维度分别记录。已明确文本范围下的研究/推理/改编/再分发许可不再一概降为未知；限定用途、署名、例外与禁止暗示认可随材料保留。训练用途仍未评估，VA 具体条目复用仍未解决。版权许可、具体技能用途确认、独立运行许可是三个不同事实。

v2 HTML 抽取以完整原文件为单位，唯一追加变化是标点邻接空格规范化；逐词序列和全部非空白字符顺序均断言相等，原始字节不变。PDF 使用完整 `pdftotext -layout` 输出；完整页块与临床/呼吸背景不删字。B 实际核查 4 文档、10 段全部定位；v1 的 17/18 与更早失败另存原身份，不覆写成事后成功。
