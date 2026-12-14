---
name: drv-gen
description: Generate board support package (BSP) and peripheral driver skeleton from a netlist, pinmux config, and datasheet for a target system (Linux / HarmonyOS Connect / FreeRTOS / LiteOS). Use when the user selects a target system for firmware generation.
---

# drv-gen — 网表 + pinmux → BSP / 驱动骨架

## 前置

- 输入：netlist.json、pinmux 配置、目标系统（用户选择）。

## 步骤（骨架，P2/P3 里程碑填充实现）

1. 按目标系统选模板（Linux device tree+BSP / HarmonyOS Connect 组件 /
   FreeRTOS 驱动骨架）；
2. 由 pinmux 配置填充模板参数，生成初始化代码与驱动骨架；
3. 核心外设集：LED / UART / GPIO / I²C / SPI / ADC；
4. 调目标系统工具链编译（core/compile），产出编译报告。

## 约束

- 生成物必须可编译（P2 验收标准）；
- 业务层留接口不实现（README 承诺范围）。
