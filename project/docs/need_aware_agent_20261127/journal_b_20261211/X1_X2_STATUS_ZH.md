# X1 / X2 状态（B，2026-12-11）

| 实验 | 状态 | 模型调用 | GPU |
|---|---|---|---|
| X2-TFIDF（pilot3，CPU） | **已跑**，结果见下；结论是“测到的是数据伪影”，不能作为方法证据 | 0 | 0 |
| X1（关系与修订） | **NOT_RUN** | 0 | 0 |
| X2-冻结特征 / X1 提示 / X1 学习器 / SFT | **NOT_RUN**，申请见 `RUN_APPLICATION_X1X2.json`（未批准） | 0 | 0 |

## 1. X2 在 pilot3 上的真实结果

- **设置**：32 个 fit 家族，105 个已知标签（68 个可接受 / 37 个不可接受），31 个 unresolved 一律 mask，不计为 0。
- **交叉验证**：留一家族（32 折）。每折只在训练部分拟合 TF-IDF（1–2 gram）。
- **学习臂**：所有学习臂使用同样的优化器（Adam，lr 0.05，wd 1e-3，150 epoch），种子为 17、23、42。
- **自举**：家族 bootstrap 2000 次。
- **输出**：`X2_PILOT3_RESULTS.json`（sha ad6476e0…），文件中不含任何原文。

| 臂 | AUC | 难负例 AUC* | Brier |
|---|---|---|---|
| position（只看候选位置，泄漏检查） | **0.992** | 0.941 | 0.027 |
| surface_rule（看是否以稻草人动词开头，无学习） | 0.939 | 0.493 | 0.048 |
| direct [plan, context] | 0.972 | 0.781 | 0.106 |
| stacked [plan, context, mean(state)] | 0.971 | 0.779 | 0.106 |
| dependency（含 D 监督） | 0.967 | 0.757 | 0.075 |
| dependency_noD（无 D 监督） | 0.971 | 0.776 | 0.077 |

\* 难负例只有 4 个（这里是“非稻草人负例 vs 全部正例”），数值波动很大。

AUC 差值的家族 bootstrap 95% CI：
- stacked − direct：[−0.004, 0.001]
- dependency − stacked：[−0.015, 0.004]
- dependency_noD − stacked：[−0.004, 0.005]
- direct − surface_rule：[−0.010, 0.076]

**结论（按 v1.2 的要求如实报告）**：
1. 只看位置的泄漏基线（0.992）超过所有学习臂。在 pilot3 上，可接受性主要由候选顺序决定，其次由表面措辞决定。
2. 依赖结构没有增益：dependency 相对 stacked 的 CI 包含 0，点估计还略低。Brier 的改善来自校准，排序没有变好。
3. 最简单的 direct 已经拿到全部可得收益，因此**不再为 pilot3 修改损失或增加变体**。
4. 这不是对方法的否证：pilot3 的 D 标签只是 y 的改写（每个已知动作只依赖同一条总括命题），D 本身没有可学的结构，因此依赖结构的主张在这份数据上**不可检验**。需要的数据见 `PILOT3_ACCEPTANCE_ZH.md` 第 4 节。

## 2. X1 为什么 NOT_RUN

- pilot3 只有 14 条修订、12 种操作，每种 1–3 条，其中 1 条关系用错（C30）。这不足以学习或比较 8 类关系。
- A 新交的 `feedback_reader_r1` 有 179 行、89 个家族，但 manifest 把**全部文件**都标为 `audience: A_only`，而 pilot3 的 B 副本标的是 `B_training`。按照“不访问 A_only”的约束，B **没有读取内容**，只核对了 9 个文件的 sha 与行数：全部一致。另外，manifest 记录 known_binary_labels=0、dev、groups、mask 均为空，producer_code_dirty=true。已请 A 发出 B_training 副本或更正 audience，收到后再做 reader、tokenizer 和 mask 验收。
- 提示臂（strong prompt、a1、a2）、关系学习器与 SFT 都需要新的 G0 调用或前向计算，属于新的 GPU 使用，**需要单独批准**。

## 3. 已就绪、待数据与批准即可运行的部分（0 调用）

- `revision.py` r1：8 类关系，guard G1–G7，`rule_relation` 线索基线。单测覆盖 6 种禁止的修订错误。
- `dependency.py` d1：Direct、Stacked、Dependency 三种打分器；masked BCE/CE；未标注永不当作 0。
- `x2_pilot3.py`：一旦 A 的 v1 接口数据到位，同一脚本加上 shuffle 后的位置门限即可复跑 TF-IDF 版本（0 调用）。
- 申请书 `RUN_APPLICATION_X1X2.json`：
  - 第一阶段：150 次生成调用，750 次前向，GPU 上限 3000 s，等待上限 12 h；
  - SFT 另行申请，并且只在学习器在 dev 上超过“提示 + guard”的 CI 时才申请；
  - 预注册指标与停止规则见文件。
