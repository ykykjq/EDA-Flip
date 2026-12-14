#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pinmux 生成器：板级全景（标准 netlist JSON）→ 引脚复用配置。

输出 pinmux_schema：
  interfaces: [{name, bus, instance, signal, func, evidence}]
  每个接口实例 = 从共享网络名推导（如 I2C0_SCL_PMIC → I2C0.SCL, func=PMIC）
  由驱动工程师可直接消费：写设备树 pinctrl / 驱动初始化表。

用法：
  python3 gen_pinmux.py <netlist.json> [-o pinmux.json]
"""
import argparse
import json
import re
from pathlib import Path

# 网络名 → (总线, 信号) 解析规则（依 RK3566 命名约定 I2C0_SCL_PMIC）
SIGNAL_RULES = [
    # (总线, 信号名, 网络名正则)
    ('I2C', 'SCL', re.compile(r'^I2C(\d*)_SCL')),
    ('I2C', 'SDA', re.compile(r'^I2C(\d*)_SDA')),
    ('I2S', 'LRCK_TX', re.compile(r'^I2S(\d+)_LRCK_TX')),
    ('I2S', 'SCLK_TX', re.compile(r'^I2S(\d+)_SCLK_TX')),
    ('I2S', 'MCLK', re.compile(r'^I2S(\d+)_MCLK')),
    ('I2S', 'SDO', re.compile(r'^I2S(\d+)_SDO')),
    ('I2S', 'SDI', re.compile(r'^I2S(\d+)_SDI')),
    ('SDMMC', 'CMD', re.compile(r'^SDMMC(\d+)_CMD')),
    ('SDMMC', 'CLK', re.compile(r'^SDMMC(\d+)_CLK')),
    ('SDMMC', 'D', re.compile(r'^SDMMC(\d+)_D(\d)$')),
    ('SPI', 'SCLK', re.compile(r'^SPI(\d+)_SCLK')),
    ('SPI', 'MOSI', re.compile(r'^SPI(\d+)_MOSI')),
    ('SPI', 'MISO', re.compile(r'^SPI(\d+)_MISO')),
    ('SPI', 'CS', re.compile(r'^SPI(\d+)_CS(\d)$')),
    ('UART', 'TX', re.compile(r'^UART(\d+)_TX')),
    ('UART', 'RX', re.compile(r'^UART(\d+)_RX')),
    ('eMMC', 'CMD', re.compile(r'^EMMC_CMD')),
    ('eMMC', 'D', re.compile(r'^EMMC_D(\d)')),
    ('RGMII', 'TXD', re.compile(r'^PHY_TXD(\d)$')),
    ('RGMII', 'RXD', re.compile(r'^PHY_RXD(\d)$')),
    ('MIPI_CSI', 'DP', re.compile(r'^MIPI_CSI_DP(\d)$')),
    ('MIPI_CSI', 'DN', re.compile(r'^MIPI_CSI_DN(\d)$')),
    ('eDP', 'DP', re.compile(r'^DP(\d)_')),
    ('PDM', 'CLK', re.compile(r'^PDM_CLK(\d)_')),
]

POWER_NET = re.compile(r'^(GND|VCC|VDD|VSS|AVDD|DVDD|NC|TEST)')


def parse_signals(net_names):
    """网络名 → (bus, instance, signal) 列表。"""
    out = []
    for n in net_names:
        n = str(n)
        if not n or POWER_NET.match(n):
            continue
        for bus, sig, rule in SIGNAL_RULES:
            m = rule.match(n)
            if m:
                inst = f'{bus}{m.group(1)}' if m.lastindex else bus
                out.append({'bus': bus, 'instance': inst, 'signal': sig,
                            'evidence': n})
                break
    return out


def pcb_to_pinmux(project_dir):
    """PCB.epcb2 直接解析 → 引脚复用配置（SCH/PCB id 不同空间，用 PCB 数据）。"""
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'core' / 'parser'))
    from render_panorama import RECORD_RE, _device_titles, POWER_NET
    from collections import defaultdict
    from pathlib import Path as P

    project = P(project_dir)
    pcb = next(project.glob('pcb/*.epcb2'))
    titles = _device_titles(project)
    desig_by_id, pad_nets, dev_of = {}, defaultdict(set), {}
    for line in open(pcb, encoding='utf-8'):
        m = RECORD_RE.match(line.strip())
        if not m:
            continue
        t, hid = m.group(1), m.group(2)
        try:
            d = json.loads('{' + m.group(3) + '}')
        except json.JSONDecodeError:
            continue
        if t == 'ATTR' and d.get('key') == 'Designator':
            desig_by_id[d.get('parentId') or hid] = d.get('value')
        elif t == 'ATTR' and d.get('key') == 'Device':
            dev_of[d.get('parentId') or hid] = d.get('value')
        elif t == 'PAD_NET':
            try:
                arr = json.loads(json.loads('"' + hid + '"'))
            except (json.JSONDecodeError, TypeError):
                continue
            if isinstance(arr, list) and arr[0] == 'PAD_NET':
                v = d.get('padNet', '')
                if v:
                    pad_nets[arr[1]].add(v)

    # 网络成员（元件→网络），主芯片 = 网络数最多
    net_members, comp_nets = defaultdict(list), {}
    for cid, nets in pad_nets.items():
        desig = desig_by_id.get(cid, cid[:6])
        part = titles.get(dev_of.get(cid, ''), '')
        for v in nets:
            net_members[v].append((desig, part))
        comp_nets[desig] = comp_nets.get(desig, 0) + len(nets)
    main_comp = max(comp_nets, key=comp_nets.get) if comp_nets else ''
    # 生成
    interfaces = []
    for net, members in net_members.items():
        signals = parse_signals([net])
        if not signals:
            continue
        # 拉电阻/阻容噪声过滤（卡座/连接器成员保留，阻容滤除）
        external = []
        for c, part in members:
            if c == main_comp:
                continue
            p = str(part or '')
            if re.match(r'^(0402|CRCW|ERJ|RMC|RCK|RC|KH-)', p) and not re.search(r'CL|CARD|TF|SD', net):
                continue  # 卡座/卡槽的阻容也可能是真实成员，只滤纯信号路径上的
            external.append((c, part))
        if not external:
            continue
        s = signals[0]
        interfaces.append({
            'bus': s['bus'], 'instance': s['instance'],
            'signal': s['signal'], 'net': net,
            'external_comp': external[0][0], 'external_part': external[0][1],
            'evidence': s['evidence'],
        })

    def key(i):
        return (i['bus'], i['instance'])
    groups = {}
    for i in interfaces:
        # 数据线多实例合并：eMMC D0-D7 → 一条；MIPI CSI0-3 视 part 合并
        inst = i['instance']
        # 数据/差分对并入主实例：eMMC D0-7、MIPI DP/DN、RGMII TXD/RXD
        if i['bus'] in ('eMMC', 'MIPI_CSI', 'RGMII') and i['signal'] in ('D', 'DP', 'DN', 'TXD', 'RXD'):
            inst = i['bus']
        groups.setdefault((i['bus'], inst), []).append(i)
    out_interfaces = []
    for (bus, inst), items in groups.items():
        sigs = sorted({i['signal'] for i in items})
        parts = sorted({i['external_part'] for i in items if i['external_part']})
        out_interfaces.append({
            'bus': bus, 'instance': inst, 'signals': sigs,
            'nets': sorted({i['net'] for i in items}),
            'external': parts or sorted({i['external_comp'] for i in items}),
        })
    out_interfaces.sort(key=lambda x: (x['bus'], x['instance']))
    return {
        'project': project.name,
        'main_chip': main_comp,
        'interfaces': out_interfaces,
        'summary': {
            'total': len(out_interfaces),
            'by_bus': {b: sum(1 for i in out_interfaces if i['bus'] == b)
                     for b in sorted({i['bus'] for i in out_interfaces})},
        },
    }
    # 聚合：同总线实例的 SCL/SDA 配对，I2C 组为一条
    def key(i):
        return (i['bus'], i['instance'])
    groups = {}
    for i in interfaces:
        # 数据线多实例合并：eMMC D0-D7 → 一条；MIPI CSI0-3 视 part 合并
        inst = i['instance']
        # 数据/差分对并入主实例：eMMC D0-7、MIPI DP/DN、RGMII TXD/RXD
        if i['bus'] in ('eMMC', 'MIPI_CSI', 'RGMII') and i['signal'] in ('D', 'DP', 'DN', 'TXD', 'RXD'):
            inst = i['bus']
        groups.setdefault((i['bus'], inst), []).append(i)
    out_interfaces = []
    for (bus, inst), items in groups.items():
        sigs = sorted({i['signal'] for i in items})
        out_interfaces.append({
            'bus': bus, 'instance': inst, 'signals': sigs,
            'nets': sorted({i['net'] for i in items}),
            'external': sorted({i['external_comp'] for i in items}),
        })
    out_interfaces.sort(key=lambda x: (x['bus'], x['instance']))
    return {
        'project': netlist.get('project'),
        'interfaces': out_interfaces,
        'summary': {
            'total': len(out_interfaces),
            'by_bus': {b: sum(1 for i in out_interfaces if i['bus'] == b)
                     for b in sorted({i['bus'] for i in out_interfaces})},
        },
    }


def main():
    ap = argparse.ArgumentParser(description='.eprj3 → pinmux')
    ap.add_argument('project', help='.eprj3 工程目录')
    ap.add_argument('-o', '--output', default='pinmux.json')
    args = ap.parse_args()
    result = pcb_to_pinmux(args.project if Path(args.project).is_dir() else Path(args.netlist).parent)
    out = json.dumps(result, ensure_ascii=False, indent=1)
    Path(args.output).write_text(out, encoding='utf-8')
    s = result['summary']
    print(f"引脚复用配置: {s['total']} 个接口实例")
    for b, c in s['by_bus'].items():
        print(f'  {b}: {c}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
