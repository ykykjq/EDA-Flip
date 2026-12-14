---
name: pinmux-gen
description: Generate pin multiplexing (pinmux) configuration from a JLCEDA Pro .eprj3 board — per-interface bus instance, signals, and the peripheral device on each net (e.g., I2C0 SCL/SDA → TCS4525_WT). Use after sch2netlist when the user wants pin config for driver development.
---

# pinmux-gen — 板级全景 → 引脚复用配置

## 输入

- `.eprj3` 工程目录（同 sch2netlist 的输入）；
- 产出：接口实例清单（总线、实例号、信号、外设器件型号），驱动工程师可直接消费——
  写设备树 pinctrl / 驱动初始化表。

## 步骤

1. 调用确定性核（脚本在本 skill 的 `scripts/` 下，工程目录作为参数）：

   ```bash
   python3 <skill-dir>/scripts/gen_pinmux.py <工程目录> -o pinmux.json
   ```

2. 校验输出结构：`{project, main_chip, interfaces:[{bus, instance, signals, nets, external}], summary}`。
   `interfaces` 为空或缺失关键总线（I²C/SD/eMMC）→ 报错并说明，不要编造。

3. 向用户汇报：接口实例总数、按总线分布、每个接口的外设器件。
   关键信息务必明示：哪个外设挂哪个总线实例（如 **PMIC RK809-5 挂 I²C0**、
   **eMMC 挂 eMMC 总线 CMD+D0-D7**、**WiFi AP6212 挂 SDMMC1 + UART1**）。

4. 若用户要设备树/驱动代码，继续走 drv-gen skill。

## 数据源说明（如实告知）

- 数据源：`pcb/PCB.epcb2` 的 PAD_NET（焊盘↔网络）+ 器件库 META.title（真型号）；
  SCH 页与 PCB 元件 id 空间不同，页级网表会丢数据，故直接用 PCB 数据；
- 接口实例由 RK3566 网络命名约定推导（`I2C0_SCL_PMIC` → I²C0.SCL）；
- 拉电阻等无源件已过滤，外设显示官方器件型号。

## 已验证样例

立创·泰山派RK3566（16 个接口实例）：I²C0→TCS4525（CPU 供电 DCDC）、
I²C1→AFC01（编码器座）、I²C2/I²C3→扩展排针、I²S1→RK809-5（PMIC）、
I²S2→AP6212（WiFi）、eMMC→SDINBDG4-8G、SDMMC1→AP6212、SPI3/UART 排针、
RGMII→以太网座、MIPI CSI→摄像头座。
