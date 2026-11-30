# LLD 副作用诊断复验

在本目录执行。复验依赖同工作区 Phase 12/13 已冻结数据及 Phase 12 的 SDK、工具和低占用计时器。运行中以只读挂载使用上述依赖，所有新输出写入本目录 `work/`。工具载荷和对象的 SHA-256 用来拒绝不匹配环境。公开证据提供样本和聚合，原始地址、线程 ID、宿主路径、ELF 产物及未处理的插桩日志留在本地。 [Phase 12 准备说明](../history/phase12_controlled_benchmark/REPRODUCE.md) · [载荷身份](public-evidence/toolchain-and-capability.json)

## 主机重放

依赖非 root Linux x86-64、`bwrap` 用户命名空间、`cc`、Python 3、同一受控库环境，以及可用 CPU 4–7。`memory_probe.c` 使用 tracee 自愿的 `ptrace` 与 x86-64 ELF 入口断点。配对性能计时与插桩运行分开。每次选择新的空运行目录；`check_optimization_flag.py` 的默认结果路径为 `work/flag-check/`，需要未存在。

```bash
mkdir -p work
cc -std=c11 -O2 -Wall -Wextra -Werror -o work/memory-probe scripts/memory_probe.c
cc -std=c11 -O2 -Wall -Wextra -Werror -o work/child-env scripts/child_env.c
cc -shared -fPIC -std=gnu11 -O2 -Wall -Wextra -Werror -o work/bfd-probe.so scripts/bfd_probe.c -ldl
cc -shared -fPIC -std=gnu11 -O2 -Wall -Wextra -Werror -o work/allocation-probe.so scripts/allocation_probe.c
bash scripts/replay_namespace.sh /usr/bin/python3 -B /analysis/scripts/profile.py /analysis/work/direct-new
bash scripts/replay_namespace.sh /usr/bin/python3 -B /analysis/scripts/loader_contrast.py /analysis/work/loader-new
bash scripts/replay_namespace.sh /usr/bin/python3 -B /analysis/scripts/allocation_contrast.py /analysis/work/allocation-new
bash scripts/replay_namespace.sh /usr/bin/python3 -B /analysis/scripts/check_optimization_flag.py
```

`profile.py` 校验冻结响应文件、对象、SDK 资源与两个工具。对照和变体通过同一 guest 路径访问派生 `.debug_str` 对象，其 ELF 节头之外字节保持一致。采样脚本同时校验固定对照的完整输出摘要，干预输出在同模式内固定。RSS 来自 Phase 12 的 `wait4` 计时器；测量内含 fork/exec。`loader_contrast.py` 通过相同小型 exec 包装仅在干预子进程中注入 `LD_PRELOAD`，禁止把父计时器自身的 DSO 高水位带入实验。

`allocation_contrast.py` 默认使用本归档的派生对象清单及变体摘要作独立比对。该插桩仅累计发布运行库经动态 `malloc/calloc/realloc` 路径的成功请求，记录直接调用者所属 ELF，数据不用于时长或 RSS 判定。Time Trace 使用 `--time-trace-granularity=0` 的 `Total` scope，保留属主边界。BFD scope 在单独运行中用导出函数 wrapper 计时，不使用这些结果估计未插桩 wall。 [插桩源文件](scripts/allocation_probe.c) · [BFD 插桩](scripts/bfd_probe.c)

以下命令在实验副本上生成新聚合。该脚本会在指定 `public-evidence` 的父目录生成两份 breakdown CSV，使用一个新的输出父目录就能保留原报告。历史数据只读取。复制 `derived-inputs.json` 等聚合结果时，应对公开路径再次检查脱敏。

```bash
mkdir -p work/reduced-new
python3 -B scripts/summarize.py work/direct-new work/loader-new work/allocation-new work/reduced-new/public-evidence
```

## 检查边界

- [耗时细表](LLD_TIME_BREAKDOWN.csv) 中 `loader_cycles` 属于 glibc loader，`us` 属于计时 scope，`ms` 属于进程 wall 或 CPU 路径。`unresolved_scope` 留空表示未单独计量。
- [内存细表](LLD_MEMORY_BREAKDOWN.csv) 中 `max_sampled_rss` 取每次诊断运行中 RSS 合计最大的已捕获快照。RSS、PSS、映射 VA 大小、累计请求与 `wait4` high-water 使用独立指标。组间中位差按同一种采样方法解释。
- 32 个配对块在块内打乱顺序，沿用 Phase 12 的 4,000 次成对重采样估计中位数比率，`improvement_pct` 正值表示变体改善。公开摘要保留符号。启动代理和完整链接的差值是量级参考。
- 在授权的 profiling 主机执行 `perf stat -e task-clock -- /usr/bin/true` 及 `perf record -e cpu-clock:u -- /usr/bin/true` 确认采样权限。在本轮宿主两条命令均被拒绝。若以后可取样，先用固定 ELF 并保留配对、正确 debuginfo、输出摘要，再以独占 CPU time 分析未覆盖的阶段。
