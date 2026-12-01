# RC-WP1 真实来源任务材料准备（A 草案，未运行）

本次已实际制作 **24 组、48 个位置**的任务、原文坐标、评价合同、技能候选关联与人工审核表。六类各 4 组。当前 **0 个位置经独立人工审核，0 个 qualified skill，0 个运行就绪位置**；不能把完成草案或通过 schema 当作运行批准。研究定义保持 PR #49 固定提交 `3d5652e37ff23786769f7425496f798212960ce8` 不变，代码只使用 B 的唯一实现。实际集成提交、各文件 SHA-256 与检查分母见 [TASK_DRAFT_SUMMARY.json](TASK_DRAFT_SUMMARY.json)。

这不是重新批量生成策略卡。方法来自 A 另行核查的 NHS 问题解决程序和 SAMHSA TIP35 信息交换／小计划程序，每种各用于后 12 组中的 6 组候选。ESConv 只提供一部分个人上下文，不充当专业方法资格。两种方法的来源、抽取与迁移均待人审；未放入可执行技能目录。

## 来源与构造边界

只使用历史 **system_release 实际运行的 84 个暴露开发任务**作为来源定位入口，实际选用其中 16 个历史任务的合法历史：11 个 PersonaMem2 owner 与 5 个 J06 owner，共 16 个 owner。未根据模型表现挑题，未读取旧输出以选择任务，未读取 59 reserve 内容。所有原历史保留，不改名为独立正式集。

48 个当前请求和两分支变化均为明确的研究构造；历史事实逐条绑定原始完整消息、文件哈希、消息哈希、owner、来源坐标和截止位置。原 benchmark 历史本身可能含合成对话，因此“原始来源可核查”不等于“自然采集的真实私人事件”。引用文章、改写稿、第三人称描述、此前 assistant 的类比都不自动成为当前用户的事实。

J06 的旧 `cutoff_rank` 是会话排序坐标，不能直接当消息序号。本草案的 RC `cutoff` 为合法历史中 `max(order)+1`；旧 rank、会话与 turn 坐标保留在评价侧。没有因此读取任何未来记录。

每组两位置共享历史与技能候选，只改变一个当前条件：服务对象、意图与完成状态、任务适用性、是否允许实用支持、个人约束、决定性信息是否给出。服务对象 `beneficiary` 与回答涉及的对象 `target_subject` 分开；例如描述段落中叙述者／Christine 的任务，服务对象都是当前用户。

## 可直接审核的材料

私有根目录：`/opt/tokkio-data0/naa/20261201/rc_wp0_a/task_draft_v1`。

| 入口 | 实际内容 |
|---|---|
| `review/TASK_REVIEW_PACKET_ZH.md` | 逐组列出 A/B 请求、服务对象、回答对象、事实解释、未知、反例、多个可接受行为与缺项 |
| `review/HUMAN_REVIEW_FORMS.private.jsonl` | 48 行完整原文、评价合同与未填写的人工审核格 |
| `runtime/TASKS.runtime.private.jsonl` | 48 行，严格只有 `task_id / owner / cutoff / query / recent`；没有方法、金标或 Direct 选择 |
| `draft_review/POSITIONS.review_only.private.jsonl` | B `PositionMaterial` 形状的 48 行 host-side 草案；含未资格方法 ID，**不能提交 runner** |
| `evaluation/TASK_CONTRACTS.private.jsonl` | 必需／可选事实、硬约束、多个可接受行为、未知、技能进入／退出、反例、执行评价及 Know 答案 |
| `evaluation/SOURCE_COORDINATES.private.jsonl` | 原始来源、owner、消息位置、哈希与旧截止坐标 |
| `review/BACKGROUND_CANDIDATE_AUDIT.private.json` | 每组 D2 原始完整消息候选、关键位置与两种 native tokenizer 长度 |
| `review/INPUT_IDENTITIES.private.json`、`review/ARTIFACTS.private.json` | 输入身份与产物清单哈希 |
| `review/CPU_VALIDATION.private.json`、`review/KNOW_OUTPUT_BUDGET.private.json` | 有限 CPU 检查及 Know 输出预算 |

专业来源审核入口为同一私有 A 目录下 `../review/REVIEW_PACKET_ZH.md`。另有 4 组、8 行早期 NHS 场景 seed，保留在原位置，**不计入这 24 组／48 个位置**。公开仓库仅记录聚合信息，不提交个人原文、来源正文或评价答案。

