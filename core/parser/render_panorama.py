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


DOCHEAD_RE = re.compile(r'\{"type":"DOCHEAD"[^}]*\}\|\|\{(.*)\}\|\s*$')


def _device_titles(project: Path):
    """全工程扫描 DEVICE 文档 META.title（器件型号）。

    DOCHEAD 行无 id 字段，用专用正则；META 行用通用 RECORD_RE。"""
    titles = {}
    for page in project.glob('sch/*/*.esch2'):
        cur = None
        for line in open(page, encoding='utf-8'):
            line = line.strip()
            md = DOCHEAD_RE.match(line)
            if md:
                try:
                    d = json.loads('{' + md.group(1) + '}')
                    cur = (d.get('docType'), d.get('uuid'))
                except json.JSONDecodeError:
                    cur = None
                continue
            m = RECORD_RE.match(line)
            if not m:
                continue
            t = m.group(1)
            try:
                d = json.loads('{' + m.group(3) + '}')
            except json.JSONDecodeError:
                continue
            if t == 'META' and cur and cur[0] == 'DEVICE':
                titles[cur[1]] = d.get('title', '')
    return titles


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
    # 元件网络（去电源）+ 器件型号（PCB Device UUID -> SCH DEVICE META.title）
    titles = _device_titles(project)
    dev_of = {}
    for line in open(next(project.glob('pcb/*.epcb2')), encoding='utf-8'):
        m = RECORD_RE.match(line.strip())
        if not m or m.group(1) != 'ATTR':
            continue
        try:
            d = json.loads('{' + m.group(3) + '}')
        except json.JSONDecodeError:
            continue
        if d.get('key') == 'Device':
            dev_of[d.get('parentId') or m.group(2)] = d.get('value')
    chips = {}
    for cid, nets in pad_nets.items():
        nets = {n for n in nets if n and not POWER_NET.match(str(n))}
        if nets:
            chips[cid] = {'designator': desig_by_id.get(cid, cid[:6]),
                          'part': titles.get(dev_of.get(cid, ''), ''),
                          'nets': nets}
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
        part = (chip.get('part') or '').strip()
        # 只画有器件型号的芯片/连接器；纯阻容与 0 网络接口滤除
        if not part:
            continue
        if not shared:
            continue
        is_connector = any(k in part.upper() for k in ('FPC', 'TF-', 'HDMI', 'USB', 'PZ254'))
        if len(shared) < 3 and not is_connector:
            continue
        insts = interface_instances(shared)
        links.append({'cid': cid, 'designator': chip['designator'],
                      'part': part,
                      'instances': insts, 'nets': len(shared),
                      'sample': sorted(shared)[:6], 'total_nets': len(chip['nets'])})
    links.sort(key=lambda l: -l['nets'])

    # 去重：同型号多实例合并为一条链路（如两颗 RK809 只显示一颗）
    merged = {}
    for l in links:
        key = l['part']
        if key not in merged:
            merged[key] = {**l, 'designators': [l['designator']]}
        else:
            merged[key]['designators'].append(l['designator'])
            merged[key]['nets'] += l['nets']
            for k, v in l['instances'].items():
                merged[key]['instances'][k] = merged[key]['instances'].get(k, 0) + v
    links = sorted(merged.values(), key=lambda l: -l['nets'])
    html = render(main_chip, links)
    Path(args.output).write_text(html, encoding='utf-8')
    print(f'主芯片 {main_chip["designator"]}（{len(main_chip["nets"])} 网络），'
          f'外围 {len(chips)} 芯片，{len(links)} 条链路')
    for l in links:
        inst = ' · '.join(f'{k}×{v}' for k, v in sorted(l['instances'].items()))
        print(f'  {l["part"]} ({"/".join(l["designators"])}) ← {inst or "其他"} ({l["nets"]}网)')
    return 0


