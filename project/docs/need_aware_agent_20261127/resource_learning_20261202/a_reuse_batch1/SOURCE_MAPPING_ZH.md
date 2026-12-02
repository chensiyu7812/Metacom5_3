# 来源、字段与复用边界

| 原来源字段 | 导出字段/用途 | 不自动推导的内容 |
|---|---|---|
| MemCalib `id/domain/source_dataset` | `example_id`、train/general 筛选、逐来源数量、固定 revision/hash/line | query hash 不代表已知原始 person |
| `memory_blocks[].parent_memory_id/atom_ids/memory_text` | 原块保留；原子覆盖/父级链接检查；natural student messages | 不把标签/rubric放进 student 输入 |
| `memories[].atom_id/text/u_star` | 原文保留；A→Ignore、B→Bound、C→Control；辅助 `chosen` 为 atom→level JSON | 这里 A/B/C 是原子标签，与研究者 A/B 无关；不是自然回复 |
| `usage_rubric` 全字段、`memory_action` | 原样保存；G0 clean teacher 及后续来源/行为检查 | correct 不等于时间偏好变化；rubric不是已生成答案 |
| PrefEval `preference/question/response_to_q` | 唯一连接偏好族；user 输入；`chosen` 为原回复或精确前缀，附字符区间 | 不续写截断尾部；不自动认可教师答案 |
| PrefEval `SFT/train_sft.py` topics/split | 原样复现 16/4 topic 分割，另保留旧冻结偏好族 | 不按文件数量重复计算不同 turn 长度版本 |
| 旧 PM `source_row/target/query/delivered_*_sha256` | 同 train 原始记录连接；query/target/证据逐字核验；现有 runtime task/store | 不批量恢复旧弱目标，不把一般建议标成已知个人事实 |
| ESConv 原 train 人工回复 | 沿用既有 400 条补充、40 条 tune 隔离 | 人工回复不是专家监督或 G0 自蒸馏 |
| 共享 reader 合同 | `example_id/group_id/owner_id/split/messages/chosen/rejected/pair_mask/source_ids/source_type/source_family/provenance/verification` | 本批 G1 不要求 L2，不用有争议负例凑数 |

`verification` 区分程序核查、A 有限抽查和独立人工；`target_origin` 区分来源模型回复与 ESConv 人工回复；`training_eligible` 只在最终 release 内允许训练接口读取。`memcalib_supervision.fit.jsonl` 和 `memcalib_atom_labels.fit.jsonl` 均明确不是自然 reader fit；辅助标签如要训练仍须单独配置/预算，不静默改变 G1 定义。

## 已核查的官方来源

- MemCalib 固定数据 revision `70050dd3fe824ad66c156a5bf67f87944ef38cd7`，完整 train 文件 SHA-256 `deb5ea73e6c9aa3cec64bef128d88d8766ada1e6c81c6337de0fbacb3c426292`；仅取 general。数据卡为 CC BY-SA 4.0，仍须保留上游署名/条款；general 来源表列 UltraChat MIT、OASST Apache-2.0。原始回复没有发布，原始个人定位不完整。[官方数据卡](https://huggingface.co/datasets/ZiLaotou/MemCalib/blob/70050dd3fe824ad66c156a5bf67f87944ef38cd7/README.md)、[官方署名](https://huggingface.co/datasets/ZiLaotou/MemCalib/blob/70050dd3fe824ad66c156a5bf67f87944ef38cd7/ATTRIBUTION.md)。
- PrefEval 固定 `50795054b5ff5f418d2b768a331d71e480f93331`，许可证 CC BY-NC 4.0；按非商业研究范围保留来源与变更说明。SFT README 说明 reminder 生成，文件名标 `mistral8x7b`，精确生成 checkpoint/finish_reason 未发布；训练脚本里的 Mistral-7B 不能当作教师权重身份证明。没有复用其 8k 截断 collator，也未复用来源/heldout共享关系不充分的 inter-turn 背景。[SFT](https://github.com/amazon-science/PrefEval/tree/50795054b5ff5f418d2b768a331d71e480f93331/SFT)、[LICENSE](https://github.com/amazon-science/PrefEval/blob/50795054b5ff5f418d2b768a331d71e480f93331/LICENSE)。
- PersonaMem-v2 沿用现有固定 revision `ed956dea41521fc4499acbc63f966e0fd3c053ba` 和已有来源记录；源回复是官方合成数据目标，不能称人类回复。本批没有下载任何模型权重。[官方来源](https://huggingface.co/datasets/bowen-upenn/PersonaMem-v2/tree/ed956dea41521fc4499acbc63f966e0fd3c053ba)。ESConv 是原有人工补充，官方许可为 CC BY-NC 4.0。[官方许可](https://github.com/thu-coai/Emotional-Support-Conversation/blob/main/LICENSE)。本批仅公开聚合与哈希，不发布私有原文。
- KnowPO 固定 `44a7059c731e6f1226f8a8a31ebab7404256c125`，递归官方树中未发现 LICENSE；本批没有将其源码/提示复制进公开仓库。`generate_negative.py` 包含 OpenAI 调用；相关路径存在 `os.join` 用法，不能称开箱即用的离线生成器。`generate_dpo_dataset.py` 的负例接纳依赖答案/文档字符串条件，不能直接用于主体或权限语义标注。[官方仓库](https://github.com/Nostradamus4869/KnowPO/tree/44a7059c731e6f1226f8a8a31ebab7404256c125)、[构造代码](https://github.com/Nostradamus4869/KnowPO/blob/44a7059c731e6f1226f8a8a31ebab7404256c125/generate_dpo_dataset.py)。
- PersonaMem-v1 备用机制固定 `d07e6ade22e85e0e5d562247323a9c3e07553226`，代码 MIT；已核查 `prepare_data.py`、官方 runner、update-marker 与 LICENSE。`prepare_data_on_other_topics` 按初始/下周/下月/下年扩展一般与主题历史；不能把对已发布测试数据添加 update marker 当作新训练场景。该入口仍需生成模型、独立 persona 来源与新输出目录，本轮未运行。[构造入口](https://github.com/bowen-upenn/PersonaMem/blob/d07e6ade22e85e0e5d562247323a9c3e07553226/prepare_data.py)、[MIT 许可](https://github.com/bowen-upenn/PersonaMem/blob/d07e6ade22e85e0e5d562247323a9c3e07553226/LICENSE)。
