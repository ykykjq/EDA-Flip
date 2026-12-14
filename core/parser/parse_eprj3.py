#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""EDA-Flip 解析器：.eprj3 工程 -> 网表 JSON（本地离线路径）

实测格式（lceda-pro 4.1.128，2026-12-14 验证）：
- .eprj3（folder 式）= 清单 JSON：profile.sheets.<uuid>.title 定位页；
- sch/<图>/<页>.esch2 = 页源码记录流：COMPONENT（外壳 id）+ ATTR（键值）+
  PIN（引脚坐标）+ WIRE（组网络名）。注意：原理图页内**没有** PAD_NET；
- pcb/PCB.epcb2 = PCB 源码：COMPONENT + PAD_NET（焊盘↔网络映射，id 为
  键式数组 ["PAD_NET",<元件id>,<焊盘号>,<局部id>]）——网表数据源在 PCB 文件。

网表 = 页元件/引脚（esch2） JOIN 焊盘网络（epcb2.PAD_NET），按元件 id 关联。
"""
import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

RECORD_RE = re.compile(
    r'\{"type":"(\w+)","ticket":\d+,"id":"((?:[^"\\]|\\.)*)"\}\|\|\{(.*)\}\|\s*$')


def _iter_records(path):
    """解析 .esch2/.epcb2 记录流 -> (type, shell_id, payload_dict)。"""
    with open(path, encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            m = RECORD_RE.match(line)
            if not m:
                continue
            try:
                payload = json.loads('{' + m.group(3) + '}')
            except json.JSONDecodeError:
                continue
            yield m.group(1), m.group(2), payload


def _attrs_value(attrs, key, raw):
    """ATTR 值可能是逐键 JSON 字符串，解析回对象。"""
    v = raw.get(key)
    if isinstance(v, str):
        try:
            return json.loads(v)
        except (json.JSONDecodeError, ValueError):
            return v
    return v


def _designator_map(epcb2_records):
    """PCB 元件 id -> 位号（ATTR.Designator）。"""
    desig = {}
    for typ, hid, d in epcb2_records:
        if typ != 'ATTR':
            continue
        if d.get('key') == 'Designator':
            desig[d.get('parentId', hid)] = d.get('value', '')
    return desig


def _pad_nets(epcb2_records):
    """PAD_NET -> {(元件id, 焊盘号): 网络名}。"""
    net_of = {}
    for typ, hid, d in epcb2_records:
        if typ != 'PAD_NET':
            continue
        m = re.match(r'^\["PAD_NET","([^"]+)","([^"]*)","([^"]*)"\]$', hid)
        if m:
            net_of[(m.group(1), m.group(2))] = d.get('padNet', '')
    return net_of


def _page_components(sch_records):
    """页元件 id 集合（元件 id 与 PCB 同一全局空间）。
    注意：.esch2 的 PIN 是符号内引脚（无 parentId），引脚级几何关联
    不在页文件里——网表直接用 PCB 的 PAD_NET，不需要引脚坐标。"""
    records = list(sch_records)
    comps = {}
    for typ, hid, d in records:
        if typ == 'COMPONENT':
            comps[hid] = {'id': hid}
    return comps


def parse_eprj3(project_path, page_name=None):
    """解析整个工程或指定页 -> netlist 结构。"""
    project_path = Path(project_path)
    manifest = json.loads((project_path / next(
        project_path.glob('*.eprj3'))).read_text(encoding='utf-8'))
    sheets = {s['title']: u for u, s in manifest.get('profile', {}).get('sheets', {}).items()}

    # PCB：焊盘网络 + 位号
    pcb_files = list(project_path.glob('pcb/*.epcb2'))
    pad_nets, desig_pcb = {}, {}
    for pcb in pcb_files:
        for rec in _iter_records(pcb):
            if rec[0] == 'PAD_NET':
                # id 是键式数组串，转义后形如 ["PAD_NET","e1","1","e9"]
                try:
                    arr = json.loads(json.loads('"' + rec[1] + '"'))
                except (json.JSONDecodeError, ValueError, TypeError):
                    continue
                if isinstance(arr, list) and len(arr) >= 3 and arr[0] == 'PAD_NET':
                    pad_nets[(arr[1], arr[2])] = rec[2].get('padNet', '')
            elif rec[0] == 'ATTR' and rec[2].get('key') == 'Designator':
                desig_pcb[rec[2].get('parentId') or rec[1]] = rec[2].get('value', '')

    pages_out = []
    for sch_dir in project_path.glob('sch/*'):
        if not sch_dir.is_dir():
            continue
        for esch in sorted(sch_dir.glob('*.esch2')):
            page = esch.stem
            if page_name and page != page_name:
                continue
            recs = list(_iter_records(esch))
            comps = _page_components(recs)
            # 元件 id -> 位号（PCB 侧 ATTR.Designator）
            nets = defaultdict(list)
            comp_nets = defaultdict(set)  # 元件 -> 其全部网络（芯片识别用）
            for cid in comps:
                desig = desig_pcb.get(cid) or cid[:6]
                for (pcid, pad), net in pad_nets.items():
                    if pcid == cid:
                        nets[net].append({'comp': desig, 'pad': pad})
                        comp_nets[desig].add(net)
            pages_out.append({
                'page': page,
                'components': len(comps),
                'nets': {n: v for n, v in nets.items()},
                'chip_table': [
                    {'designator': d,
                     'nets': sorted(ns),
                     'net_count': len(ns)}
                    for d, ns in comp_nets.items()
                    if len(ns) >= 3
                ],
            })
    return {'project': project_path.name, 'pages': pages_out,
            'total_components': sum(p['components'] for p in pages_out),
            'total_nets': sum(len(p['nets']) for p in pages_out)}


def main():
    ap = argparse.ArgumentParser(description='.eprj3 -> netlist JSON')
    ap.add_argument('project', help='.eprj3 工程目录（含清单与 sch/ pcb/ 子目录）')
    ap.add_argument('--page', help='只解析指定页（页名=文件名）')
    ap.add_argument('-o', '--output', help='输出 JSON 路径')
    args = ap.parse_args()
    result = parse_eprj3(args.project, args.page)
    out = json.dumps(result, ensure_ascii=False, indent=1)
    if args.output:
        Path(args.output).write_text(out, encoding='utf-8')
        print(f'parsed: {result["total_components"]} components, '
              f'{result["total_nets"]} nets -> {args.output}')
    else:
        print(out)


if __name__ == '__main__':
    main()
