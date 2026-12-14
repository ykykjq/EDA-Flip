#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试案例 1（前半）：.eprj3 原理图解析 -> 网表

运行：
    python3 tests/test_parser_power.py <path-to-*.eprj3-folder>

预期：POWER 页解析出元件与网络，GND 网络存在且引脚数 > 0；
      全部 29 页均可解析（无异常退出）。
"""
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PARSER = HERE.parent / 'core' / 'parser' / 'parse_eprj3.py'


def main():
    if len(sys.argv) < 2:
        print('用法: python3 tests/test_parser_power.py <.eprj3 工程目录>')
        return 1
    project = Path(sys.argv[1])
    assert project.is_dir(), f'工程目录不存在: {project}'

    out = HERE / 'tmp' / 'power_netlist.json'
    out.parent.mkdir(exist_ok=True)
    r = subprocess.run(
        [sys.executable, str(PARSER), str(project),
         '--page', 'POWER', '-o', str(out)],
        capture_output=True, text=True)
    assert r.returncode == 0, f'解析器失败: {r.stderr}'
    assert out.exists(), '输出文件未生成'

    data = json.loads(out.read_text(encoding='utf-8'))
    page = data['pages'][0]
    assert page['page'] == 'POWER'
    assert page['components'] > 0, 'POWER 页元件数为 0'
    assert 'GND' in page['nets'], 'GND 网络缺失'

    gnd = page['nets']['GND']
    assert len(gnd) > 0, 'GND 网络无引脚'
    for item in gnd[:3]:
        assert 'comp' in item and 'pad' in item, '网表条目字段缺失'

    print(f'OK: POWER 页 {page["components"]} 元件, '
          f'{len(page["nets"])} 网络, GND {len(gnd)} 引脚')
    print('样例:', ', '.join(f"{x['comp']}.{x['pad']}" for x in gnd[:5]))
    return 0


if __name__ == '__main__':
    sys.exit(main())
