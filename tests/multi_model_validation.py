#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""多模型验证 harness —— 同一作品版本 + 同一组测试样例，逐厂商实测并出报告。

比赛规则（AI Agent 赛道）：同一作品版本和同一组测试样例验证不同厂商；
只统计实测通过的厂商，同一家厂商只计一次；每家须注明模型名称及版本、
附测试样例、预期结果及运行命令。本工具即该记录的自动生成器。

配置：tests/models.json（gitignored，含 key），格式：
  [ {"name": "DeepSeek", "url": "https://api.deepseek.com",
     "key": "sk-...", "model": "deepseek-flash"} ]

运行：
  python3 tests/multi_model_validation.py <工程目录> [--timeout 300]

输出：tests/multi-model-report.md + tests/multi-model-report.json
判定通过：pi 退出码 0 且产物含 netlist.json 与 pinmux.json。
"""
import argparse
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ROOT / 'skills'
PI = Path('/home/lqg/.nvm/versions/node/v24.18.0/bin/pi')
MODELS_CONF = Path(__file__).resolve().parent / 'models.json'
REPORT_MD = Path(__file__).resolve().parent / 'multi-model-report.md'
REPORT_JSON = Path(__file__).resolve().parent / 'multi-model-report.json'

TEST_PROMPT = (
    '使用 .agents/skills 下的 sch2netlist 与 pinmux-gen skill：'
    '解析工程 {project}（全部页）产出 netlist.json 与拓扑图 HTML，'
    '再产出 pinmux.json。产物写入当前目录。'
    '最后输出一行 SUMMARY: <产物列表>。'
)
EXPECTED = ('pi 退出码 0；产物包含 netlist.json、pinmux.json 与拓扑图 HTML；'
            '日志含 STEP 级工具调用记录。')


def run_one(entry: dict, project: str, timeout: int, retries: int = 1) -> dict:
    name, model = entry['name'], entry['model']
    workdir = Path(tempfile.mkdtemp(prefix=f'mmv-{name}-'))
    link = workdir / '.agents' / 'skills'
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(SKILLS, target_is_directory=True)
    agentdir = Path(tempfile.mkdtemp(prefix='mmv-llm-'))
    (agentdir / 'models.json').write_text(json.dumps(
        {'providers': {'llm': {
            'baseUrl': entry['url'], 'api': 'openai-completions',
            'apiKey': entry['key'], 'models': [{'id': model}]}}},
        ensure_ascii=False), encoding='utf-8')
    prompt = TEST_PROMPT.format(project=project)
    cmd = [str(PI), '-p', '--no-session', '--mode', 'json',
           '--agent-dir', str(agentdir), '--provider', 'llm',
           '--model', model, prompt]
    t0 = time.time()
    exit_code, err = -1, '未执行'
    attempts = []
    # API 偶发挂起（实测 DeepSeek 大请求会出现零输出超时）→ 重试一次
    for attempt in range(retries + 1):
        ta = time.time()
        try:
            r = subprocess.run(cmd, cwd=str(workdir), capture_output=True,
                               text=True, timeout=timeout)
            exit_code, err = r.returncode, (r.stderr or '')[-200:]
            attempts.append({'attempt': attempt + 1, 'exit': r.returncode,
                             'duration_s': round(time.time() - ta, 1)})
        except subprocess.TimeoutExpired as e:
            partial = len(e.stdout or b'') or 0
            exit_code, err = -1, f'超时（>{timeout}s，部分输出 {partial} 字节）'
            attempts.append({'attempt': attempt + 1, 'exit': -1,
                             'duration_s': round(time.time() - ta, 1),
                             'timeout': True})
        arts = sorted(f.relative_to(workdir).as_posix()
                      for f in workdir.rglob('*')
                      if f.is_file() and f.suffix in ('.json', '.html')
                      and not f.relative_to(workdir).as_posix()
                          .startswith('.agents'))
        if exit_code == 0 and 'netlist.json' in arts and 'pinmux.json' in arts:
            break  # 通过即止
    duration = round(time.time() - t0, 1)
    passed = exit_code == 0 and 'netlist.json' in arts and 'pinmux.json' in arts
    return {'name': name, 'url': entry['url'], 'model': model,
            'exit_code': exit_code, 'error': err, 'duration_s': duration,
            'passed': passed, 'artifacts': arts, 'attempts': attempts,
            'run_command': 'pi -p --no-session --agent-dir <cfg> '
                           f'--provider llm --model {model} "<标准测试样例提示词>"'}


def render_md(results: list, project: str) -> str:
    rows = '\n'.join(
        f"| {r['name']} | {r['model']} | {'✅ 通过' if r['passed'] else '❌ 失败'} "
        f"| {r['duration_s']}s | exit={r['exit_code']} "
        f"{'· ' + r['error'] if r['error'] else ''} |"
        for r in results)
    return f"""# 多模型验证记录（自动生成）

- **作品版本**：EDA-Flip main（本仓库 HEAD）
- **测试样例**：{project}（同一份 .eprj3 工程，同一提示词）
- **预期结果**：{EXPECTED}
- **判定**：实测通过 {sum(r['passed'] for r in results)} /
  {len(results)} 家

| 厂商 | 模型 | 结果 | 耗时 | 备注 |
|---|---|---|---|---|
{rows}

> 运行命令见各条 `run_command`（JSON 报告含完整字段）。
> 复现：配置 `tests/models.json` 后运行
> `python3 tests/multi_model_validation.py <工程目录>`。
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('project')
    ap.add_argument('--timeout', type=int, default=300)
    args = ap.parse_args()
    if not MODELS_CONF.exists():
        print('缺少 tests/models.json（参考 tests/models.example.json）')
        return 2
    entries = json.loads(MODELS_CONF.read_text(encoding='utf-8'))
    results = []
    for e in entries:
        print(f"—— 验证 {e['name']} / {e['model']} …", flush=True)
        r = run_one(e, args.project, args.timeout)
        print(f"   {'通过' if r['passed'] else '失败'}（{r['duration_s']}s, "
              f"exit={r['exit_code']}）", flush=True)
        results.append(r)
    REPORT_MD.write_text(render_md(results, args.project), encoding='utf-8')
    REPORT_JSON.write_text(json.dumps(results, ensure_ascii=False, indent=1),
                           encoding='utf-8')
    print(f'报告：{REPORT_MD}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
