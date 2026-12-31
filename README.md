# PixelOS 17 · realme X7 Pro RMX2121CN

国行真我 X7 Pro 的非官方移植工程，目标平台为 MT6885，沿用 Linux 4.14.186+。**当前仅供开发，没有可刷入的 ROM。** 不要将 realme 6 的安装包、固件或启动镜像刷入本机。

## 云端编译

在 [Actions](https://github.com/lbdslbds/pixelos-rmx2121cn/actions/workflows/components.yml) 中手动运行 `PixelOS 17 • RMX2121CN components`。也可以在本仓库运行以下命令。

```bash
gh workflow run components.yml --ref main
```

工作流只需读取仓库，使用两台标准 Ubuntu 构建机。每个分支单独拉取指定提交并应用对应的 Connectivity 补丁。

| 分支 | 源码记录 | 用途 |
| --- | --- | --- |
| 17.0 | [seventeen](sources-17.0.json) | 对照 2026-11-14 的官方 nemo 构建。按日期选取上游提交，未经官方完整构建清单核实 |
| 17 QPR2 | [seventeen-qpr2](sources.json) | 检查新版代码、产品入口、分区参数和 VNDK 31 依赖 |

每组产物包括 `netd.o`、`clatd.o`、`offload.o`、`dscpPolicy.o`、仅含映射的 `test.o`、ARM64 只读检测工具 `rmx2121-kernel-check` 和校验清单。查看 `selection.json` 可检查 4.14.186 对应的程序。17.0 的映射记录为 192 字节，QPR2 为 180 字节，两个版本须分别使用。

17.0 的 `netd.o` 校验覆盖官方底包的 35 个映射和 50 个程序的元数据。只允许两条旧内核流量统计程序的 SDK 上界发生变化。详情见[首轮开发记录](docs/bringup.md)。

工作流会编译 BPF C 源文件和使用内核版本头文件的检测工具。加载器、netd 用户态库、Java 服务和整个 Tethering APEX 尚未重编。Make 配置检查不覆盖 Soong 或 VINTF。内核能否实际加载程序需要真机验证。

## 本地输入

[设备目录](device/realme/RMX2121CN) 定义 `custom_RMX2121CN`，使用 boot v2、独立 recovery、动态分区、32/64 位应用和 F2FS v1 文件加密。配置仍在开发，硬件分区采用预编译输入。

1. 使用 Python 3.11 以上版本。将私有输入和编译工作区放在公开仓库外。
2. 使用 [stage_inputs.py](tools/stage_inputs.py) 的 `--boot`、`--dtbo`、`--vendor`、`--odm` 和 `--tree` 参数准备本地输入。工具依照 [固定摘要](device/realme/RMX2121CN/inputs.json) 验证 ALPHA5 基线，单独提取内核和带表头的 DTB，保留原厂 DTBO。不复用原系统 ramdisk。用 `--verify --tree <工作区>` 复核。
3. 混合移植只读取 [PixelOS 官方清单](https://github.com/PixelOS-AOSP/official_devices/blob/66b146bcbee4bc913efcf73ef135f9fcae8889f9/API/updater/nemo.json) 中的 17.0 完整 OTA。`tools/extract_system.py` 依赖 Python 包 `brotli`，校验归档后仅拆出 system、system_ext、product。保留原件，所有实验在副本上完成。
4. [prepare_framework.py](tools/prepare_framework.py) 接收解出的框架元数据目录、目标机硬件文件目录和独立的输出目录，生成文件覆盖层与排除清单。输入需保留 `system/system`、`system_ext`、`product` 和 `vendor` 的相对结构。

## 当前边界

本地离线试组装沿用目标机 8000 MiB super 和原有元数据布局。已检查三个 ext4 文件系统和五个逻辑分区的逐字节回读。保留目标机 vendor、odm，补入 VNDK 31、FCM 4，并排除供体更新器及部分机型专用覆盖包。测试文件没有可用的启动验证链。

SELinux 合并处理了七处重复路径。按 Android init 参数离线编译可生成策略，启用完整 neverallow 检查时仍有 255 处失败，详见开发记录。后续需要处理跨版本策略、Tethering APEX 集成、VINTF、启动镜像、AVB 与硬件验证。请勿把组件或离线分区作为安装包使用。

设备原始备份、厂商二进制、Google 应用、签名材料和真机日志均留在本地。源码清单和补丁基于 [PixelOS](https://github.com/PixelOS-AOSP/android_manifest) 及 AOSP，上游代码遵循各自许可。
