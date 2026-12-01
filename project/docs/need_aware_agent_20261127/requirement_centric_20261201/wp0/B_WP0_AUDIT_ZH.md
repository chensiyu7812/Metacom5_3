# RC-WP0 B 线：实际资产核查、CPU 实现与运行准备

**日期：2026-12-01 JST｜主方案：PR #49 `3d5652e37ff23786769f7425496f798212960ce8`｜B 分支：`work/naa-rc-wp0-b-20261201`（代码提交 `9f477ec9`）**
**状态：B 侧 CPU 部分完成；运行申请未提交（缺 A 冻结材料、人工审核与 RC-A5 修复）。本文不授权 GPU、付费 API、训练、正式集开封或合并。**

## 0. 结论

1. 代码只有一套。A 的未提交草稿（16:05 快照，哈希见 `B_RC_WP0_COORDINATION_FOR_A.json`）原样作为第一个提交 `be64231d` 导入，B 在其上修改；A 已将 joint 分支快进到 `be64231d`，并确认 B 为唯一实现、集成与运行负责人。
2. 主方案 §4.2 中关于代码缺口的描述属实：`SupportSkills.for_action` 遇到多个候选会报错（`agent/companion.py:301`），`catalog_text` 只暴露标题和 entry（`agent/companion.py:312`）。历史默认路径未改动，新能力放在 `requirement_centric/`。
3. 现有可用于 RS 的方法资产全部来自 SAMHSA TIP35 这一个来源（7 条），其中 0 条经过专业审核；ESConv 衍生的卡片和 atomic move 都属于示范或动作层级，不是程序。按主方案自己的准入规则，当前合格技能数为 0。**后 12 组（K/MK）能否冻结，取决于研究者能否安排两名人工审核者。**
4. 资源方面：G0 用 Qwen3.5-9B；Gref 建议用本机已绑定的 Gemma-4-12B（G0e）。27B 不在本机，现有 HF 运行环境也不支持量化，不建议用于 WP1。WP1 上限为每模型 432 次调用：Qwen 最坏约 6.7k GPU 秒；Gemma 开放回复的解码速率还没有实测，最坏估计在 7.3k–11.6k 秒之间。

## 1. 身份与集成

| 项 | 值 |
|---|---|
| 主方案 | PR #49 / `3d5652e3`（已包含 PR #42–#48 的全部历史分支；`b30ad0ce` 状态联合终包不在此树，主方案已暂停状态生产，不需要） |
| B 分支 | `work/naa-rc-wp0-b-20261201`：`be64231d`（导入 A 草稿）→ `9f477ec9`（B 修订 + A 评审修复） |
| A 分支 | `work/naa-rc-wp0-joint-20261201`，已快进到 `be64231d`；A 只提交文档和材料（`wp0/` 下的 SOURCE_REGISTRY、SKILL_REVIEW 等） |
| 冻结时的集成方式 | B 把 A 的文档分支合入 B 分支，得到唯一的执行 SHA，A/B 回执绑定同一个 SHA |

## 2. 实际资产核查（B 侧）

### 2.1 代码复用映射（§11.1）
§11.1 列出的 37 个路径在 `3d5652e3` 中都存在。现有 NAA CPU 测试在加入 RC 测试后共 351 个，全部通过。复用方式如下：
- `companion.compose / system_prompt(template='v2')`：所有条件共用同一个 v2 Generator 模板，不另写 D0 系统提示。
- `memory/reader.render_raw`：证据格式与 B1 / PR #48 完全一致（RAW_HEADER、H 编号、身份合同中的说话人标签）。
- `agent/retrieval._BM25`：用于技能 shortlist。
- `runtime/models`（`QWEN35`、`G0E` 绑定，以及 `NativeTokenizer`）。
- runner/ledger/授权和 supply-1 的预算公式，留到运行包阶段使用。

### 2.2 现有 RS / 技能资产（与 A 的 `ASSET_MAP.json` 独立交叉核对，数字一致）

