# RMX2121CN · PixelOS 17.0 ALPHA1

本地测试包以 PixelOS 17.0 的 nemo 框架为基础，配合 RMX2121CN 的 vendor、odm 和现有 4.14.186+ 引导环境。只在本地生成 PC 版原始 super。**尚无本版本的真机启动记录。**

## SELinux 迁移

最初的 255 个冲突位置来自 API 31 版策略与 Android 17 的组合。重新计算了 15 组被编译器截短的匹配列表，并逐一核对总数。针对已审核的这一组输入，收窄 185 条 allow 的适用范围。保留 Android 17 与硬件厂商的 neverallow，并将 66 条旧版平台断言的适用范围按新版框架已有授权作调整。没有增加 allow 授权，未配置 permissive 域。

[migrate_policy.py](../tools/migrate_policy.py) 只接受内置 SHA-256 清单对应的十份初始 CIL 文件，包括空映射文件。输入目录内使用脚本中 `checked` 所列编号文件名。日志来自按相同顺序以 `/policy/NN-名称.cil` 路径执行的首次严格编译。工具检查初始规则位置、诊断计数与迁移结果的固定摘要。不要应用到不同版本的 vendor 或框架。所有输入、输出、冲突日志都保存在私有目录。

```sh
python3 tools/migrate_policy.py /private/policy /private/baseline.log /private/overlay
```

替换迁移后的 00、08 和 09 三份文件后，使用 `secilc -m -M true -G -c 30` 重新编译。此次严格编译退出码为 0。生成的 1,609,140 字节策略已写入 odm，同时更新对应 plat、system_ext 与 product 的匹配摘要。编译成功仍需通过真机日志检查运行时拒绝。

## 网络

使用 [17.0 组件构建](https://github.com/lbdslbds/pixelos-rmx2121cn/actions/runs/53003183807) 的 `netd.o` 作元数据输入。下列命令仅处理两份 ELF 对象，依赖 pyelftools。

```sh
python3 tools/network_metadata.py /private/ci/netd.o --original /private/original/etc/bpf/mainline --out /private/integrated
```

保留原版 BPF 程序指令、重定位、BTF 和映射，只同步进出方向两条 4.9 至 4.19 流量统计记录的 SDK 上界。使用 PixelOS 自身的 netbpfload、libnetd_updatable 与 service-connectivity.jar，在本地对照 API 37 和内核 4.14 做二进制适配。48 个 ARM64 版本比较模拟用例通过。关闭依赖 BPF 环形缓冲区的本地网络事件监听与回环访问统计。

本地重封装 Tethering APEX，使用独立开发签名。检查了 APK v2/v3 签名、AVB 载荷哈希树、4 KiB 对齐和 EROFS 文件回读。移除旧服务的预编译缓存，保留内核对 BPF 的实际验证。需要上机检查 `bpf.progs_loaded`、netd 与 ConnectivityService。公有工作流只编译源码组件和测试工具，不包含生成完整固件所需的本地输入。

## PC 安装器与分区

- 三份 ext4 与两份 EROFS 均通过文件系统检查。移除内核不支持的 blkio 控制器配置，使用已有的 v1 内存控制器。对 3,536 份 ARM ELF 做了按位数和库名的依赖检查，仍需检查运行时链接命名空间、符号与 HAL。
- 沿用 8000 MiB 原始 super 布局，核对四份 LP 元数据和五个分区的 SHA-256。PC 版只替换 super，要求已验证的 ALPHA5 引导组合及 OrangeFox。
- [安装器模板](../tools/Flash.template.ps1) 需要本地打包器绑定清单，不可单独运行。写入前完整备份旧 super 并校验。32 MiB 分块传输，元数据所在的第一块最后写入。最终回读整个分区。回退只覆盖 super，个人数据必须另行备份。
- [模拟存储测试](../tests/installer.ps1) 使用内存中的虚拟数据，覆盖备份、传输故障、回退和设备检查。测试不启动 ADB，也不需要硬件。

厂商兼容矩阵列出的旧 HIDL `android.frameworks.schedulerservice` 未在所检查的 PixelOS 框架清单中单独声明。原先的本机开发基线也有这一差异。尚未通过完整 VINTF 或真机验证。屏幕、数据解密、通话、无线网络、相机和指纹状态均待确认。
