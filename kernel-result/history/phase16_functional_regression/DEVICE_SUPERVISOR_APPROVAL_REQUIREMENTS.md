# Phase 16B · 设备验证授权与拟执行操作

`DEVICE_TEST_AUTHORIZATION = PENDING_EXPLICIT_APPROVAL`。Phase 15 的计划原则批准用于准备。以下设备操作须等用户或对应 Owner 对目标、影响及范围作出明确批准。

| 审批项目 | 需要确认的事项 |
| --- | --- |
| 目标和窗口 | 内部 SDB 记录中的同一 Raspberry Pi 4 / ARMv7l / Non-RT，QB `20261125.130358`，专用或获准独占，确认账号、执行窗口和值守人。Public 归档不存设备网络地址 |
| 临时目录 | 允许在 `/var/tmp` 下创建单个 `kdbus-phase16.XXXXXX` 目录，权限 `0700`，以及 `preflight` 和五个命名用例子目录。实际检查可写且允许执行，挂载或策略拒绝时停止，由 Owner 指定另一路径 |
| 传输和执行 | 允许上传下表两个 ELF，校验 SHA-256，文件权限 `0700`。先运行 `kdbus-supervisor --self-check`，自检仅创建模拟子进程，不触碰 kdbusfs。可另行批准在自检开始后主动关闭本次 SDB 客户端连接，并在重连后读取同一次结果 |
| 五项 kdbus 操作 | 同一非 root 账号、串行运行 `hello`、`message-basic`、`sync-reply`、`name-basics`、`byebye`。允许打开 `/sys/fs/kdbus/control` 并创建短时 world-accessible test bus，使用合成 IPC 和名称，记录测试前后已有 bus 和日志 |
| 定向处置 | 允许监管器向已验证归属于本次用例的独立进程组发送 TERM/KILL，并回收。允许仅删除本轮临时目录中的已知上传文件和日志。组身份不明或任何残留无法解释时停止，交回 Owner |
| 结论范围 | 五项通过可提交直接 kdbus ioctl 功能证据。产品服务实际 transport、新旧 QB 同口径对照、Kernel Owner 构建代价接受意见仍有各自证据要求 |

| 本地候选文件 | 目标临时路径 | SHA-256 |
| --- | --- | --- |
| `work/kdbus-supervisor.armv7l` | `$STAGE/kdbus-supervisor` | `d6895150d9fcab253a4156b5cf0d0ad0698dc7c26a7d9d8c8c75289c89bb9265` |
| Phase 15 已校验 RPM 中的 `usr/libexec/linux-tizen-modules-source/tests/kdbus-test` | `$STAGE/kdbus-test` | `c9df48f29c59562b3bc6b755c5ed89d90ab879334e0c032eeb6ed5fd6ea751fe` |

按[复验文档](REPRODUCE.md)逐步执行：重新准入、建立临时目录、自检、取得设备实测回执后，再运行五项批准内容。自检预期 `TIMEOUT 1`，TERM 后最多 2,000 ms 看到 KILL，独立 PGID/SID 检查为空，已有 bus 身份相同。缺少相应证据即停在准入门。所有采集脚本在主机侧运行或通过 SDB 流式执行只读命令。RPM 保持在主机，已有 system/user bus、内核模块、系统及业务配置保持原状。
