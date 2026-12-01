> **已被 A 的 `wp0/closeout_v1/CACHE_CLEANUP_REQUEST_ZH.md` 取代**（C1–C4 精确白名单，25.6395 GiB：只含 xet 的 chunk-cache、pip 的 http-v2、npm 的 _cacache 和 32 个 conda 压缩包，不含 torchinductor）。本提案和脚本 `dd135bc7`（已改名为 `cleanup_rebuildable_caches.SUPERSEDED_by_A_C1-C4.sh`）**不在申请或授权范围内**，作为历史保留；未执行，未删除任何东西。

# 系统盘可重建缓存清理提案（单独提交，**未执行**）

**现状**：`/`（879 GB）可用约 1–2 GB（100%）。本提案只涉及本用户（tokkio）的 5 处可重建缓存，合计约 **25.7 GiB**。清理不影响任何模型、环境、实验结果或工作树；以后需要时会重新下载或重新编译。

## 清理清单（2026-12-01 18:xx JST 实测）

| 路径 | 预期释放 | 文件数 | 最近修改 | 清理后果 |
|---|---:|---:|---|---|
| `~/.cache/huggingface/xet` | 18.46 GiB | 309 | 2026-11-11 | 下次从 Hub 下载时少了分块复用；已下载的模型都在 `hub/`，不受影响 |
| `~/.cache/pip` | 6.90 GiB | 1,743 | 2026-11-30 | 以后 `pip install` 会重新下载 |
| `~/.npm/_cacache` | 0.18 GiB | 1,015 | 2026-11-19 | 以后 `npm install` 会重新下载 |
| `/tmp/torchinductor_tokkio` | 0.08 GiB | 1,883 | 2026-11-13 | torch 编译缓存，下次使用时重新编译 |
| `~/miniconda3/pkgs/*.conda`、`*.tar.bz2`（**只含压缩包**） | 0.085 GiB | 32 | 2026-09-04 | 不触及已解压的包目录，各环境不受影响 |

## 安全检查结果（只读；`/opt/tokkio-data0/naa/20261201/agent_b_rc/disk/CLEANUP_SAFETY_CHECK.json`）
- 5 处路径中**没有任何文件被可见进程打开**（扫描了同一用户所有进程的 `/proc/*/fd`）。
- **没有** pip、conda、huggingface-cli、npm、git-xet 之类的下载或安装进程在运行。
- `~/.cache/huggingface/hub` 中**没有任何文件链接到 xet 缓存**，删除 xet 不会让已有模型失效。
- conda 没有自定义 `pkgs_dirs`，pip 没有自定义 `cache-dir`，以上都是默认缓存位置。
- 局限：其他用户的进程不可见；这些检查只反映当前时刻。因此清理脚本执行时会**重新检查一遍**，任何一项不通过就拒绝删除。

## 执行方式（需研究者批准）
批准后由 B 执行一次已准备好的脚本 `/opt/tokkio-data0/naa/20261201/agent_b_rc/disk/cleanup_rebuildable_caches.sh`（sha256 前缀 `dd135bc7`；目前权限为 0644，不可直接执行）。脚本做三件事：
1. 重新检查打开的句柄、下载/安装进程，以及 hub 是否有链接指向 xet。
2. 只删除上表的 4 个目录，并执行 `conda clean --tarballs`。
3. 打印清理前后的 `df`。

## 不在本提案内（需另行决定，不会被删除）
- VS Code 服务器缓存：有在用的句柄。
- `/tmp/pmrl1-*`（约 7.9 GB）：历史文档引用过这些路径，可能有证据价值。
- conda 环境与 `~/.local/lib`：在用。
- 可迁移到 `/opt` 的历史 worktree（约 27 GB）和 `~/models` 下的 8B 模型（15 GB）。
- 其他用户的目录（约 463 GB，系统盘最大的占用来源）。
- `/var/log`：由管理员处理。

本提案与 A 的独立调查（`amendment_v2/DISK_READONLY_AUDIT_ZH.md`，25.64 GiB）结论一致。
