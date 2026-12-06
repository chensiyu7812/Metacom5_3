# Gpref：可直接交 B 的标准个性化 SFT 包

研究者认可 PR85 后，本轮完成一次有实际训练规模的 CPU 准备。**445 条 fit、113 个固定 dev 家族、56 个优化步；尚未训练，不能声称学习有效。** 模型为已有 Qwen3.5-9B，复用 B 的 LoRA / AdamW / 原生 chat template。这是适配复现基线，不是原论文 Mistral-7B 模型或数值的严格复现。

## 数据实物与固定隔离

指定 [PrefEval revision 的 SFT](https://github.com/amazon-science/PrefEval/tree/50795054b5ff5f418d2b768a331d71e480f93331/SFT) 在本地已存在。16 个训练主题全部文件逐字比对固定 Git 对象；实际 820 条，四个必要字段全部非空，813 种偏好文本、817 种问题文本。训练脚本的 16/4 主题划分 / random_state=42 及实际学生 Mistral-7B-Instruct-v0.2 已确认。四个官方 heldout 主题的源文件未打开。

| 处理 | 记录／家族数 |
|---|---:|
| 原始官方训练记录 | 820 |
| 偏好或问题相同的传递连通家族 | 810 |
| 既有保护或来源连接歧义隔离 | 252 条 |
| 合法侧去除重复家族记录 | 6 条 |
| 划分前合法独立家族 | 562 |
| 固定 20% dev，向上取整 | 113 |
| 初始 fit 分配 | 449 |
| 有限抽查／旧记录中的明确来源冲突 | 4 条 fit，排除且不补位 |
| **最终 fit** | **445 条／445 家族** |

家族连接使用 NFKC + casefold + 空白折叠后的偏好 **或** 问题相同，包含传递闭包；每家族仅留固定一条，不按目标质量择优。全部旧 tune/development/reserve/exposure 保护 ID、旧 820 条来源审计及可用派生保护文本共同约束。228 条命中家族保护、27 条来源连接不唯一，其中 3 条重叠，合计 252；文本保护命中是交叠原因，不额外相加。645 个现有源坐标缓存、157 个旧 SFT 来源哈希重新对齐，旧 seal 核验通过。另以选择性 JSON reader 对固定合法侧全部562条偏好／问题进行原坐标核验，全部一致；跳过的保护记录不反序列化，见 [SOURCE_JOIN_CHECK.json](SOURCE_JOIN_CHECK.json)。隔离是固定来源和精确规范化文本层面的检查，不冒充全语义去重或独立真人划分。

[FAMILY_ALLOCATION_FROZEN.jsonl](FAMILY_ALLOCATION_FROZEN.jsonl) 是 820 行不含原文的来源索引。划分 SHA256 为 `96cce77c76d0631812ed0ddf25db094cbfdef4227c337623c6d77aa113eb843f`，四条异常只减少 fit，不改变任何家族分配；今后不得依据开发结果再划分。历史 fit/开发接触与用户已说明的 GPT 820 条阅读保留在 [EXPOSURE_RECORD.json](EXPOSURE_RECORD.json)，不称作未曝光盲测。

## 原目标、背景与已知缺陷

`preference`、`question`、`response_to_pref`、`response_to_q` 均保留原文。输入结构是 system → 原偏好 → 原确认回复 → 10 轮独立背景 → 原问题；只对完整 `response_to_q` 加原生 turn-end 计算普通 token NLL。没有短前缀裁剪、答案重写、新生成目标、关系损失或逐条完美语义认证。

**完整发布文本不等于自然完整回答。** 最终 fit 中 399/445 未通过简单结尾标点诊断，抽查可见句中或列表中截断；上游未提供 finish_reason，因此该数是风险标记，不是精确截断率。目标仍逐字保留。确认回复也可能有相同旧问题。16 条固定分层抽查和 30 条旧审阅保留；产品、菜单、城市、书目等事实多数没有独立核实，若干候选依然可能不遵循偏好。4 条明确冲突按 [TARGET_EXCEPTIONS.json](TARGET_EXCEPTIONS.json) 整条排除，未改写。详见 [QUALITY_REVIEW.json](QUALITY_REVIEW.json)。没有把“未逐条认证”变成缩减到几十条的门槛。

官方 train 使用 `filtered_inter_turns.json` 最后四段，eval 也使用同一文件；既有记录无法证明背景隔离。本轮不打开该背景，使用独立 [Dolly 公开训练数据](https://huggingface.co/datasets/databricks/databricks-dolly-15k/tree/bdd27f4d94b9c1f951818a7da7fd7aeea5dbff1a) 中固定 20 对 closed-QA：fit/dev 各 10 对，来源不同、无个人偏好注入，原 context+instruction 和 response 完整保留；全部只是 masked input，不增加监督任务。固定行号、revision、文件哈希及 CC-BY-SA-3.0 归属在 [POLICY.json](POLICY.json)、[BACKGROUND_INDEX.json](BACKGROUND_INDEX.json)。背景重复不计为新家族。

## 原生训练与预算

| 项目 | 实际 CPU 结果 |
|---|---:|
| 单次遍历输入 tokens | 1,090,980 |
| 单次遍历目标 tokens（含 turn-end） | 98,099 |
| 单次遍历序列 tokens | 1,189,079 |
| 2 epoch 处理 tokens | 2,378,158 |
| 2 epoch 监督目标 tokens | 196,198 |
| 序列 p50 / p95 / max | 2,695 / 2,735 / 2,809 |
| 序列上限 / 超限条数 | 12,000 / 0 |
| microbatch / accumulation | 1 / 16 |
| epoch / 总步数 / warmup | 2 / 56 / 3 |

[TRAIN_CONFIG.json](TRAIN_CONFIG.json)：LoRA r=8、alpha=16、dropout=0，q_proj/v_proj/in_proj_qkv；AdamW lr=1e-4、weight_decay=0、seed=17，普通 SFT；rejected=[]、pair_mask=false。只增加 `Gpref` 方法身份和拒绝 pair 数据的检查，原训练器、损失与 G1 配置未改变。与官方脚本的区别明确包括 Qwen 原生模板/BF16、r8 而非 r16、2 而非 1 epoch、累积16而非2、lr1e-4而非2e-4、独立背景及本轮固定 dev；不复用官方硬编码 Mistral 包装及 8000-token 截断。

[B reader 实测 CPU 检查](CHECK_READER.json) 全部 445 条通过，prompt IDs 等于推理模板，历史与背景 loss mask 为 -100，最终 token=248046，零负例 forward。旧 smoke 按吞吐外推约 1,810s、旧估算上界 2,562s；[B 当前更保守的 T1 规则](B_CONSERVATIVE_BUDGET.json) 为预计 **1,706s**、upper **7,090s**、worst **9,163s**，9500s 仅为可供 B 使用的候选预算，**不是授权**。短序列成本由旧约8k smoke外推，不能当新运行实测；旧 24.86GiB peak 同样不是本轮实测显存。

## 固定评价输入与合同

[EVALUATION_CONTRACT.json](EVALUATION_CONTRACT.json) 固定 G0 正常、G0 简单偏好提醒、Gpref 正常三组。正常 G0/Gpref 消息逐字相同；提醒只追加一句通用提醒，不提供参考答案。共同 greedy、thinking=false；自然输出 cap1024、MCQ cap64，长度停止单列。

- 新 dev：113 个家族 × 3 组自然回复 = 339 请求；另有同 113 家族 × 3 组原生 MCQ = 339 请求。
- 原生 MCQ 使用原选项、第一项金标和固定置换、原官方格式函数及 `extract_choice`。它仅测选项正确率；自然回复按偏好、帮助性、实质／严重错误、事实和完成度分开检查，原自然目标只是有缺陷的来源参考。
- 既有 Open-dev60：30 MemCalib general + 30 ESConv support 的 raw 输入不改，G0/Gpref 共120请求。既有评分材料保持 sidecar，仅作有限严重错误／通用帮助退化检查，不声称完整通用能力基准。
- 合计 **798 个 NOT_RUN 请求**；原生输入 **2,030,453 tokens**、最大新输出 **491,712 tokens**。这是实际输入工作量／输出上限，尚无本轮评价 GPU 时长或模型结果。所有缺失、失败、长度停止保留分母，按家族配对报告改善与退化；不据此改 fit 或划分。

私有 `EVAL_REQUESTS.private.jsonl` 只含运行输入与控制字段。偏好评分说明、原目标、MCQ gold、旧原子 rubric 和459行待填自然审阅表分别封存。离线 MCQ 入口 `score_gpref_mcq.py` 可执行；不会对自然文本套用选项金标，也未运行任何 Judge。

## B 直接交接

本地密封包：`/opt/tokkio-data0/naa/20261206/gpref_v1/build_final`。

fit SHA256：`0dab37f6ca86b0bfbe80cf9f4ffc755ab3223da1160e5227e11e23dff1a22c8a`。

```bash
# CPU 验证；不载入权重、不接触 GPU
bash project/scripts/need_aware/gpref_handoff.sh check \
  /opt/tokkio-data0/naa/20261206/gpref_v1/build_final /path/to/B_cpu_receipt

# 供 B 在未来获得本次独立 GPU 授权后执行；本轮没有执行
bash project/scripts/need_aware/gpref_handoff.sh train \
  /opt/tokkio-data0/naa/20261206/gpref_v1/build_final /path/to/new_Gpref_run \
  /path/to/Gpref_bounded_approval.json
```

未来训练直接绑定本分支、该 fit、56 步、Gpref 方法和预算；沿用现有 `naa-rl-train-approval-v1` 格式。旧 G1 的授权不能转用于此包。训练启动前自动进行字节核验和既有 B guard，不需要旧 G1/J1/M0/104/48调用计划完成，也不需逐条目标审批。主结果只取完整第二 epoch 结束的 adapter，不按 dev 选 checkpoint。B 之后返回实际运行 identity、完整性、长度、耗时与独立评价结果；本轮交付不等待这些结果。

CPU 验证：新增隔离／来源边界测试与既有 B reader 共31项通过；原生 MCQ 的339个合成 parser fixture 通过，明确不是模型成绩；独立 reader 检查源 seal、目标全文、上下文、三组输入和 sidecar 分离。详细 [VALIDATION.json](VALIDATION.json)。GitHub 只发布汇总、可移植代码、配置、来源哈希和 manifest；私有原文与完整请求留在本机。G1、104 冻结结果、J1、M0、两份48计划原封保留。