| 资产 | 数量 | 来源 | 状态 |
|---|---:|---|---|
| NAA 运行技能 `jrs-procedure:0ca59eac…` | 1 | TIP35 ch6.s2.1 | professional_approval=false；Joint2 的 84 题中，每题目录都只有这 1 条 |
| journal TIP35 候选（`pmrl1-j-rs-skills-candidate-v1`） | 6 | TIP35 ch3 / ch6 | review_status=unverified；6 条都带 case ID，只能离线使用 |
| paper1 ESConv StrategySourceCard / atomic move | 12,169 / 15,061 | ESConv 对话，由 qwen3-235b 抽取 | 示范或动作层级，不是程序，不能进入运行库 |
| 本地来源文件 | TIP35 ch3/ch6 HTML；AnnoMI（commit `42936645`） | `SOURCE_RECEIPT.json` 已记录许可依据 | 注意：`TIP35_ncbi.pdf` 实际是 21 KB 的 HTML，PDF 下载失败，不能作为来源 PDF 使用 |

用 `rc_prepare.py legacy-audit` 核验这 7 条记录的 23 个原文片段：文件哈希 23/23 一致，段落哈希 23/23 一致；在原文中的定位结果为逐字 12、规范化后找到 6、找不到 5。A 独立统计的 `span_text_unresolved` 也是 5。私有逐条结果在 `/opt/tokkio-data0/naa/20261201/agent_b_rc/legacy_rs_audit.private.jsonl`（`dd6f41c8…`）。这说明旧记录的段落哈希只能证明记录本身没有被改，不能证明内容与原文一致，所以新发布必须做原文定位（见 §4）。

### 2.3 模型、环境与资源
- **G0**：Qwen3.5-9B，revision `c2022362`。A 的 `MODEL_BYTE_AUDIT.json` 已确认字节与历史一致。原生模板实测：D0 共 390 tokens，其中 system 349；一条旧技能块约 404 tokens（Gemma：396 / 354 / 407）。
- **Gref = G0e**：Gemma-4-12B-it，revision `707f0a3`。本机已有，绑定已存在，W3 中峰值显存 29.9 GB，但此前只跑过 MCQ，**开放回复的解码速率没有实测**。按主方案，不预设它更强。
- **27B**：不在本机。BF16 约 54 GB，单张 A6000（48 GB）放不下；HF 运行环境（`paper1-mistral-vllm-py312`）中没有 bitsandbytes、AWQ 或 GPTQ。使用它需要下载并更换后端，模型身份也会变，需要单独批准，不建议用于 WP1。
- **实测速率**（supply-1，同一 runner/worker）：prefill 4850 tok/s，decode 21.2 tok/s，加载 38.7 s，首次调用预热 33.1 s，每次调用额外开销 0.26 s。
- **磁盘**：系统盘 `/` 已满（16:00 前后只剩约 1 GB，一度为 0）。B 的运行根目录、缓存和临时文件全部放在 `/opt/tokkio-data0`（剩余 186 GB）。系统盘需要研究者清理，B 不会删除任何文件。

## 3. 对 §4.2.1–4.2.6 的核查（B 视角）

