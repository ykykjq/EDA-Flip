#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""芯片全景图（驱动级粒度）：主芯片居中，外围芯片真名 + 接口实例（I²C0/I²S2/SDMMC1…）。

数据源：pcb/PCB.epcb2（PAD_NET 焊盘↔网络）+ 页标题（PMIC 等线索）。
接口实例由共享网络名推导：RK3566 网络命名约定 <IP><总线号>_<信号>_<mux>，
如 I2C0_SCL_PMIC / SDMMC1_CMD / I2S2_LRCK_TX_M0 / MIPI_CSI_DP0 / LPDDR4_A0_A。
"""
import argparse
import html as H
import json
import math
import re
from collections import defaultdict
from pathlib import Path

RECORD_RE = re.compile(r'\{"type":"(\w+)","ticket":\d+,"id":"((?:[^"\\]|\\.)*)"\}\|\|\{(.*)\}\|\s*$')

# 网络名 → 接口实例（顺序即优先级）
BUS_RULES = [
    (re.compile(r'^(I2C|IIC|I²C)(\d*)_'), 'I²C'),
    (re.compile(r'^(I2S|IIS)(\d*)_'), 'I²S'),
    (re.compile(r'^(SDMMC|SDIO|SD)(\d*)_'), 'SD/SDIO'),
    (re.compile(r'^(SPI|QSPI)(\d*)_'), 'SPI'),
    (re.compile(r'^(UART|UART\d)'), 'UART'),
    (re.compile(r'^EMMC_'), 'eMMC'),
    (re.compile(r'^FLASH_'), 'NAND Flash'),
    (re.compile(r'^LPDDR4?_'), 'LPDDR4 (DDR)'),
    (re.compile(r'^MIPI_(CSI|DSI)'), 'MIPI'),
    (re.compile(r'^PHY_(MDC|MDIO|RXCLK|RXD|TXCLK|TXD|INT|CLK)'), 'RGMII/以太网'),
    (re.compile(r'^USB\d?_?'), 'USB'),
    (re.compile(r'^DP\d|eDP'), 'DP/eDP'),
    (re.compile(r'^HDMI'), 'HDMI'),
    (re.compile(r'^PDM_CLK'), 'PDM'),
    (re.compile(r'^GPIO(\d)_'), 'GPIO'),
]
POWER_NET = re.compile(r'^(GND|VCC|VDD|VSS|AVDD|DVDD|NC|TEST|CLK\d_M0)')


def interface_instances(net_names):
    """从共享网络名提取接口实例：{'I²C0': 2, 'I²S2': 4}（去编号聚合到实例）。"""
    found = defaultdict(lambda: defaultdict(int))
    for n in net_names:
        if not n or POWER_NET.match(str(n)):
            continue
        for rule, base in BUS_RULES:
            m = rule.match(str(n))
            if m:
                num = m.group(2) if m.re.groups >= 2 else ''
                found[base][f'{base}{num}'] += 1
                break
    out = {}
    for base, insts in found.items():
        for inst, cnt in insts.items():
            out[inst] = out.get(inst, 0) + cnt
    return out


def parse_project(project: Path):
    # PCB：位号、网络
    desig_by_id, pad_nets = {}, defaultdict(set)
    for line in open(next(project.glob('pcb/*.epcb2')), encoding='utf-8'):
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
        elif t == 'PAD_NET':
            try:
                arr = json.loads(json.loads('"' + hid + '"'))
            except (json.JSONDecodeError, TypeError):
                continue
            if isinstance(arr, list) and arr[0] == 'PAD_NET':
                pad_nets[arr[1]].add(d.get('padNet', ''))
    # 元件网络（去电源）
    chips = {}
    for cid, nets in pad_nets.items():
        nets = {n for n in nets if n and not POWER_NET.match(str(n))}
        if nets:
            chips[cid] = {'designator': desig_by_id.get(cid, cid[:6]), 'nets': nets}
    main_cid = max(chips, key=lambda c: len(chips[c]['nets'])) if chips else None
    if not main_cid:
        return None, {}
    main = chips.pop(main_cid)
    main['is_main'] = True
    # 功能名：网络语义 + 页标题线索
    page_hints = {}
    for page_file in project.glob('sch/*/*.esch2'):
        if 'PMIC' in page_file.stem.upper():
            page_hints['PMIC'] = 'PMIC (RK809)'
    for cid, chip in chips.items():
        nets = chip['nets']
        if any('PMIC_' in n or n.startswith('I2C0') for n in nets) and 'PMIC' in page_hints:
            chip['func'] = 'PMIC RK809-5'
        elif any(n.startswith('LPDDR4') for n in nets):
            chip['func'] = 'LPDDR4 DRAM'
        elif any(n.startswith('EMMC') or n.startswith('FLASH_') for n in nets):
            chip['func'] = 'eMMC / NAND'
        elif any(n.startswith('MIPI_CSI') for n in nets):
            chip['func'] = 'Camera (MIPI CSI)'
        elif any(n.startswith('PHY_') for n in nets):
            chip['func'] = 'Ethernet PHY'
        else:
            chip['func'] = ''
    return main, chips


def main():
    ap = argparse.ArgumentParser(description='.eprj3 -> 芯片全景图 HTML（驱动级）')
    ap.add_argument('project')
    ap.add_argument('-o', '--output', default='panorama.html')
    args = ap.parse_args()
    main_chip, chips = parse_project(Path(args.project))
    if not main_chip:
        print('未识别到主芯片')
        return 1

    links = []
    for cid, chip in chips.items():
        shared = chip['nets'] & main_chip['nets']
        # 噪声过滤：≥3 组信号或带功能名的才算链路（单/双网电阻电容滤除）
        if len(shared) < 3 and not chip.get('func'):
            continue
        insts = interface_instances(shared)
        links.append({'cid': cid, 'designator': chip['designator'],
                      'func': chip.get('func', ''),
                      'instances': insts, 'nets': len(shared),
                      'sample': sorted(shared)[:6], 'total_nets': len(chip['nets'])})
    links.sort(key=lambda l: -l['nets'])
    html = render(main_chip, chips, links)
    Path(args.output).write_text(html, encoding='utf-8')
    print(f'主芯片 {main_chip["designator"]}（{len(main_chip["nets"])} 网络），'
          f'外围 {len(chips)} 芯片，{len(links)} 条链路')
    for l in links:
        inst = ' · '.join(f'{k}×{v}' for k, v in sorted(l['instances'].items()))
        print(f'  {l["designator"]} [{l["func"] or "—"}] ← {inst or "其他"} ({l["nets"]}网)')
    return 0


def render(main, chips, links, width=1150, height=680):
    esc = lambda s: H.escape(str(s))
    # 只画真实芯片（≥3 网络或带功能名）；电阻电容等无源件不画框
    others = sorted(((c['designator'], c) for c in chips.values()
                     if len(c['nets']) >= 3 or c.get('func')),
                    key=lambda kv: -len(kv[1]['nets']))
    cx, cy, R = 575, 340, 255
    pos = {}
    for i, (desig, c) in enumerate(others):
        ang = 2 * math.pi * i / max(len(others), 1)
        pos[desig] = (cx + R * math.cos(ang), cy + R * math.sin(ang))
    pm = (cx, cy)
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
           f'font-family="system-ui">',
           f'<text x="20" y="26" font-size="16" font-weight="700" fill="#eaf3ff">'
           f'{esc(main["designator"])} 主芯片 — 板级全景（驱动级粒度）</text>']
    for l in links:
        if l['designator'] not in pos:
            continue
        x1, y1 = pm; x2, y2 = pos[l['designator']]
        mx, my = (x1 + x2) / 2, (y1 + y2) / 2
        svg.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" '
                   f'stroke="#3d5a80" stroke-width="1.6" opacity="0.75"/>')
        inst = ' · '.join(f'{k}×{v}' for k, v in sorted(l['instances'].items()))
        label = inst if inst else '其他'
        svg.append(f'<text x="{mx}" y="{my-8}" text-anchor="middle" font-size="11.5" '
                   f'fill="#7fb3ff">{esc(label)}</text>')
    # 主芯片
    svg.append(f'<rect x="{cx-110}" y="{cy-42}" width="220" height="84" rx="12" '
               f'fill="#1d3a5f" stroke="#4a9eff" stroke-width="2.5"/>')
    svg.append(f'<text x="{cx}" y="{cy-12}" text-anchor="middle" font-size="20" '
               f'font-weight="700" fill="#eaf3ff">{esc(main["designator"])}</text>')
    svg.append(f'<text x="{cx}" y="{cy+10}" text-anchor="middle" font-size="12" '
               f'fill="#9fd0ff">主芯片 · {len(main["nets"])} 组信号</text>')
    for desig, c in others:
        x, y = pos[desig]
        svg.append(f'<rect x="{x-64}" y="{y-24}" width="128" height="48" rx="8" '
                   f'fill="#23344d" stroke="#4a9eff" stroke-width="1.4"/>')
        svg.append(f'<text x="{x}" y="{y-6}" text-anchor="middle" font-size="13" '
                   f'font-weight="600" fill="#dbe4f5">{esc(desig)}</text>')
        svg.append(f'<text x="{x}" y="{y+9}" text-anchor="middle" font-size="10.5" '
                   f'fill="#8fa0c0">{esc(c.get("func") or "外设")}</text>')
    svg.append('<text x="20" y="660" font-size="11" fill="#8fa0c0">'
               '接口实例由共享网络名推导（I²C0/I²S2/SDMMC1…）· 悬停链路看信号样例'
               '</text>')
    # 悬停 tooltip
    detail = '<g opacity="0">'
    for l in links:
        if l['designator'] not in pos:
            continue
        x, y = pos[l['designator']]
        sample = ', '.join(l['sample'])
        detail += (f'<rect x="0" y="0" width="330" height="64" fill="#0d1220" '
                   f'stroke="#4a9eff" rx="6"/>'
                   f'<text x="14" y="22" font-size="12" fill="#9fd0ff">'
                   f'{esc(l["designator"])} ← {l["nets"]} 组信号</text>'
                   f'<text x="14" y="40" font-size="10.5" fill="#aab8d8">'
                   f'{esc(sample[:48])}</text>'
                   f'<rect data-chip="{esc(l["designator"])}" x="{x-70}" '
                   f'y="{y-26}" width="140" height="52" fill="transparent"/>')
    svg.append(detail + '</g>')
    # JS 悬停
    svg.append('<script>document.querySelectorAll("[data-chip]").forEach(el=>'
               '{el.addEventListener("mouseenter",()=>{document.querySelector'
               '("svg g:last-child").setAttribute("opacity","1")});'
               'el.addEventListener("mouseleave",()=>{document.querySelector'
               '("svg g:last-child").setAttribute("opacity","0")})});</script>')
    svg.append('</svg>')
    return ('<!DOCTYPE html><html><head><meta charset="utf-8">'
            '<title>板级全景</title></head><body style="background:#0f1420">'
            + ''.join(svg) + '</body></html>')


if __name__ == '__main__':
    raise SystemExit(main())
