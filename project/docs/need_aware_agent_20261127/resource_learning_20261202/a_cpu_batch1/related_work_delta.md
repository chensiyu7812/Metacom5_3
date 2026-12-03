# A：正文与公开资产核查（2026-12-02）

依据仅为 PR #55 固定提交 `a8852ac157f94f619dae5485e7b60eb0d3fbb936` 及研究者当日补充。已取得两篇完整 HTML，核对正文方法、实验及相关附录；以下不是数据卡摘要，也不是复现实验。

| 来源 | 已核对的重叠与差异 | 公开资产与实际限制 |
|---|---|---|
| [MemCalib v3](https://arxiv.org/html/2609.24259v3) | 已研究过度/不足利用，按原子区分 Ignore/Bound/Control；固定回复下消融原子，以双向似然变化分配 token 信用，再做 RL。本项目只能主张待验证的离线回复配对、相同正例 G1/G2、选择器×生成器归因，不能声称首次反事实利用学习。 | [官方实现](https://github.com/Quark-Medical/MemCalib/tree/8eb018c18e9da84ba24fc2278a3ed5f906e80e47) 已发布；启动示例为8 GPU或16 GPU，不能当作本机已可复现。代码 Apache-2.0。 |
| [ConMem v1](https://arxiv.org/html/2610.33432v1) | 对候选记忆构造相关/无关/风险未来问题，比较有无记忆的回复，再作质量与归因检查，用于存储决策。与本项目的使用边界及反事实证据重叠；本项目不引入它的在线探测链。 | 正文/附录报告1,079例、15,430次API调用，平均14.3次/例；累计API时间不是在线墙钟延迟。此次未定位官方代码/数据发布入口。§5.3.3的881正确与182+86错误、75.16%不自洽：后两者对应811正确；未擅自修正其成绩。 |
| [RealPref 官方仓库](https://github.com/GG14127/RealPref/tree/3493fe23c1a5cabee699bfb071c5d6b789e00dce) | 保持唯一新增外部行为评价域；这里只读README、树和评测代码，未打开测试答案。 | `test_data`有503个文件，100个用户子目录各5个文件。`judge.py`每个偏好–回复对象3项判定，每项最多3次尝试，默认gpt-4.1；金额须按实际token和获批服务报价核算。未发现独立LICENSE，README的使用说明不足以替代明确再分发许可。 |
| [ESConv 官方说明](https://github.com/thu-coai/Emotional-Support-Conversation) / 既有ESC资产 | ESConv原回复是普通人工对话，不能标为专家金标；仅补充本轮优先的G0 Direct自蒸馏。 | 本地1,300对话；复用项目现有train及EvoEmo排除清单。官方限定学术研究。ESC-Role八个权重分片俱在；ESC-RANK缓存含14个维度/语言目录及检查点，未加载权重、未运行评分。 |

唯一备用训练源已实际盘点：[MemCalib train](https://huggingface.co/datasets/ZiLaotou/MemCalib/tree/70050dd3fe824ad66c156a5bf67f87944ef38cd7) 完整文件13,500行，其中general 3,375（UltraChat 2,135、OASST1 427、OASST2 813）。发布字段含问题、记忆块、原子及rubric，未含chosen/rejected回复对或可直接复用的owner划分；本批接纳为L2 **0组**。数据标注CC-BY-SA-4.0，另有逐例上游归属，保留在私有核查材料中。不打开其test，不将general行数当作双向组数，不另找第二个备用库。

完整来源、版本与文件hash见本目录聚合回执及私有 `literature/`、`SUPPLEMENTAL_CENSUS.json`。本轮未付费调用、未声称复现任何论文成绩；科学增益仍为NOT_RUN。
