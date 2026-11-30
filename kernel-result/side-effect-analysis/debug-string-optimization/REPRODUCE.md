# 复验 LLVM 22.1.8 Debug String Merging 原型

## 从归档复核

在当前目录用 Python 3.12 执行 `python3 scripts/check_evidence.py`。脚本核对原始数据和中位数、P95，校验两份构建记录、补丁哈希、固定输出、偏移计数和兼容性矩阵。记录中的改善率以基线为分母，正号代表改善。95% 区间由 Phase 12 的配对 bootstrap 对同一块两臂重采样 4,000 次。

## 在原工作区运行

将本目录置于原工作区的 `side-effect-analysis/debug-string-optimization/`，与前序实验的同名相对目录配套。需要 LLVM 22.1.8 共享构建原始目录、Pinned SDK、冻结的 Phase 12 对象和 ARM 模块 SDK，及之前保存的 Tizen ARM root。依赖 GNU `readelf`、`objcopy`、`bwrap`、`qemu-arm-static` 和 `cohort-probe`。CPU affinity 为 4–7；子进程内存快照需要能 ptrace 自有进程。测量时避免并发编译及大 I/O。 [Phase 12 冻结重放](../../history/phase12_controlled_benchmark/REPRODUCE.md) · [共享基线材料](../lightweight-linkage/REPRODUCE.md)

已有结果请先另存；重放要求相关 `work/` 子目录是新建的。构建阶段写入独立的 archive 和二进制，前期实验构建和冻结输入作为只读来源。下面的步骤只重放已选定的链接及后处理。

```sh
mkdir -p work evidence public-evidence
python3 scripts/build_variants.py baseline
python3 scripts/make_profile_patch.py
python3 scripts/build_variants.py profile --patch work/diagnostic-scopes.patch
scripts/replay_namespace.sh python3 /debugmerge/scripts/profile_merging.py
python3 scripts/build_variants.py candidate --patch CANDIDATE_DEBUG_STR_LOOKUP.patch
scripts/replay_namespace.sh python3 /debugmerge/scripts/check_compatibility.py
scripts/replay_namespace.sh python3 /debugmerge/scripts/measure_merging.py
python3 scripts/replay_final.py
python3 scripts/check_evidence.py
```

`build_variants.py` 读取先前共享构建的编译与链接命令并复制 archive。候选只替换一个 archive member，诊断计时器和原子计数在独立的 profile 二进制中。原型不会参与 CMake 的产品构建。最终模块重放使用旧后处理脚本中的工具和参数，以 QEMU 显式执行 ARM 程序。原始 trace、逐用例 stderr 和私有工具路径留在本地 `work/` 与 `evidence/`。公开归档含统计、指纹、矩阵和原始基准数值。 [计时参数](public-evidence/benchmark-design.json) · [编译及依赖摘要](public-evidence/build-candidate.json)
