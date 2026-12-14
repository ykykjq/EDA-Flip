#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""芯片级全景图：RK3566 居中，外围芯片按接口连接。

数据源：pcb/PCB.epcb2 —— COMPONENT（元件，attrs 带 Designator/Unique ID）
+ PAD_NET（焊盘↔网络）。芯片间链路 = 共享的非电源网络；
接口类型由网络名规则归类（USB/I2C/SPI/eMMC/DDR/PCIe/HDMI/DP/UART/I2S…）。
"""
import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

RECORD_RE = re.compile(r'\{"type":"(\w+)","ticket":\d+,"id":"((?:[^"\\]|\\.)*)"\}\|\|\{(.*)\}\|\s*$')
POWER_NET = re.compile(r'^(GND|VCC|VDD|VSS|AVDD|DVDD|AVCC|DVCC|VPP|VBUS|VBAT|VREF|NC|TEST)')
INTERFACE_RULES = [
    (re.compile(r'USB|OTG|D\+|D-'), 'USB'),
    (re.compile(r'I2C|SDA|SCL'), 'I²C'),
    (re.compile(r'SPI|SCLK|MOSI|MISO|CS\d'), 'SPI'),
    (re.compile(r'eMMC|EMMC|Emmc'), 'eMMC'),
    (re.compile(r'SDIO|SD_CLK|SD_CMD|SD_DATA'), 'SDIO'),
    (re.compile(r'DDR|DQ\d|CA\d|CMD'), 'DDR'),
    (re.compile(r'PCIe|REFCLK|PERST|WAKE'), 'PCIe'),
    (re.compile(r'HDMI'), 'HDMI'),
    (re.compile(r'^DP_|DP0|DP1|DPAUX'), 'DP/eDP'),
    (re.compile(r'UART|TXD|RXD'), 'UART'),
    (re.compile(r'I2S|PCM|SPDIF|AUDIO|HP_OUT|SPK|MIC'), 'I²S/音频'),
    (re.compile(r'GPIO|P\d'), 'GPIO'),
    (re.compile(r'PWM|BUZZ'), 'PWM'),
    (re.compile(r'ETH|RGMII|MDIO'), '以太网'),
]


def parse_pcb(pcb_path):
    comps, pad_nets = {}, defaultdict(set)
    for line in open(pcb_path, encoding='utf-8'):
        m = RECORD_RE.match(line.strip())
        if not m:
            continue
        typ, hid = m.group(1), m.group(2)
        try:
            d = json.loads('{' + m.group(3) + '}')
        except json.JSONDecodeError:
            continue
        if typ == 'COMPONENT':
            # attrs 是逐键 JSON 字符串
            attrs = {}
            for k, v in (d.get('attrs') or {}).items():
                try:
                    attrs[k] = json.loads(v) if isinstance(v, str) else v
                except json.JSONDecodeError:
                    attrs[k] = v
            comps[hid] = {'designator': attrs.get('Designator') or hid[:6],
                         'unique': attrs.get('Unique ID') or '',
                         'pins': 0}
        elif typ == 'ATTR' and d.get('key') == 'Designator':
            comps.setdefault(d.get('parentId') or hid, {'designator': hid[:6],
                         'unique': '', 'pins': 0})['designator'] = d.get('value', hid[:6])
        elif typ == 'PAD_NET':
            try:
                arr = json.loads(json.loads('"' + hid + '"'))
            except (json.JSONDecodeError, TypeError):
                continue
            if isinstance(arr, list) and arr[0] == 'PAD_NET':
                pad_nets[arr[1]].add(d.get('padNet', ''))
    # 焊盘数
    for line in open(pcb_path, encoding='utf-8'):
        if '"type":"PAD"' in line:
            m2 = RECORD_RE.match(line.strip())
            if m2 and m2.group(1) == 'PAD':
                # PAD.id = <元件id><局部id>，前缀即元件
                pass  # 焊盘计数省略，用 PAD_NET 条目数近似
    for cid, nets in pad_nets.items():
        comps.setdefault(cid, {'designator': cid[:6], 'unique': '', 'pins': 0})['pins'] = len(nets)
    return comps, pad_nets


def build_chips(comps, pad_nets):
    chips = {}
    for cid, info in comps.items():
        nets = {n for n in pad_nets.get(cid, set()) if not POWER_NET.match(str(n))}
        if info['pins'] >= 8 or len(nets) >= 5:
            chips[cid] = {'designator': info['designator'], 'nets': nets}
    if not chips:
        return {}, {}
    main_cid = max(chips, key=lambda c: len(chips[c]['nets']))
    main = chips.pop(main_cid)
    main['is_main'] = True
    return main_cid, main, chips


def interface_of(net_names):
    for rule, name in INTERFACE_RULES:
        if any(rule.search(n) for n in net_names):
            return name
    return '其他'


def main():
    ap = argparse.ArgumentParser(description='.eprj3 -> 芯片全景图 HTML')
    ap.add_argument('project')
    ap.add_argument('-o', '--output', default='panorama.html')
    args = ap.parse_args()
    project = Path(args.project)
    pcb = next(project.glob('pcb/*.epcb2'), None)
    assert pcb, '未找到 pcb/*.epcb2'
    comps, pad_nets = parse_pcb(pcb)
    main_cid, main, chips = build_chips(comps, pad_nets)
    if not main:
        print('未识别到主芯片')
        return 1

    # 芯片间链路：共享非电源网络（排除主芯片自身）
    links = []
    for cid, chip in chips.items():
        if chip is main or cid == main_cid:
            continue
        shared = chip['nets'] & main['nets']
        if shared:
            links.append({'to': chip['designator'], 'iface': interface_of(shared),
                        'nets': len(shared)})

    html = render(main, chips, links)
    Path(args.output).write_text(html, encoding='utf-8')
    print(f'主芯片 {main["designator"]}，外围 {len(chips)-1} 芯片，'
          f'{len(links)} 条接口链路 -> {args.output}')
    for l in links:
        print(f'  {l["to"]} ← {l["iface"]} ({l["nets"]} 网络)')
    return 0


def render(main, chips, links, width=1100):
    import html as H
    # 布局：主芯片居中，外围按角度排布
    import math
    others = [(cid, c) for cid, c in chips.items() if cid != main['designator']]
    others.sort(key=lambda kv: -len(kv[1]['nets']))
    cx, cy, R = 550, 330, 250
    nodes = {}
    for i, (cid, c) in enumerate(others):
        ang = 2 * math.pi * i / max(len(others), 1)
        nodes[c['designator']] = (cx + R * math.cos(ang), cy + R * math.sin(ang))
    pos_main = (cx, cy)

    def esc(s): return H.escape(str(s))
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="640" '
           f'font-family="system-ui">']
    # 链路
    for l in links:
        if l['to'] not in nodes:
            continue
        x1, y1 = pos_main; x2, y2 = nodes[l['to']]
        mx, my = (x1 + x2) / 2, (y1 + y2) / 2
        svg.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" '
                   f'stroke="#3d5a80" stroke-width="1.5" opacity="0.7"/>')
        svg.append(f'<text x="{mx}" y="{my-6}" text-anchor="middle" font-size="11" '
                   f'fill="#7fb3ff">{esc(l["iface"])} · {l["nets"]}网</text>')
    # 主芯片
    svg.append(f'<rect x="{cx-95}" y="{cy-40}" width="190" height="80" rx="10" '
               f'fill="#1d3a5f" stroke="#4a9eff" stroke-width="2"/>')
    svg.append(f'<text x="{cx}" y="{cy-8}" text-anchor="middle" font-size="17" '
               f'font-weight="700" fill="#eaf3ff">{esc(main["designator"])}</text>')
    svg.append(f'<text x="{cx}" y="{cy+16}" text-anchor="middle" font-size="12" '
               f'fill="#9fd0ff">主芯片 · {len(main["nets"])} 网络</text>')
    # 外围芯片
    for cid, c in chips.items():
        if cid == main['designator'] or c['designator'] not in nodes:
            continue
        x, y = nodes[c['designator']]
        svg.append(f'<rect x="{x-52}" y="{y-19}" width="104" height="38" rx="7" '
                   f'fill="#23344d" stroke="#4a9eff" stroke-width="1.2"/>')
        svg.append(f'<text x="{x}" y="{y+2}" text-anchor="middle" font-size="12" '
                   f'fill="#dbe4f5">{esc(c["designator"])}</text>')
        svg.append(f'<text x="{x}" y="{y+15}" text-anchor="middle" font-size="10" '
                   f'fill="#8fa0c0">{len(c["nets"])}网</text>')
    svg.append('<text x="20" y="620" font-size="11" fill="#8fa0c0">'
               '数据源：pcb/PCB.epcb2（PAD_NET 焊盘↔网络）· 电源/地网络不计为链路</text>')
    svg.append('</svg>')
    return ('<!DOCTYPE html><html><head><meta charset="utf-8">'
            '<title>芯片全景图</title></head><body style="background:#0f1420">'
            + ''.join(svg) + '</body></html>')


if __name__ == '__main__':
    raise SystemExit(main())
