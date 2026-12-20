---
name: drv-gen
description: Write real driver code into a Linux/OpenHarmony kernel source tree (or generate BSP skeletons when no tree is given) from a netlist and pinmux config. Use when the user selects a target system and provides a kernel source tree path for firmware generation.
---

# drv-gen — 网表 + pinmux → 真驱动代码 / BSP 骨架

## 前置

- 输入：pinmux-gen 产出的 pinmux.json（接口实例→外设器件清单）。
- 两种模式：**源码树模式**（用户给了内核源码树路径，写真代码并编译）
  与**骨架模式**（无源码树，生成到当前目录）。

## 模式一：源码树（真驱动 + 编译固件）

用户提供内核源码树路径（含 Makefile 与 arch/）时：

1. **读 SoC 定义**：先读 `arch/arm64/boot/dts/rockchip/` 下主控 SoC
   dtsi（如 rk3566.dtsi / rk3566-pinctrl.dtsi），从中查证引脚号/寄存器
   基址/中断号——**查得到的必须用真实值，查不到才标 TODO**；
2. **写板级 DTS**：基于 SoC dtsi 与 pinmux.json 的接口实例，在
   `arch/arm64/boot/dts/rockchip/` 新建板级 dts（include SoC dtsi，
   使能用到的外设节点 + pinctrl + 外设子节点，如 PMIC RK809 挂 I2C0）；
   修改 `arch/arm64/boot/dts/rockchip/Makefile` 挂接新 dts；
3. **写真驱动**：为板上外设写真实驱动代码（优先复用内核已有子系统：
   drivers/leds、drivers/input、drivers/net 等；没有的写 platform/i2c
   client 驱动），接入对应目录的 Kconfig 与 Makefile；
4. **编译**（出错自愈：读完整错误输出→修复→重试）：
   - defconfig：`make ARCH=arm64 CROSS_COMPILE=<链> defconfig`；
   - DTS：`make ARCH=arm64 CROSS_COMPILE=<链> dtbs`；
   - 驱动：`make ARCH=arm64 CROSS_COMPILE=<链> M=<驱动目录> modules`；
   - 时间允许编 Image：`make ARCH=arm64 CROSS_COMPILE=<链> -j$(nproc)`；
5. **产物汇总**：把 .dtb/.ko/Image 复制到工作目录 `firmware/` 下。

## 模式二：骨架（无源码树）

```bash
python3 <skill-dir>/scripts/gen_bsp.py <pinmux.json> -o bsp/
```

产出 `dts_snippets.dtsi`（pinctrl 节点结构，引脚号 TODO 占位）+
`driver_skeletons.c`（驱动骨架与注册要点）。

## 其它目标系统（OpenHarmony / FreeRTOS / LiteOS）

按该平台框架自主生成等价板级适配文件（如 OH 的 HDF 驱动 + HCS 配置 +
pinctrl dtsi，参考已归档样例 samples/taishan-openharmony/），并说明依据。

## 约束

- 引脚号/寄存器/中断：**源码树 SoC dtsi 查证优先**，查不到标 TODO
  并注明需查手册，绝不编造；
- 编译失败必须走自愈（读日志→修复→重试≤5 次），最终如实汇报成败；
- 生成物必须尽量可编译（验收标准）；
- .eprj3 工程只读。
