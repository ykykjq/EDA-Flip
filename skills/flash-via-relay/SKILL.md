---
name: flash-via-relay
description: Flash generated firmware to a board via a relay control tool, with graceful degradation to a manual flashing guide when the tool is absent. Use when firmware/BSP artifacts are built and the user wants them flashed to real hardware.
---

# flash-via-relay — 刷机闭环（含降级）

## 第一步：探测（必做）

```bash
python3 <skill-dir>/scripts/detect_relay.py
```

探测 CH582M RelayPuppet（USB CDC 串口，VID `1209`/PID `5821`）。
输出 JSON `{found, port, ...}`；探测本身不失败（降级设计）。

## 第二步：刷机流程

```bash
# relay 在线：自主刷机（state 确认 → pulse 进下载模式 → 执行命令 → 验证）
python3 <skill-dir>/scripts/flash_flow.py <产物目录> \
    --flash-cmd "rkdeveloptool wl 0 image.img"

# relay 离线：自动降级，在产物目录生成《刷机说明.md》，exit 0
python3 <skill-dir>/scripts/flash_flow.py <产物目录>
```

行为：
- **relay 在线**：先 `state()` 读当前继电器状态（禁止静默操作硬件），
  `pulse` 断电脉冲让板子重新上电进入下载模式，执行 `--flash-cmd`
  （板型相关，由用户/上层给出），返回命令退出码；
- **relay 离线**：不报错，生成《刷机说明.md》（进入 MaskROM/Loader 步骤 +
  rkdeveloptool 烧录命令 + 本次产物清单），提示用户手动刷机；
- 未提供 `--flash-cmd` 时只做电源控制演示（不误刷）。

## 约束

- 刷机属于演示场景，**不进 CI**（硬件依赖，评审复现难）；
- relay 打开失败（权限/dialout）同样走降级路径，不中断工作流；
- 探测零依赖（Linux sysfs 扫描 VID/PID，pyserial 可选）；
  自主刷机需 pyserial（协议：ASCII 行命令 REL/PULSE/REL?）。