| 节 | 核查所得 | 处理 / 需要谁决定 |
|---|---|---|
| 4.2.1 来源 | 来源表中**没有 SAMHSA TIP35**，但它是现有 7 条方法记录的唯一来源。TIP35 是物质使用障碍的临床咨询指南，按"临床内容未获专业审核不得进入运行库"，这些改编不能直接准入。AnnoMI 已在本地，许可依据已登记（主方案仍写"待核查"）。 | A 已在 SOURCE_REGISTRY / SKILL_REVIEW 中登记，并全部判为 `draft_not_admitted`。**研究者需决定：TIP35 中的 MI 沟通动作，经人工审核后能否算作非临床方法。** |
| 4.2.2 组织 | 三个层级可以实现。运行时只接受 `content_type=procedure`，primitive 和 case 进不去。现有资产中达到程序层级的最多 2–3 条，而且同出一源（A 的 FAMILY_MAP 也是这个结论）。 | 首轮 6–8 个方法族必须依靠新的来源（NHS、WHO DWM、VA），A 正在起草 NHS 程序。 |
| 4.2.3 准入 | 达到 qualified 需要两名不同的人工审核者（来源审核 + 独立复核）。目前人工审核为 0，A 的审阅者是 AI，不算独立人工审核。 | **阻塞项**：没有人工审核，K/MK 块就是 0 条。B 已实现四类来源标注；原文定位是准入的必要条件，不再可选。 |
| 4.2.4 三级视图 | 已实现 CatalogView（提示内使用局部编号 K1…）、MethodView，以及 S1 原文视图。生成器看到的文本不含任何内部 ID，ID 只记录在 trace 中。ReferenceView **未实现**，因为首轮禁止联网和执行脚本，没有内容需要展示。 | 选择方法时，提示内的 K 编号是选择器必须输出的局部标签，不是全局 ID。 |
| 4.2.5 同源对照 | (a) 如果 S3 复制 Memory 原文，或者 S2 不带 Memory，那么 S3−S2 就混入了供给差异。已改为：S2 和 S3 处在同一个 MK 包中，S3 只用指针指向同包里已送达的记录，并核对 ID 与身份，不复制原文。(b) S1 和 S2 的目的与条件相同，只有正文不同；trace 记录每一步的来源类别，S1→S2 的差异按"表示 + 压缩"报告。(c) **MethodView 会向 G 展示 `execution_checks`。如果 A 的评分合同直接复用这些检查项，K 条件就等于看到了评分标准。** (d) S0–S3 对照不在 864 次调用之内，需要另行申请。 | (c) 请 A 决定：执行检查是否展示给 G，或者评分项与展示文本是否分开写。 |
| 4.2.6 B 清单 | provider、合法性过滤、结构与来源哈希、多候选排序、render、trace 都已实现。测试覆盖：S1/S2/S3、缺失输入（unresolved）、退出条件（始终渲染）、NONE、多候选、错误 ID 或版本、权限与撤回、原文与结构哈希、token 上限不截断、gold canary、Know/Act 隔离、D2 等长与关键证据不变、D3 不可部署。 | 测试通过只说明机制满足约束，不代表任何语义结论。 |

## 4. CPU 实现摘要（`9f477ec9`）
- `providers.py`：
  - 步骤来源分四类：quotation / adaptation / safety_guardrail / research_assumption，只有前两类绑定原文片段，每个程序至少要有一步来自原文。
  - 准入需要宿主冻结的 release 摘要，并且所有片段都能在原文中定位。原文件字节的 SHA（`document_sha256`）与抽取文本的 SHA（新增字段 `extracted_text_sha256`）分开记录。
  - shortlist 的查询由可见的用户消息加当前请求组成；与查询没有词重叠的技能不参与排序，结果为 NONE，而不是按 ID 顺序硬给一条。
  - 输出自然语言视图，不含内部 ID。
- `diagnostics.py`：
  - D0/D1/D2n/D2h/D3 与 M/K 的编排都复用 compose 和 reader。
  - 证据按时间顺序排列；D2n 与 D2h 的关键证据不变、位置相同，长度差不超过 10%。
  - D3 说明放在当前请求之前，标题措辞中性。
  - Know 每次最多 4 题，A 给出封闭选项，输出格式严格为 `Kn: choice | H 编号`，解析失败的题不猜测。
  - `PositionMaterial` 是严格的 A→B 行格式；`compile_position()` 生成的行与 `wp1_slots()` 一一对应：C 复用 D0，MK 复用 D1，不重复计费。
  - WP1 每个位置最多 1 条技能。
- `contracts.parse_plan`：R2A 计划的结构校验，只作为 WP2 接口，WP1 不使用。其中 `reply_mode` 的取值是临时的，需要 A 或研究者冻结。
- `rc_prepare.py`：`release-audit` / `legacy-audit` / `compile-wp1`（原生 token 计数 + supply-1 口径预算）。
- CI：已把 `test_naa_rc_*.py` 加入 NAA 工作流。

## 5. A 评审意见的处理（`A_CODE_REVIEW_FOR_B.json`）

