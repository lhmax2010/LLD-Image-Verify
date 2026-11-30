# 共享 libLLVM 配置建议

**PM 建议决定 · 维持当前默认配置，结束本轮候选构建。** Clang 和 LLD 继续共用一个 `libLLVM.so.22.1`。此轮基于已归档的 66 项兼容性与固定产物校验评估单变量 RELR，两个 loader 的探针都通过。压缩重定位元数据使八进程混合 PSS 降低 2.05%，工具链安装文件减少约 3.76 MiB。启动中位变慢 5.63%，固定链接无可确认提速，且混合批次尾部观测更高。现有证据支持将 RELR 留作可复验的体积优化候选。 [技术报告](SHARED_LLVM_STARTUP_REPORT.md) · [原始数据与汇总](public-evidence/SHARED_LLVM_STARTUP_SUMMARY.csv)

**复议条件。** 如果后续有明确的工具链体积预算，或能够取得精确 Tizen x86-64 发布配方和支持的 loader 清单，可单独重新评估这项 DSO 链接参数。进入集成前应确认最低宿主 loader 支持 `GLIBC_ABI_DT_RELR`，复用 66 项矩阵与 kdbus 指纹，增加其他现有 ABI 消费者检查，并比较代表性混合构建的启动时间、尾部与峰值分摊内存。当前范围里的 startup 退化和样本较少的 P95 应一同进入取舍。 [兼容性矩阵](public-evidence/SHARED_LLVM_COMPATIBILITY_MATRIX.csv) · [混合并发汇总](public-evidence/SHARED_LLVM_MIXED_COHORT_SUMMARY.csv)

`-Bsymbolic-functions` 和 `-fno-semantic-interposition` 保留随上游工具链能力探测的配置；精准检查等待匹配的编译与链接命令。可见性裁剪需要 ABI 清单。PGO、ThinLTO 与共享库 BOLT 的收益没有量化，本轮不再开启构建。 [候选排序](SHARED_LLVM_CANDIDATE_RANKING.csv)
