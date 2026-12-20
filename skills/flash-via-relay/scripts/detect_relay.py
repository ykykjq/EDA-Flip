#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""relay 刷机工具探测（零依赖优先：Linux sysfs 扫描 VID/PID；pyserial 回退）。

输出 JSON：{found, port, tool, reason}
退出码 0（探测本身不因"未找到"而失败——降级设计）。
"""
import json
import sys
from pathlib import Path

VID, PID = '1209', '5821'


def scan_sysfs():
    """Linux: /sys/class/tty/*/device -> USB 设备 idVendor/idProduct。"""
    for tty in Path('/sys/class/tty').glob('*'):
        try:
            dev = tty / 'device'
            # /sys/class/tty/ttyACM0/device -> ../../..
            vid_f, pid_f = dev / 'idVendor', dev / 'idProduct'
            if vid_f.exists() and pid_f.exists():
                if vid_f.read_text().strip() == VID and \
                        pid_f.read_text().strip() == PID:
                    return f'/dev/{tty.name}'
        except OSError:
            continue
    return None


def scan_pyserial():
    try:
        from serial.tools import list_ports
    except ImportError:
        return None
    for p in list_ports.comports():
        v = f'{p.vid:04x}' if p.vid else ''
        q = f'{p.pid:04x}' if p.pid else ''
        if v == VID and q == PID:
            return p.device
    return None


def main():
    port = scan_sysfs() or scan_pyserial()
    result = {
        'found': port is not None,
        'port': port,
        'tool': 'CH582M RelayPuppet',
        'vid_pid': f'{VID}:{PID}',
        'reason': '' if port else '未检测到 relay 设备（将走手动刷机降级路径）',
    }
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
