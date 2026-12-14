---
name: pinmux-gen
description: Generate pin multiplexing (pinmux/pinctrl) configuration from a netlist and device datasheet. Use when the user wants pin configuration for a target SoC after sch2netlist produced a netlist.
---

# pinmux-gen — 网表 + 器件手册 → 引脚复用配置

## 前置

- 输入：`netlist.json`（sch2netlist 产物）与目标 SoC 的器件手册关键页
  （引脚功能表 / pinmux 表，由用户提供或 agent 联网检索）。
- 本 skill 依赖 sch2netlist 已完成。

## 步骤（骨架，P2 里程碑填充实现）

1. 从 netlist 提取目标芯片（按位号前缀或器件名识别主控）所在的网络；
2. 读器件手册的引脚功能表，按网络名语义匹配外设
   （如 `USB_D+` → USB 功能、`I2C_SCL` → I2C、`LCD_*` → display）；
3. 产出 `<工程>_pinmux.json`：每个外设的引脚复用 + 功能 + 电平参数；
4. 无法从手册确认的函数，报告"需人工确认"，禁止编造。

## 约束

- 只依据手册与网表推理，不确定处显式标注；
- 输出 schema 见 docs/设计方案.md（P2 里程碑定稿）。