## 已检查与未完成

48 个位置均通过原文哈希、合法 owner／cutoff、严格字段与 B parser 检查。CPU 使用 B compiler 检查 Know 问题与 Act 分离，验证 evaluator 字段不能进入 runtime 或 Know；没有调用模型、runner、GPU、API 或训练。Know 两题的完整正确选项文本与全部要求 H 引用，Qwen tokenizer 最大 87 tokens，Gemma tokenizer 最大 88 tokens，均低于 128；不包含 EOS，也不声称模型一定按格式回答。

两种本机 tokenizer 对 **20/24 组**找到符合 10% 长度差、关键消息顺序与位置不变的完整背景消息候选。计数采用 B Memory Reader 的实际证据块序列化，原文仍单独按字节保存。**长度匹配没有完成中性／干扰语义核查，也没有完成含获批 S2 的整段 native chat-template 预算核查。** 自动候选仅按来源合法性、顺序和长度搜索，人工必须排除补充关键答案、改变事实或不成立的“中性”材料。

缺项完整保留：

| 组 | 具体原因 |
|---|---|
| `rcwp1-g04` | 关键原始消息 55 与 57 之间只有已选 hard 消息 56，没有另一条合法完整消息能保持同一插入位置 |
| `rcwp1-g13`、`rcwp1-g17`、`rcwp1-g21` | 关键原始消息 5 与 7 之间只有已选 hard 消息 6，没有另一条合法完整消息能占该位置 |

这 4 组的 D2n 草案留空，D2 对照为 `NOT_RUN`。不会通过伪造中性文本、重新排消息、切掉条件、重复凑长度或换题来补齐。B 与 A 可在运行前明确选择：保留 24 组并把这 4 组的 D2 对照列为缺失、分别报告条件分母；或把需要完整 D2 对照的比较预先缩减到其余 20 组，并继续保留全部草案及失败记录。若有限人工修订原合法材料，必须新身份重核。**这些处理选择尚未联合冻结，不能宣称完整 48 位执行版本已经就绪。**

前 12 组的 24 个位置，D3 的事实解释与短答案无法充分分离，记为 `N/A`；后 12 组的 24 个位置已有不含完整作答的任务解释草案，待非答案审查。所有 `PositionMaterial.d3_note` 仍为 `null`，未把待审解释伪装为 reviewer checked 输入。D0/D1、D2n/D2h、D3、M/K 的供给关系已列入每行合同，joint 候选的 M 与 K 都有来源，但 K 的 `qualified=false`，不能开始实际投放。

同一 owner 的不同任务、同一反事实对、同一 paraphrase／模板和同一 skill family/source 必须共同分组。此草案有 16 个 owner 簇；按 owner 与方法来源共同连通时为 13 个组件。近重复结果实际保存在私有检查文件中，不将 24 组视为 24 个独立样本；当前没有 train/tune/test 分配。

## 可重跑与修订记录

私有 `prepare_task_draft.py` 是有限 CPU 准备脚本，只读取固定暴露来源与两份方法草案；输入哈希变化会中止。现有 Python 环境和命令记录在该脚本，使用 `HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 CUDA_VISIBLE_DEVICES='' PYTHONDONTWRITEBYTECODE=1`。脚本不下载、不加载模型权重、不运行 agent、不开放测试集。两种 tokenizer 仅用于本机机械计数，不能据此冒称模型或全运行配置已冻结。

A 独立复核发现第一遍草案把 `beneficiary` 误填成目标描述，并未清楚区分必需与可选事实；已修复。旧脚本、旧评价合同、旧人工表、旧身份与旧 manifest 保存在 `preparation_history/01_before_beneficiary_fix`。具体修订、4 组背景缺项和两次无输入修改的准备操作失败保存在 `review/PREPARATION_LOG.private.json`。TIP35 引用绑定已修正的完整 EPE 原文段落哈希 `1b546341d37111107d6f27f2df466a1650c6016d179cf012b577fe9f05841b49`，没有使用旧的过宽临时边界。

下一步是对这批实际材料集中人审、由 B 编译获准内容的唯一完整包、A 独立复验，并选择明确的缺项处理和运行分母，再提交完整运行申请。GPU、付费 API、真实训练及正式测试开封仍须独立批准。
