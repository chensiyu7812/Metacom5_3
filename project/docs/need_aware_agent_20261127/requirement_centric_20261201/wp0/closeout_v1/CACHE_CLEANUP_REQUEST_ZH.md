# 独立申请：仅清理已列明的可重建缓存

**状态：申请材料已提交，尚未获清理批准，未执行删除或迁移。** 本申请与 RC-WP1 运行批准分开，不是启动实验的前置资格审查。依据研究者本轮指令，只涉及下列缓存，不涉及模型、实验、工作树或其他用户文件。

## 明确路径与实测占用

| 编号 | 申请范围（绝对路径） | 占用 | 影响 |
|---|---|---:|---|
| C1 | `/home/tokkio/.cache/huggingface/xet/https___cas_serv-tGqkUaZf_CBPHQ6h/chunk-cache` | 18.4621 GiB | 旧 Xet 分块缓存，失去传输复用收益；不含 Hugging Face hub 模型 blobs。 |
| C2 | `/home/tokkio/.cache/pip/http-v2` | 6.9076 GiB | pip HTTP 下载响应缓存；不修改已安装环境或 wheel 缓存，未来安装可能重新下载。 |
| C3 | `/home/tokkio/.npm/_cacache` | 0.1846 GiB | npm 下载内容缓存；不修改 node_modules、全局安装包或运行程序。 |
| C4 | `/home/tokkio/miniconda3/pkgs/` 下附录列明的 **32 个压缩归档文件** | 0.0851 GiB | 不删除父目录、已解压包、包索引或环境；未来可能重新下载归档。 |

合计实测占用 **25.6395 GiB**（27,530,149,888 字节，约 27.53 GB）。这是本次列明对象占用，不保证实际 `df` 释放量。系统盘本次可用 1.13 GiB；数据盘可用 181.23 GiB。

## 已完成的只读安全检查

检查时间：2026-12-01T08:47:08Z（2026-12-01 17:47 JST）。

- 三个缓存树及其路径组件均不是符号链接；没有跨设备条目、嵌套挂载点、特殊文件或非本用户所有的对象。普通文件未发现多重硬链接。
- 32 个 Conda 归档均为本用户所有的普通文件，链接数均为 1；逐文件清单保存设备号、inode、大小、修改时间与已分配块数。
- 检查 45 个同 UID 可见进程，未发现打开上述目标的句柄。两个进程的句柄目录无权读取，未读取其内容；也未读取任何进程环境变量或命令参数。该瞬时检查不能证明后台下载永远空闲。
- 本轮只扫描上述缓存与归档的元数据，没有检查或打开模型、实验结果、其它用户文件；没有运行任何清理命令。

## 获准后的有限执行规则

仅当研究者明确批准本清单后，才按本次对象清单执行。执行前重查相关下载／安装是否活动及路径、所有者、文件类型、设备号和 inode；仍无法排除在用状态的项目跳过并报告。出现身份改变、新挂载或链接时不跟随、不扩大范围，保留未知。

逐项记录清理前后容量、实际处理文件和跳过原因；不使用 `conda clean --all`、整目录 `pkgs` 清理或 Hugging Face hub 清理。不停止其他进程，不删除新出现而未列入清单的文件。缓存重新下载由未来正常使用触发，本申请不授权模型下载。

VS Code、`/tmp`、模型 hub、已解压 Conda 包、虚拟环境、历史工作树和旧结果均不在申请内。前次 VS Code 检查发现过在用句柄，故也不以 `.trash` 名称判断可删。

各工具对缓存的定义与范围可查 [Hugging Face](https://huggingface.co/docs/huggingface_hub/en/guides/manage-cache)、[pip](https://pip.pypa.io/en/stable/topics/caching/)、[npm](https://docs.npmjs.com/cli/v11/commands/npm-cache/)、[Conda](https://docs.conda.io/projects/conda/en/stable/commands/clean.html)。本机 Xet 是旧结构，具体删除边界以本清单实际路径为准；不是对新版本任意目录的通用建议。

## C4：32 个归档的完整白名单

以下名称均直接位于 `/home/tokkio/miniconda3/pkgs/`，不是递归通配符。

| 文件名 | MiB（实际占用） |
|---|---:|
| `_libgcc_mutex-0.1-main.conda` | 0.004 |
| `_openmp_mutex-5.1-52_gnu.conda` | 0.008 |
| `ca-certificates-2026.7.16-h06a4308_0.conda` | 0.105 |
| `ca-certificates-2026.8.13-h06a4308_0.conda` | 0.105 |
| `ld_impl_linux-64-2.44-h9e0c5a2_3.conda` | 0.711 |
| `libexpat-2.8.2-h7354ed3_1.conda` | 0.125 |
| `libexpat-2.8.4-h7354ed3_0.conda` | 0.125 |
| `libffi-3.4.8-h06d3fd0_3.conda` | 0.137 |
| `libgcc-15.2.0-h69a1729_8.conda` | 0.785 |
| `libgcc-ng-15.2.0-h166f726_8.conda` | 0.027 |
| `libstdcxx-15.2.0-h39759b7_8.conda` | 3.723 |
| `libzlib-1.3.2-h47b2149_0.conda` | 0.062 |
| `ncurses-6.6-hfaaeb4e_0.conda` | 0.875 |
| `openssl-3.5.7-h1b28b03_0.conda` | 5.465 |
| `openssl-3.5.8-h1b28b03_0.conda` | 5.477 |
| `packaging-26.2-py311h06a4308_0.conda` | 0.285 |
| `packaging-26.3-py312h06a4308_0.conda` | 0.367 |
| `pip-26.1.2-pyhc872135_0.conda` | 1.145 |
| `pip-26.2.1-pyhc872135_0.conda` | 1.141 |
| `pthread-stubs-0.3-h47b2149_2.conda` | 0.008 |
| `python-3.11.15-h17756b0_1.conda` | 29.465 |
| `python-3.12.14-hc5f7cf0_0.conda` | 30.312 |
| `setuptools-83.0.0-py311h06a4308_0.conda` | 1.594 |
| `setuptools-83.0.0-py312h06a4308_0.conda` | 1.562 |
| `sqlite-3.53.2-h795bf6d_0.conda` | 1.242 |
| `tzdata-2026c-he532380_0.conda` | 0.117 |
| `wheel-0.47.0-py311h06a4308_0.conda` | 0.074 |
| `wheel-0.47.0-py312h06a4308_0.conda` | 0.074 |
| `xorg-libx11-1.8.13-h65de747_0.conda` | 0.801 |
| `xorg-xorgproto-2024.1-h47b2149_2.conda` | 0.539 |
| `xorg-xorgproto-2025.1-h47b2149_0.conda` | 0.543 |
| `zlib-1.3.2-h47b2149_0.conda` | 0.090 |

技术留档：私有 `closeout_v1/cache_review/` 保存只读扫描、全部对象元数据和归档清单。研究者只需审批上表具体范围，无需逐项检查底层 JSON。
