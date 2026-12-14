# AGENTS.md — EDA-Flip 工作区指令（pi / Claude Code 通用）

本仓库是 EDA-Flip：解析嘉立创EDA .eprj3 原理图 → 板级全景 / 引脚复用配置 /
Linux BSP 驱动骨架的 Agent Skill 工作流。

## 可用 skills（本仓库 skills/ 下，标准 Agent Skills 格式）

- **sch2netlist**：.eprj3 → 网表 + 网络拓扑图（确定性核，秒级）
- **pinmux-gen**：板级全景 → 接口实例（哪个外设挂哪个总线实例，如 I²C0→PMIC）
- **drv-gen**：pinmux → Linux 驱动骨架（设备树片段 + 驱动骨架，引脚号留 TODO）
- **flash-via-relay**：刷机闭环（探测 relay，存在则自主刷机，无则生成刷机说明）

## 标准工作流（解析 → 引脚 → 驱动）

1. 用户给 .eprj3 工程目录 → sch2netlist 解析
2. pinmux-gen 出接口实例清单
3. drv-gen 出 BSP/驱动骨架（RK3566 Linux）
4. 刷机（可选，flash-via-relay）

## 约束

- 确定性核（core/、skills/*/scripts/）只读工程文件，不修改；
- 解析/生成失败必须显式报错，禁止编造数据；
- 器件真型号来自工程内嵌器件库 META.title，不靠猜；
- 引脚号等手册依赖项标 TODO，由用户对照器件手册填充。
