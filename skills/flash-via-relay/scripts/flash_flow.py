#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""flash_flow — 刷机闭环（含降级）。

流程：
1. 探测 relay（detect_relay.py 同目录，VID 1209/PID 5821）；
2. relay 在线：
   a. state() 确认当前继电器状态（禁止静默操作硬件）；
   b. pulse 断电脉冲让板子重新上电进入下载模式（RK3566 需 ROM 模式配合）；
   c. 执行用户给的刷机命令（--flash-cmd，板型相关）；
   d. 恢复供电并验证命令退出码；
3. relay 离线（降级）：不报错，在产物目录生成《刷机说明.md》，
   给出手动进入下载模式与烧录的步骤，退出码 0。

用法：
  python3 flash_flow.py <产物目录> [--flash-cmd "rkdeveloptool wl 0 image.img"]
"""
import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
VID, PID = '1209', '5821'
TIMEOUT = 0.3


def detect():
    r = subprocess.run([sys.executable, str(HERE / 'detect_relay.py')],
                       capture_output=True, text=True, timeout=30)
    try:
        return json.loads(r.stdout)
    except json.JSONDecodeError:
        return {'found': False, 'port': None, 'reason': '探测输出异常'}


class Relay:
    """自包含最小 relay 客户端（CH582M RelayPuppet 协议：ASCII 行命令）。

    REL<n> 0/1、PULSE<n> <ms>、REL?、PING。需要 pyserial。
    """

    def __init__(self, port):
        import serial  # noqa: PLC0415
        self.ser = serial.Serial(port, 115200, timeout=TIMEOUT)
        self.ser.reset_input_buffer()

    def _cmd(self, line):
        self.ser.write(line.encode('ascii') + b'\n')
        self.ser.flush()
        deadline = time.time() + TIMEOUT
        while time.time() < deadline:
            resp = self.ser.readline()
            if resp:
                return resp.decode('ascii', 'replace').strip()
        return None

    def state(self):
        resp = self._cmd('REL?')
        if not resp or '=' not in resp:
            raise IOError(f'REL?: {resp!r}')
        return {kv.split('=')[0]: kv.split('=')[1] == '1'
                for kv in resp.split()}

    def pulse(self, n, ms):
        assert n in (1, 2) and 1 <= ms <= 60000
        resp = self._cmd(f'PULSE{n} {ms}')
        if resp != 'OK':
            raise IOError(f'PULSE{n} {ms}: {resp!r}')


MANUAL_MD = """# 刷机说明（自动生成 — 未检测到 relay 刷机工具）

本次未检测到 CH582M RelayPuppet（VID 1209/PID 5821），无法自主刷机。
请按以下步骤手动烧录（以 RK3566 / 泰山派为例，其它板型对照其手册）：

## 1. 进入下载模式（MaskROM/Loader）

1. 断开板子电源；
2. 按住 VOL-/RECOVERY 键（如无按键，短接 eMMC CLK 与 GND 的测试点）；
3. 接通电源，松开按键 —— 板子进入 Rockchip 下载模式。

## 2. 烧录

```bash
# 推荐使用 rkdeveloptool（开源）或官方 Rockchip 工具（瑞芯微开发工具/upgrade_tool）
rkdeveloptool ld                # 应列出 "Maskrom" 或 "Loader" 设备
rkdeveloptool wl 0 miniloader.bin   # 按<镜像>逐分区烧录
rkdeveloptool rd
```

设备树产物（*.dtsi/*.dtbo）随镜像打包或用 `dd` 写入对应分区。

## 3. 产物对照

本次待烧录产物目录：{artifact_dir}
{artifact_lines}

> 说明：引脚号 TODO 项需先对照 RK3566 参考手册填写完成，再编译进完整镜像。
"""


def degraded(artifact_dir: Path) -> Path:
    lines = []
    for f in sorted(artifact_dir.rglob('*')):
        if f.is_file() and f.suffix in ('.dtsi', '.dtbo', '.img', '.bin', '.c'):
            lines.append(f'- `{f.relative_to(artifact_dir)}`')
    md = artifact_dir / '刷机说明.md'
    md.write_text(MANUAL_MD.format(
        artifact_dir=artifact_dir, artifact_lines='\n'.join(lines) or '- （无烧录类产物）'),
        encoding='utf-8')
    return md


def main():
    ap = argparse.ArgumentParser(description='刷机闭环（含降级）')
    ap.add_argument('artifact_dir', help='产物目录（刷机说明/文件来源）')
    ap.add_argument('--flash-cmd', default='', help='relay 在线时执行的刷机命令')
    ap.add_argument('--relay', type=int, default=1, choices=(1, 2),
                    help='控制板子电源的继电器编号')
    args = ap.parse_args()
    adir = Path(args.artifact_dir)
    if not adir.is_dir():
        print(f'产物目录不存在: {adir}', file=sys.stderr)
        return 2

    info = detect()
    if not info['found']:
        md = degraded(adir)
        print(f"[降级] relay 未检测到：{info.get('reason', '')}")
        print(f'[降级] 已生成手动刷机说明：{md}')
        return 0

    # relay 在线：自主刷机
    print(f"[relay] 检测到 {info['tool']} @ {info['port']}")
    try:
        r = Relay(info['port'])
    except Exception as e:  # noqa: BLE001
        print(f'[relay] 打开失败：{e}（回退手动刷机）')
        md = degraded(adir)
        print(f'[降级] 已生成手动刷机说明：{md}')
        return 0
    state = r.state()
    print(f'[relay] 当前状态：{state}')
    if not args.flash_cmd:
        print('[relay] 未提供 --flash-cmd：只做电源控制演示（pulse 200ms）')
        r.pulse(args.relay, 200)
        print('[relay] pulse 完成')
        return 0
    print(f'[flash] 执行：{args.flash_cmd}')
    r.pulse(args.relay, 200)  # 断电脉冲进入下载模式（配合板子 ROM 逻辑）
    time.sleep(1)
    r_code = subprocess.run(args.flash_cmd, shell=True, cwd=str(adir))
    print(f'[flash] 命令退出码：{r_code.returncode}')
    return r_code.returncode


if __name__ == '__main__':
    sys.exit(main())
