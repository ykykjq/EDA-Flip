---
name: drv-gen
description: Generate board support package (BSP) and peripheral driver skeleton from a netlist, pinmux config, and datasheet for a target system (Linux / HarmonyOS Connect / FreeRTOS / LiteOS). Use when the user selects a target system for firmware generation.
---

# drv-gen — 网表 + pinmux → BSP / 驱动骨架

## 前置

- 输入：netlist.json、pinmux 配置、目标系统（用户选择）。

## 步骤

1. 输入：pinmux-gen 产出的 pinmux.json（接口实例清单）；
2. 调确定性核（脚本在本 skill 的 `scripts/` 下）：

   ```bash
   python3 <skill-dir>/scripts/gen_bsp.py <pinmux.json> -o bsp/
   ```

3. 产出：设备树片段 `dts_snippets.dtsi`（pinctrl 节点结构确定，
   引脚号 TODO 占位待手册填充）+ 驱动骨架 `driver_skeletons.c`；
4. 向用户汇报：每个接口的驱动骨架注册要点（外设型号 → 驱动框架）。

## 当前实现范围

- Linux（RK3566）：I²C（regmap）/ eMMC（mmc）/ SDMMC（SDIO）/ UART /
  I²S / SPI / RGMII / MIPI 的设备树结构骨架；
- 引脚号一律 TODO（诚实原则：手册依赖项不编造）；
- HarmonyOS Connect / FreeRTOS / LiteOS：README 承诺范围，
  结构相同，引脚表由模型按目标平台手册填充（P3 里程碑）。

## 约束

- 生成物必须可编译（P2 验收标准）；
- 业务层留接口不实现（README 承诺范围）。
