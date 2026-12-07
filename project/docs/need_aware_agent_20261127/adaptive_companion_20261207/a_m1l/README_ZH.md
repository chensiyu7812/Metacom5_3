# NAC v1 M1l：12 个 fit 家族接入 Skill 六臂

复用 [M1k](../a_m1k/README_ZH.md) 已签封的 12 个受控实际帮助请求，完成技能适用性及对照审查，构建 **12 家族／72 条 NOT_RUN 六臂逻辑请求**。与 [M1h](../a_m1h/README_ZH.md) 的 6 个 fit 家族不重叠，fit Skill 材料累计 **18 家族／108 条逻辑请求**。这不增加 dev 的来源数，也不是 108 个独立样本或获批物理调用。

没有新增用户话语或自然目标：本批全部是已有受控输入，不能称为真人新反馈。主训练包仍是 `for_b_train_m1k` 的 **613 条＝519 辅助＋94 自然回复**；19 fit／6 dev 变化保持组、主 runtime 及所有历史封存保持。

## 适用性与六臂材料

本批包括具体沟通措辞、课程支持、可行连接方式等用户已明确请求的普通帮助。10 个匹配 TIP 信息／小行动结构，2 个匹配 NHS 实际问题解决；没有把未请求的注意练习强配为 WHO。仅需区分报告事实与未知动机的另一个 M1k 版本保留在原资料中，本批未确认其合理替代方法对照。

六臂为 context、context＋M、context＋matched K、context＋M＋matched K、context＋M＋generic、context＋M＋reasonable mismatched K。F 使用另一种合理普通支持方法，行为范围有重叠，不预设它更差；仍服从源方法前提及用户边界。

技能、generic 文本及 tokenizer 身份逐字节复用 `skill_text_controls_m1c`。既有两个原生 tokenizer 的独立指令长度记录均在 ±10% 内；未把此结果冒称为本批完整渲染 prompt 的成本或公平性实测。B 仍需绑定实际输入 IDs、renderer、解码和成本。

技能审查仅更新适用性，没有修改当前话语、先前冻结的目标、约束或组语义。底层原生回复曾在 M1k 组签封后读取；这些受控任务本身尚无实际回复。明确保留这一区别，不称为对已见回复的独立盲评。

## 验收与共享包

- 12 个实际任务的 owner／cutoff／历史／请求及资源 SHA 检查通过；六臂各 12 条，全部 NOT_RUN。
- 与旧 fit Skill 家族、dev Skill 家族及 12,655 个保护 owner 重叠为 0；与旧 fit/dev 六臂逻辑 ID 无重叠。
- 主 runtime、家族分配、组及受控编辑文件逐字节不变；A-only 规范和审查理由没有导出给 B。
- 原生规范仍为 84 条；受控 Skill 范围审查从 6 增至 18，总审查记录 102，不是 102 个原生样本。
- 本阶段无实现修改，保留 M1k 已通过的 84 项 CPU 测试／15 CLI 记录，实际执行本批产物断言；没有重复记作一次新测试运行。

共享 run ID：`20261207/nac_a_v1`。B 使用本批独立 case 和 request 包，保留 M1h 的旧 36 条请求。机器验收见 [A_DATA_READY.json](A_DATA_READY.json)。

| 私有产物 | manifest SHA256 |
|---|---|
| `data_m1l_fit_skill` | `2b77294726ccaece4109923958d6f0fa6da63bc785d9be85eaccb8227e4a85ee` |
| `fit_skill6_cases_m1l` | `987baba7dd5993a7a088ca895639dae3e459074024f441eb884c12881f92b61f` |
| `fit_skill6_requests_m1l` | `157c27223340c89df0e05671e4362e8ddb9a1cac57a523da879ae71ad6ab793a` |
| `for_b_fit_skill6_cases_m1l` | `824c00057d26d4c960194100d66f74adf0736581d3c86a6ba7979b13160bf4ac` |
| `for_b_fit_skill6_requests_m1l` | `43f268460ec99b06d91fa88057c7082e617d32605781e55f3542ad71c7e9a1f9` |
| `audit_m1l` | `8e8d8be142a14881527a8801d398a1ff6877750889b29fba51519760dbeb5185` |

producer commit：`cb8b626413606c8df7ed9142fa64bf292b3015ac`，生产代码干净。完整私有位置／用途／归属封印见 `EXCLUDED_INVENTORY_M1L.private.json`，SHA256 `decb881f25b1e6f09fb1142118a9d6d1bfbfba3a8cd86d46157324cbcfdc21da`。完整输入、目标、原始坐标及逐条理由保持私有。

这 12 个 source task 同时出现在 M1k 的 fit L0／L1M 清单中，但新六臂的资源目录不同。**未确认原生 prompt 或输出可复用**；只有 B 核对实际 renderer／native IDs／模型／解码后，才可复用或减少物理调用预算。

M1g 的 13 个 dev 家族／78 条六臂请求不变，新 40 家族 dev 目标仍未完成。本批没有新增模型、GPU、训练、付费或正式测试；B 签收 PENDING，目标、负例和 group-loss 标签须等实际 fit 回复及审查。继续自然监督、更多变化／保持组、归因和统计实现，不把材料就绪称为 NAC v1 完成。
