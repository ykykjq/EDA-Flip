---
name: flash-via-relay
description: Flash generated firmware to a board via a relay control tool, with graceful degradation when the tool is absent. Use when firmware is built and the user wants it flashed to real hardware.
---

# flash-via-relay — 刷机闭环（含降级）

## 探测（第一步）

探测 relay 刷机工具是否存在：
- 串口设备 VID 0x1209 / PID 0x5821（CDC 虚拟串口）；
- 探测脚本 `scripts/detect_relay.py`（pyserial 依赖）。

## 分支

- **存在 relay**：`relayctl.py on/off/pulse` 控制电源/复位继电器，
  自主完成"进刷机模式 → 烧录 → 验证"闭环（脚本在
  `scripts/flash_flow.sh`，板型与命令表由用户配置）；
- **不存在**：不报错，生成《刷机说明》（进入刷机模式的步骤 +
  下载烧录工具链接），提示用户手动刷机。

## 约束

- 刷机属于演示场景，不进 CI（硬件依赖，评审复现难）；
- relay 操作前先 `state` 确认当前状态，禁止静默操作硬件。
