#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""EDA-Flip 本地演示服务（stdlib-only，无第三方依赖）

端点：
  GET  /                  网页壳
  POST /api/parse         {project, page?} -> 网表 JSON（core/parser）
  POST /api/agent         {project, page?, system?} -> pi agent 跑 sch2netlist
                          skill 产出拓扑图，返回执行日志 + 结果

用法：python3 web/server.py [端口]（默认 8787）
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
PARSER = ROOT / 'core' / 'parser' / 'parse_eprj3.py'
PANORAMA = ROOT / 'core' / 'parser' / 'render_panorama.py'
SKILLS = ROOT / 'skills'
RENDER = ROOT / 'web' / 'render_topology.js'
PI = os.environ.get('PI_BIN', '/home/lqg/.nvm/versions/node/v24.18.0/bin/pi')


def _run_parser(project: str, page: str | None) -> dict:
    out = tempfile.NamedTemporaryFile(suffix='.json', delete=False)
    out.close()
    cmd = [sys.executable, str(PARSER), project, '-o', out.name]
    if page:
        cmd += ['--page', page]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if r.returncode != 0 or not Path(out.name).exists():
        raise RuntimeError(f'解析失败: {r.stderr.strip()[:300]}')
    data = json.loads(Path(out.name).read_text(encoding='utf-8'))
    os.unlink(out.name)
    return data


def _run_agent(project: str, page: str | None, system: str | None) -> dict:
    """用 pi headless 驱动 sch2netlist skill 产出拓扑。

    pi 在带 .agents/skills 符号链接的工作目录运行（项目 skills 发现机制）。
    """
    workdir = Path(tempfile.mkdtemp(prefix='eda-flip-'))
    link = workdir / '.agents' / 'skills'
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(SKILLS, target_is_directory=True)

    target_pages = f'，只解析 {page} 页' if page else ''
    sys_hint = f'，目标系统 {system}' if system else ''
    prompt = (
        f'使用 sch2netlist skill 解析工程 {project}{target_pages}，'
        f'生成全部页的网络拓扑图（HTML），放到 {workdir}/ 下并向我报告路径。{sys_hint}'
    )
    logs = []
    env = dict(os.environ, PI_UNSAFE_NO_SESSION='1')
    try:
        r = subprocess.run([PI, '-p', '--no-session',
                            '--provider', os.environ.get('PI_PROVIDER', 'deepseek'),
                            '--model', os.environ.get('PI_MODEL', 'deepseek-flash'),
                            prompt],
                           cwd=str(workdir), capture_output=True, text=True,
                           timeout=900, env=env)
        logs.append(r.stdout[-3000:] if r.stdout else '')
        logs.append(r.stderr[-1000:] if r.stderr else '')
        topology = None
        for f in workdir.glob('*_topology.html'):
            topology = str(f.resolve())
            break
        return {'ok': True, 'agent': r.returncode == 0,
                'topology': topology, 'logs': '\n'.join(l for l in logs if l)}
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def _run_panorama(project: str) -> dict:
    """芯片全景图：主芯片居中 + 外围芯片 + 接口链路（纯确定性，无模型）。"""
    out = Path(tempfile.mkdtemp()) / 'panorama.html'
    r = subprocess.run([sys.executable, str(PANORAMA), project, '-o', str(out)],
                       capture_output=True, text=True, timeout=300)
    if r.returncode != 0 or not out.exists():
        raise RuntimeError(f'全景图失败: {r.stderr.strip()[:300]}')
    main_line = r.stdout.strip().splitlines()[0] if r.stdout else ''
    return {'ok': True, 'html': out.read_text(encoding='utf-8'), 'summary': main_line}


def _run_pinmux(project: str) -> dict:
    """板级全景 -> 引脚复用配置（确定性，无模型）。"""
    out = Path(tempfile.mkdtemp()) / 'pinmux.json'
    r = subprocess.run([sys.executable, str(ROOT / 'skills/pinmux-gen/scripts/gen_pinmux.py'),
                        project, '-o', str(out)],
                       capture_output=True, text=True, timeout=300)
    if r.returncode != 0 or not out.exists():
        raise RuntimeError(f'pinmux 失败: {r.stderr.strip()[:300]}')
    data = json.loads(out.read_text(encoding='utf-8'))
    return {'ok': True, 'pinmux': data,
            'summary': f"{data['summary']['total']} 个接口实例 · 主芯片 {data.get('main_chip','')}"}


class Handler(BaseHTTPRequestHandler):
    def _json(self, code, payload):
        body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == '/' or path == '/index.html':
            body = (ROOT / 'web' / 'index.html').read_bytes()
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self._json(404, {'error': 'not found'})

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            length = int(self.headers.get('Content-Length', 0))
            req = json.loads(self.rfile.read(length) or b'{}')
            project = req.get('project', '')
            if not project or not Path(project).is_dir():
                raise RuntimeError('工程路径无效（必须是 .eprj3 目录）')
            if path == '/api/parse':
                netlist = _run_parser(project, req.get('page'))
                self._json(200, {'ok': True, 'netlist': netlist})
            elif path == '/api/panorama':
                result = _run_panorama(project)
                self._json(200, result)
            elif path == '/api/pinmux':
                result = _run_pinmux(project)
                self._json(200, result)
            elif path == '/api/agent':
                result = _run_agent(project, req.get('page'), req.get('system'))
                self._json(200, {'ok': True, **result})
            else:
                self._json(404, {'error': 'not found'})
        except Exception as e:  # noqa: BLE001
            self._json(500, {'ok': False, 'error': str(e)[:500]})

    def log_message(self, *args):
        pass  # 静默访问日志


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=8787)
    args = ap.parse_args()
    srv = ThreadingHTTPServer(('127.0.0.1', args.port), Handler)
    print(f'EDA-Flip 演示服务: http://127.0.0.1:{args.port}')
    srv.serve_forever()


if __name__ == '__main__':
    main()