| ID | 处理 |
|---|---|
| RC-A1 release 身份与文档校验 | 已完成：没有宿主冻结摘要、没有已定位的文档，就没有任何技能合法 |
| RC-A2 S3 只能绑定同包证据 | 已完成：核对 ID 与身份，标签一一对应，否则报错 |
| RC-A3 说话人与持有人 | 已完成：S3 文案改为"引用记录，说话人见原记录"，不再写成"用户报告" |
| RC-A4 字节 SHA 与文本 SHA | 已完成：新增 `extracted_text_sha256`（合同变更，见接口文件） |
| RC-A5 沙箱可读 git 对象 | **未完成，GPU 运行前必须修复**：现有 `naa_system.bwrap_argv` 把整个 git common dir 只读挂进沙箱。RC 运行包改为在宿主端核验 HEAD，然后只把 `git archive <exec_sha> project/src project/scripts/need_aware` 导出的树挂进沙箱，并核对导出树的哈希 |
| RC-A6 CI | 已完成 |

## 6. RC-WP1 运行申请：B 部分草案（**未提交**）
- **规模**：上限为 48 个位置 × 每模型 432 次调用（Know：D1/D2n/D2h 共 144 次；Act：D0–D3 共 240 次，后 24 个位置再加 M/K 共 48 次），两个模型合计 864 次。D3 不适用的位置，或合格技能不足导致后 12 组缩减时，在首次运行前一次性按实际分母冻结。
- **顺序**：先跑 G0 的全部请求，再跑 G0e。同一模型内按位置交错各条件。G0e 的前 16 次作为 smoke 窗口，用于实测开放回复的解码速率；窗口内任何技术失败都会停止运行。
- **预算（情景估计；实际以编译后的原生 token 数重算）**：假设输入为 D0 400、D1 1.1k、D2 2.6k、D3 2.75k、Know +150 tokens，计划输出为 Act 169、Know 48 tokens：

| 模型 | 计划 GPU 秒 | 严格最坏（不含失败） | 严格最坏（含一次失败重载） |
|---|---:|---:|---:|
| Qwen35（实测速率） | 2,989 | 6,460 | 6,741 |
| G0e（decode 20 / 15 / 12 tok/s 假设） | 3,279 / 4,205 / 5,132 | 6,959 / 9,110 / 11,260 | 7,269 / 9,426 / 11,583 |

- **停止规则**：沿用 supply-1：GPU 墙钟上限、物理调用上限，遇到不在 manifest 中的请求或设备/存储保护触发则全局停止；连续 2 次技术失败则该模型停止。是否重试或停止绝不取决于回复内容。空输出和达到长度上限都算模型输出，不重试。不续跑，不重开。
- **提交前还缺**：A 冻结的 48 位置材料与评分合同、合格技能发布（需要人工审核）、RC-A5 修复、按真实材料编译出的原生 token 数与上限、研究者对 §7 各项的决定。

## 7. 需研究者一次决定的事项
1. **人工审核者**：每条方法至少需要一名来源审核者和一名独立复核者，都必须是人。如果无法安排，K/MK 块为 0，WP1 只能跑前 12 组（24 个位置），RS 的结论相应降级。
2. **TIP35 中的 MI 沟通动作**：经人工审核后，能否作为非临床的低风险方法准入？还是因为来源是临床指南而整体排除？
3. **Gref**：用 G0e（本机 Gemma-4-12B，B 建议），还是另行申请下载 27B 并更换后端（不建议）？
4. **执行检查**：`execution_checks` 是否展示给 G（由 A 提出方案，研究者确认）。
5. **系统盘已满**：需要研究者清理；B 不删除任何东西，所有写入都放在 `/opt`。

## 8. 未做与边界
- 没有调用任何模型，没有使用 GPU，没有训练，没有调用付费 API，没有联网下载或抓取来源（来源获取由 A 负责），没有开封正式集。
- 没有读取任何 gold 或评价目录。读过的只有 A 发给 B 的 handoff 文件、A 的公开 wp0 文件，以及运行侧技能文件和来源文件。
- 没有修改历史结果、历史默认路径或旧授权，也没有恢复 Writer、U2/U3 或 PPO。
