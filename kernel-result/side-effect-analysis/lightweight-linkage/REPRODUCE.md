# Lightweight linkage · 本地复验

工作目录为本目录。Phase 12 输入、SDK 与计时器在工作区上两级的 `phase12_controlled_benchmark/`。原构建数据以只读方式挂载；用新的 `work/` 子目录复验。Linux x86-64 主机需要可用 CPU 0–7、用户命名空间、`bwrap`、`ptrace` 子进程权限、`cc`、`objcopy`、`readelf`、Python 3、`qemu-arm-static` 和 `qemu-aarch64-static`（也识别 `qemu-arm64-static`）。 [固定输入的原始准备方法](../../history/phase12_controlled_benchmark/REPRODUCE.md)

## 取得同版本 SDK

构建使用 LLVM 22.1.8 上游 release 的 `lld/`、`cmake/`、`libunwind/include/`，解压到 `work/source/`。压缩包 SHA-256 为 `922f1817a0df7b1489272d18134ee0087a8b068828f87ac63b9861b1a9965888`。使用 [构建配置](LLD_LINKAGE_BUILD_CONFIG.json) 中的 apt.llvm.org 包名、版本、公开相对下载地址和 SHA-256。包文件留在 `work/packages/`，以 `dpkg-deb -x` 解包至 `work/llvm-sdk/`。把相同字段保存为 `work/packages/apt-index.tsv`，列为 package、version、download_path、sha256，以 Tab 分隔。

Ubuntu 支持包留在 `work/deps/`。用配置中记录的版本和 SHA-256 校验，普通支持包解至 `work/llvm-sdk/`。`libc6-armel-cross` 和 `libc6-arm64-cross` 单独解至 `work/cross-runtimes/` 用于运行合成测试。实验按包清单解压，无需安装系统软件。 [LLVM 22.1.8 release](https://github.com/llvm/llvm-project/releases/tag/llvmorg-22.1.8) · [SDK 包源](https://apt.llvm.org/noble/)

## 构建与复验命令

```bash
bash scripts/build_ab.sh
python3 -B scripts/build_small_dso.py
cc -std=c11 -Wall -Wextra -Werror -O2 scripts/cohort_probe.c -o work/cohort-probe
bash scripts/replay_namespace.sh /usr/bin/python3 -B /light/scripts/compatibility.py /light/work/compat-rerun --include-small-dso
bash scripts/replay_namespace.sh /usr/bin/python3 -B /light/scripts/benchmark_ab.py /light/work/bench-rerun /light/work/compat-rerun --include-small-dso
python3 -B scripts/build_metadata.py work/metadata-rerun --include-small-dso
```

`build_ab.sh` 只编译共享版 LLD。组件配置生成自己的链接命令；`relink_component.py` 核实所有生成命令差异仅为 SDK 的传递 `-isystem` 参数，并用共享版已经编译的 `.o` 与 `.a` 执行最终链接。两组对象清单 SHA-256 一致。独立小 DSO 原型以同一组件归档与 driver 链接输入为基础，需使用新的 `work/variants/small-dso/` 目录。A/B 的核心复验可省略小 DSO 命令及相应 `--include-small-dso` 选项。

## 指标口径

- `LLD_LINKAGE_BENCHMARK_RAW.csv` 是非插桩单进程测量，包含 `wait4` peak RSS。Median、nearest-rank P95 和 4,000 次成对 bootstrap 置于对应摘要，改善百分比正值表示低于共享版。
- `LLD_LINKAGE_COHORT_RAW.csv` 中 `natural` 记录同一启动栅栏释放后整个批次 wall。`held` 分开运行，在每个子进程的 `PTRACE_EVENT_EXIT` 保留内存映射，所有组员同时停止后读取 `smaps_rollup` 与分 DSO 数据。PSS 和 Private Dirty 对应退出前共处视图；这些数据不作为自然构建的峰值。子进程逐次 peak RSS 留在 `cohort-processes.csv`，同一批次各任务的峰值不在同一时刻，避免求和当作峰值。
- [动态链接证据](public-evidence/dynamic-linkage.json) 同时记录 `DT_NEEDED`、可执行文件的动态重定位、解析后的共享依赖及 glibc startup 统计。动态重定位处理数与所有 ELF 表项的静态数量口径不同。
- 安装体积取相同运行包树、剔除重复硬链接后所有普通文件字节数。系统库、开发用静态归档和压缩归档开销均在口径外。
- 本地 `evidence/build/` 保留完整 CMake cache、编译命令、链接和对象摘要，`work/` 保留原始 `smaps`、ELF 产物和测试日志。公开侧只保留可复核的聚合、路径无关摘要和脚本。
