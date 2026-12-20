# AGENTS.md — EDA-Flip 工作区指令（pi / Claude Code 通用）

本仓库是 **BSP 适配助手**（EDA-Flip）：解析嘉立创EDA .eprj3 原理图，
把真实可编译的驱动适配代码写进用户提供的内核源码树，编译出固件产物。

## 可用 skills（本仓库 skills/ 下，标准 Agent Skills 格式）

- **sch2netlist**：.eprj3 → 网表 + 网络拓扑图（确定性核，秒级）
- **pinmux-gen**：板级全景 → 接口实例（哪个外设挂哪个总线实例，如 I²C0→PMIC）
- **drv-gen**：pinmux → 驱动（骨架模式：生成到当前目录；源码树模式：真代码写进树并编译）
- **flash-via-relay**：刷机闭环（探测 relay，存在则自主刷机，无则生成刷机说明）

## 标准工作流

1. 用户给 .eprj3 工程目录 → sch2netlist 解析
2. pinmux-gen 出接口实例清单
3. drv-gen 按目标系统产出驱动：
   - **Linux + 源码树路径**：把真实驱动代码（drivers/…）与板级 DTS
     （arch/arm64/boot/dts/rockchip/…）写进源码树，用交叉工具链编译
     dtbs/modules/Image，产物汇总到工作目录 firmware/
   - Linux 无源码树：gen_bsp.py 生成 dts 片段与驱动骨架到当前目录
   - OpenHarmony/FreeRTOS 等：按该平台框架自主生成板级适配文件
4. 刷机（可选，flash-via-relay）

## 阶段协议（外部系统追踪进度）

每进入一个阶段输出独立一行：`[PHASE] <parse|pinmux|driver|build|done>`。
失败自愈时输出：`[HEAL] 第N次: <问题> → <修复动作>`。

## 约束

- 确定性核（core/、skills/*/scripts/）只读工程文件，不修改；
- 解析/生成失败必须显式报错，禁止编造数据；
- 器件真型号来自工程内嵌器件库 META.title，不靠猜；
- 引脚号等手册数据：先查源码树 SoC dtsi（rk3566*.dtsi），查不到标 TODO；
- 出错自愈：失败→读完整错误日志→修复→重试（同问题最多 5 次），过程如实记录；
- .eprj3 工程只读不写。
