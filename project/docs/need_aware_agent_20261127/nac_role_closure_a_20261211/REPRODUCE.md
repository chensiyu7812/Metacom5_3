# CPU 复现与私有包

在 A 当前检出设置 `PYTHONPATH=project/src`。私有根目录为 `/opt/tokkio-data0/naa/20261211/nac_role_closure_a`；所有产物目录不可覆盖。公开仓库不含私有原文或逐例标注，因此重建需要原私有只读资产。

1. `scan_semantic_candidates.py --naa /opt/tokkio-data0/naa --protected ROOT/b9_audit_r1/new_protected_families.private.json --out NEW_SCAN`：全量扫描与两队列；关键词不产生标签。
2. 使用封存的逐例审核文件，`build_role_sources.py --pool POOL1 POOL2 --reviews REVIEWS --protected PROTECTED --out NEW_SOURCE`。`reviewed_cases` 保留完整父对象。7个受控关系在单独的 `controlled_relation_cases.private.jsonl`；与审核案例合并后调用 `carriers/package`，对应已封存 `for_b_reviewed_sources_r2`。
3. `recover_role_parents.py --naa /opt/tokkio-data0/naa --protected PROTECTED --out NEW_RECOVERY`：核对3,248行与精确父hash，保留旧seal。
4. `build_independent_dcy.py --root ROOT --out NEW_DCY`：只连接已经分别锁定的证据/计划、D/C、Y文件；检查锁定hash，不生成语义标签。`audit_independent_dcy_controls.py --package NEW_DCY --out NEW_CONTROLS` 在带NumPy/sklearn的CPU环境运行。
5. `build_native_preference_groups.py --source OLD/for_b_native_supply_r1 --protected PROTECTED --out NEW_PREF`：原生同输入评分分组与加权，无NLL标签。

实际角色编译固定使用 B 干净检出 `1502f5402ce1dda0a4f8cc15e315f00353c01bee`，以及 `/opt/tokkio-data0/tokkio_envs/paper1-judges-py312/bin/python`：

当前检出路径为 `/home/tokkio/.codex-worktrees/Metacom5_3-role-b-pin-1502`。为恢复B执行所需数据盘容量，A仅迁移自己创建的临时检出；旧收据中的原检出路径保留为执行时记录，提交身份不变。

```bash
python project/scripts/need_aware/adaptive_v1/b/compile_role_tasks.py \
  --package A_SOURCE_PACKAGE --out NEW_COMPILED --native
```

随后在 A 运行 `audit_role_meaning.py --b-tree B_PIN --source A_SOURCE_PACKAGE --compiled NEW_COMPILED --out NEW_MEANING`。它调用同一 parser/consumer，再对照A源对象检查；不会把B自身expect当独立语义Gold。旧开放反馈由正则猜测的闭集字段被暂扣。若编译器版本改变，必须重新审核，不能沿用当前准入。

`assemble_role_delivery.py --root ROOT --old OLD/for_b_mixed_final_v2 --out NEW_DELIVERY` 选择完全相同的B角色行与已有资格的回放，写最终逐行用途映射。`ARTIFACT_MANIFEST_PUBLIC.json` 提供实际私有路径、audience、文件SHA256和行数。

B真实学习入口仅执行CPU配置：

```bash
python project/scripts/need_aware/adaptive_v1/b/train_capability.py \
  --rows ADMITTED/role_tasks.private.jsonl --method C-cap --out NEW_PLAN --plan-only
```

C-pool 使用同样rows与seed。混训增加 `--mixed-fit ADMITTED/replay_fit.private.jsonl --mixed-forbidden ADMITTED/additional_forbidden.private.txt`。这些命令只做tokenizer、mask、划分、packing和预算估计，不执行训练、不申请设备。

验证使用 `naa-cpu-py311` 环境：

```bash
python -m pytest project/tests/test_nac_a_*.py project/tests/test_nac_data_*.py -q -o addopts=
python -m pytest project/tests/test_need_aware_*.py project/tests/test_naa_rc_*.py -q -o addopts=
```

DEV旧统计使用已有 `replay_v02_dev.py --rerun`，绑定原B `201cbfcc` 数据/统计模块，详见继承的DEV复现契约与本轮 `DEV_REPRODUCTION.json`；没有新增历史基准或修改旧数字。不要把 `--plan-only` 改成执行，A未授予模型运行权限。