def render(main, links, width=1150, height=680):
    esc = lambda s: H.escape(str(s))
    n = len(links)
    cx, cy, R = 575, 340, max(210, min(255, 130 + n * 9))
    pos = {}
    for i, l in enumerate(links):
        ang = 2 * math.pi * i / max(n, 1)
        pos[l['part']] = (cx + R * math.cos(ang), cy + R * math.sin(ang))
    pm = (cx, cy)
    main_part = (main.get('part') or main['designator']).strip() or main['designator']
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
           f'font-family="system-ui">',
           f'<text x="20" y="26" font-size="16" font-weight="700" fill="#eaf3ff">'
           f'{esc(main_part)} 板级全景 — 接口实例已标注</text>']
    # 链路（先画线再画节点，节点盖住线端）
    for l in links:
        if l['part'] not in pos:
            continue
        x1, y1 = pm; x2, y2 = pos[l['part']]
        mx, my = (x1 + x2) / 2, (y1 + y2) / 2
        svg.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" '
                   f'stroke="#3d5a80" stroke-width="1.6" opacity="0.75"/>')
        inst = ' · '.join(f'{k}×{v}' for k, v in sorted(l['instances'].items()))
        label = inst if inst else '其他'
        svg.append(f'<text x="{mx}" y="{my-8}" text-anchor="middle" font-size="11.5" '
                   f'fill="#7fb3ff">{esc(label)}</text>')
    # 主芯片（型号大字）
    svg.append(f'<rect x="{cx-115}" y="{cy-44}" width="230" height="88" rx="12" '
               f'fill="#1d3a5f" stroke="#4a9eff" stroke-width="2.5"/>')
    svg.append(f'<text x="{cx}" y="{cy-10}" text-anchor="middle" font-size="22" '
               f'font-weight="700" fill="#eaf3ff">{esc(main_part)}</text>')
    svg.append(f'<text x="{cx}" y="{cy+14}" text-anchor="middle" font-size="12" '
               f'fill="#9fd0ff">主芯片 · {len(main["nets"])} 组信号</text>')
    # 外围芯片节点：型号为主文字，位号小字（多实例标注）
    for l in links:
        if l['part'] not in pos:
            continue
        x, y = pos[l['part']]
        desig = l['designators'][0] + ('等' if len(l['designators']) > 1 else '')
        svg.append(f'<rect x="{x-74}" y="{y-26}" width="148" height="52" rx="8" '
                   f'fill="#23344d" stroke="#4a9eff" stroke-width="1.4"/>')
        svg.append(f'<text x="{x}" y="{y-6}" text-anchor="middle" font-size="13.5" '
                   f'font-weight="600" fill="#dbe4f5">{esc(l["part"])}</text>')
        svg.append(f'<text x="{x}" y="{y+11}" text-anchor="middle" font-size="10.5" '
                   f'fill="#8fa0c0">{esc(desig)}</text>')
    svg.append('<text x="20" y="660" font-size="11" fill="#8fa0c0">'
               '接口实例由共享网络名推导（I²C0/I²S2/SDMMC1…）· 悬停链路看信号样例'
               '</text>')
    # 悬停 tooltip
    detail = '<g opacity="0">'
    for l in links:
        if l['designator'] not in pos:
            continue
        x, y = pos[l['part']]
        sample = ', '.join(l['sample'])
        desig = '/'.join(l['designators'])
        detail += (f'<rect x="0" y="0" width="360" height="64" fill="#0d1220" '
                   f'stroke="#4a9eff" rx="6"/>'
                   f'<text x="14" y="22" font-size="12" fill="#9fd0ff">'
                   f'{esc(l["part"])} ({esc(desig)}) ← {l["nets"]} 组信号</text>'
                   f'<text x="14" y="40" font-size="10.5" fill="#aab8d8">'
                   f'{esc(sample[:52])}</text>'
                   f'<rect data-chip="{esc(l["part"])}" x="{x-78}" '
                   f'y="{y-28}" width="156" height="56" fill="transparent"/>')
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
