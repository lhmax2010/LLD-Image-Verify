# 复验共享 libLLVM 重定位实验

## 复核归档数据

在本目录执行下列命令。只需 Python 3.12。脚本复核行数、固定 kdbus 指纹、66 项链接能力、Clang 对照、两臂共享映射登记和原始数据复算的中位数与 P95。95% 区间生成逻辑见计时脚本。

```sh
python3 scripts/check_evidence.py
```

## 在原工作区重跑

目录组织沿用 Phase 12 和 Lightweight Linkage 的工作区。将本目录置于同一工作区的 `side-effect-analysis/shared-startup/`。需要先按前一阶段方法准备 LLVM 22.1.8 SDK、原始 tarball、SDK 安装树、共享 LLD 可执行文件、`cohort-probe`、交叉 loader 与 QEMU。Phase 12 的 ARM 模块对象、响应文件、内核 SDK、Tizen accelerator 载荷及原计时器均从原阶段目录复用。实验不需要设备和镜像构建。 [共享基线准备](../lightweight-linkage/REPRODUCE.md) · [原工具链载荷](../public-evidence/toolchain-and-capability.json)

将已有输出另存后再运行，构建、兼容性和计时命令要求新建输出子目录。需要 `bwrap`、`readelf`、可用的用户命名空间、对自有进程的 ptrace 和 CPU 0–7。实验依赖与当前机器不同的情况下先检查路径和 CPU 集合，记录变更。

```sh
mkdir -p work public-evidence evidence
python3 scripts/audit_elf.py --published-only
scripts/replay_namespace.sh python3 /startup/scripts/loader_pilot.py --pilot-only
python3 scripts/build_pair.py
python3 scripts/audit_elf.py
scripts/replay_namespace.sh python3 /startup/scripts/loader_pilot.py
scripts/replay_namespace.sh python3 /startup/scripts/check_compatibility.py
scripts/replay_namespace.sh python3 /startup/scripts/measure_startup.py
python3 scripts/check_evidence.py --rebuild-size
```

`scripts/build_pair.py` 验证源码 SHA-256，提取 `llvm-shlib` driver 与版本脚本，复用同一批 SDK 归档，随后只变更 DSO 链接的 RELR 选项。LLVM 库加载顺序由启动环境控制，原文件保持可供参考。实验实际加载的单份 DSO 由 loader trace 和每个混合进程的映射文件与 inode 检查双重验证。不要并行执行构建、其他测量或大型 I/O 与计时命令。快照只读，`/boot`、`/light`、`/phase12` 和 `/emul` 为隔离环境映射。完整 linker argv、glibc trace 与进程映射留在本地 `work/` 和 `evidence/`，公开包使用已汇总的记录。 [构建配置](public-evidence/build-config.json) · [实验参数](public-evidence/benchmark-design.json)
