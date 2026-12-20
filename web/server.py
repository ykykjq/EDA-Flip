#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""EDA-Flip agent 服务（stdlib only）

端点：
  GET  /                     网页
  GET/POST /api/llm-config   模型配置（url/key/model，存 web/llm-config.json）
  POST /api/upload           zip 上传（raw body），解压定位 .eprj3 根目录
  POST /api/agent            启动 agent 全链路任务（后台线程），返回 job id
  GET  /api/agent/log        ?job=&offset= 增量日志（前端轮询，实时）
  GET  /api/agent/artifact   ?job=&name= 产物文件
  POST /api/panorama|/api/pinmux|/api/parse  确定性快速视图
"""
import argparse
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent.parent
PARSER = ROOT / 'core' / 'parser' / 'parse_eprj3.py'
PANORAMA = ROOT / 'core' / 'parser' / 'render_panorama.py'
PINMUX = ROOT / 'skills' / 'pinmux-gen' / 'scripts' / 'gen_pinmux.py'
BSP = ROOT / 'skills' / 'drv-gen' / 'scripts' / 'gen_bsp.py'
SKILLS = ROOT / 'skills'
PI = os.environ.get('PI_BIN', '/home/lqg/.nvm/versions/node/v24.18.0/bin/pi')
LLM_CONF = ROOT / 'web' / 'llm-config.json'
PROVIDER = os.environ.get('PI_PROVIDER', 'llm')

JOBS = {}
JOB_LOCK = threading.Lock()
ARTIFACT_EXTS = ('.html', '.json', '.dtsi', '.c', '.h', '.txt', '.md', '.svg',
                 '.gn', '.hcs', '.dts', '.ld', '.mk')


def load_llm():
    if LLM_CONF.exists():
        try:
            return json.loads(LLM_CONF.read_text(encoding='utf-8'))
        except (json.JSONDecodeError, OSError):
            pass
    return {}


SYSTEM_PROMPT = ROOT / 'prompts' / 'bsp_engineer.md'
PHASES = ('parse', 'pinmux', 'driver', 'build', 'done')
DEFAULT_CROSS = ('/home/lqg/project/rk3588/prebuilts-gcc-linux-x86-aarch64-'
                 'gcc-arm-10.3-2021.07-x86_64-aarch64-none-linux-gnu/bin/'
                 'aarch64-none-linux-gnu-')


def build_task_card(project: str, system: str | None,
                    source_tree: str | None) -> str:
    """参数化任务卡（角色/流程/自愈协议见 prompts/bsp_engineer.md）。"""
    sys_name = system or 'Linux (RK3566)'
    parts = [f'任务：适配工程 {project}', f'目标系统：{sys_name}']
    if source_tree:
        parts.append(f'内核源码树：{source_tree}（把真实驱动代码与板级 DTS '
                     '写进该树并编译出固件产物）')
        toolchain = os.environ.get('CROSS_COMPILE', DEFAULT_CROSS)
        parts.append(f'可用交叉工具链前缀：{toolchain}')
        parts.append('产物汇总：当前目录（编译产物复制到当前目录 firmware/ 下）')
    else:
        parts.append('未提供源码树：执行到 pinmux 为止，驱动骨架生成到当前目录')
    parts.append('按系统提示词的工作流、阶段协议与自愈协议执行，'
                 '结束按汇报格式输出。')
    return '\n'.join(parts)


def _fmt_tool_call(block) -> str:
    args = block.get('arguments') or {}
    preview = ''
    for k in ('command', 'file_path', 'path', 'pattern', 'prompt', 'url'):
        if args.get(k):
            v = str(args[k]).splitlines()[0] if str(args[k]).splitlines() else ''
            preview = f'{k}: {v[:100]}'
            break
    if not preview:
        preview = json.dumps(args, ensure_ascii=False)[:100]
    return f"🔧 {block.get('name','?')} — {preview}"


def _agent_job(job_id: str, project: str, system: str | None,
               source_tree: str | None,
               workdir: Path, agentdir: Path, model: str):
    job = JOBS[job_id]
    log = Path(job['log_path'])

    def w(text: str):
        with open(log, 'a', encoding='utf-8') as f:
            f.write(text)

    w(f'[server] BSP 适配助手启动：provider={PROVIDER} model={model} '
      f'目标系统={system or "Linux (RK3566)"}\n')
    w(f'[server] 工程目录：{project}\n')
    if source_tree:
        w(f'[server] 内核源码树：{source_tree}\n')
    task = build_task_card(project, system, source_tree)
    try:
        # pi json 模式：JSONL 事件流，工具调用/结果实时转可读行
        proc = subprocess.Popen(
            [PI, '-p', '--no-session', '--mode', 'json',
             '--agent-dir', str(agentdir),
             '--system-prompt', str(SYSTEM_PROMPT),
             '--provider', PROVIDER, '--model', model, task],
            cwd=str(workdir), stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True)
        job['proc'] = proc
        for line in proc.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                w(line + '\n')
                continue
            t = rec.get('type')
            if t == 'message_end':
                msg = rec.get('message') or {}
                role = msg.get('role')
                if role == 'assistant':
                    for block in (msg.get('content') or []):
                        bt = block.get('type')
                        if bt == 'toolCall':
                            w(_fmt_tool_call(block) + '\n')
                        elif bt == 'text':
                            for tl in block.get('text', '').splitlines():
                                tl = tl.strip()
                                if not tl:
                                    continue
                                m = re.match(r'^\[PHASE\]\s*(\w+)$', tl)
                                if m and m.group(1) in PHASES:
                                    ph = m.group(1)
                                    job['phase'] = ph
                                    job['phases'].append(ph)
                                    w(f'[server] 阶段 → {ph}\n')
                                elif tl.startswith('[HEAL]'):
                                    job['heals'] += 1
                                    w(tl + '\n')
                                else:
                                    w(tl + '\n')
                elif role == 'toolResult':
                    status = '✗' if msg.get('isError') else '✓'
                    first = ''
                    for c in (msg.get('content') or []):
                        if c.get('type') == 'text' and c.get('text'):
                            first = c['text'].strip().splitlines()[0][:120]
                            break
                    w(f"  ↳ {status} {msg.get('toolName','?')}: {first}\n")
        proc.wait()
        job['exit'] = proc.returncode
    except Exception as e:  # noqa: BLE001
        w(f'[server] 错误：{e}\n')
        job['exit'] = -1
    finally:
        arts = []
        for f in sorted(workdir.rglob('*')):
            if f.is_file() and f.suffix in ARTIFACT_EXTS:
                rel = f.relative_to(workdir).as_posix()
                if rel.startswith('.agents/'):
                    continue
                arts.append(rel)
        job['artifacts'] = arts
        job['done'] = True
        w(f'[server] 完成 exit={job["exit"]}，产物 {len(arts)} 个\n')


def start_agent(project: str, system: str | None,
                source_tree: str | None = None) -> dict:
    llm = load_llm()
    if not (llm.get('url') and llm.get('key') and llm.get('model')):
        raise RuntimeError('请先在网页上配置模型（url / key / model）')
    if source_tree:
        source_tree = str(Path(source_tree).resolve())
        if not (Path(source_tree) / 'Makefile').is_file() or \
                not (Path(source_tree) / 'arch').is_dir():
            raise RuntimeError('源码树路径无效（需含 Makefile 与 arch/ 的内核树）')
    workdir = Path(tempfile.mkdtemp(prefix='eda-flip-'))
    link = workdir / '.agents' / 'skills'
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(SKILLS, target_is_directory=True)
    # 独立 agent-dir：模型配置来自网页，不污染全局 ~/.pi
    agentdir = Path(tempfile.mkdtemp(prefix='eda-llm-'))
    models = {'providers': {PROVIDER: {
        'baseUrl': llm['url'], 'api': 'openai-completions',
        'apiKey': llm['key'], 'models': [{'id': llm['model']}]}}}
    (agentdir / 'models.json').write_text(
        json.dumps(models, ensure_ascii=False, indent=1), encoding='utf-8')

    job_id = f'job{int(time.time() * 1000):x}'
    log_path = workdir / 'agent.log'
    JOBS[job_id] = {'id': job_id, 'workdir': str(workdir),
                    'log_path': str(log_path), 'proc': None,
                    'done': False, 'exit': None, 'artifacts': [],
                    'phase': None, 'phases': [], 'heals': 0}
    t = threading.Thread(target=_agent_job, kwargs={
        'job_id': job_id, 'project': project, 'system': system,
        'source_tree': source_tree,
        'workdir': workdir, 'agentdir': agentdir, 'model': llm['model']},
        daemon=True)
    t.start()
    return {'job': job_id}


def handle_upload(body: bytes) -> dict:
    """zip 上传 → 解压定位 .eprj3 folder 工程根。"""
    dest = Path(tempfile.mkdtemp(prefix='eda-upload-'))
    def fix_name(info):
        """zip 条目名编码修正：无 UTF-8 标志位时 zipfile 按 cp437 解码，
        Linux zip 打包的中文名实为 UTF-8 字节，回转修正。"""
        if info.flag_bits & 0x800:
            return info.filename
        try:
            return info.filename.encode('cp437').decode('utf-8')
        except (UnicodeEncodeError, UnicodeDecodeError):
            return info.filename

    try:
        with zipfile.ZipFile(io.BytesIO(body)) as z:
            for info in z.infolist():
                name = fix_name(info).replace('\\', '/')
                if not name or '..' in name.split('/') or name.startswith('/'):
                    raise RuntimeError(f'zip 内含非法路径：{name}')
                target = dest / name
                if info.is_dir() or name.endswith('/'):
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with z.open(info) as src, open(target, 'wb') as out:
                    out.write(src.read())
    except zipfile.BadZipFile:
        raise RuntimeError('不是有效的 zip 文件')
    if any(dest.rglob('*.epru')):
        raise RuntimeError('这是 .epro2 打包格式：请在嘉立创EDA离线模式下'
                           '「另存为 → 本地工程文件夹(.eprj3)」，压缩该文件夹后再上传')
    root = None
    for p in sorted(dest.rglob('*.eprj3')):
        if p.is_file() and (p.parent / 'sch').is_dir():
            root = p.parent
            break
    if not root:
        raise RuntimeError('zip 内未找到 .eprj3 工程文件夹（需含清单与 sch/ 子目录）')
    return {'project': str(root)}


def _run_script(script: Path, args: list) -> str:
    r = subprocess.run([sys.executable, str(script), *args],
                       capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip()[:300])
    return r.stdout


class Handler(BaseHTTPRequestHandler):
    def _json(self, code, payload):
        body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _file(self, data: bytes, mime: str):
        self.send_response(200)
        self.send_header('Content-Type', f'{mime}; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        try:
            if u.path in ('/', '/index.html'):
                self._file((ROOT / 'web' / 'index.html').read_bytes(),
                           'text/html')
            elif u.path == '/api/llm-config':
                llm = load_llm()
                key = llm.get('key', '')
                self._json(200, {
                    'configured': bool(llm.get('url') and llm.get('key')),
                    'url': llm.get('url', ''), 'model': llm.get('model', ''),
                    'key_masked': (key[:6] + '…' + key[-4:]) if len(key) > 12 else ''})
            elif u.path == '/api/agent/log':
                job_id = q.get('job', [''])[0]
                offset = int(q.get('offset', ['0'])[0])
                with JOB_LOCK:
                    job = JOBS.get(job_id)
                if not job:
                    return self._json(404, {'error': 'job not found'})
                lp = Path(job['log_path'])
                data = lp.read_text(encoding='utf-8') if lp.exists() else ''
                self._json(200, {'chunk': data[offset:], 'offset': len(data),
                                 'done': job['done'], 'exit': job['exit'],
                                 'artifacts': job['artifacts'],
                                 'phase': job.get('phase'),
                                 'phases': job.get('phases', []),
                                 'heals': job.get('heals', 0)})
            elif u.path == '/api/agent/artifact':
                job_id = q.get('job', [''])[0]
                name = q.get('name', [''])[0]
                with JOB_LOCK:
                    job = JOBS.get(job_id)
                if not job or not re.fullmatch(r'[\w.\-/一-鿿]+', name) \
                        or '..' in name:
                    return self._json(404, {'error': 'not found'})
                base = Path(job['workdir']).resolve()
                f = (base / name).resolve()
                if not f.is_file() or base not in f.parents:
                    return self._json(404, {'error': 'not found'})
                mime = {'.html': 'text/html', '.svg': 'image/svg+xml',
                        '.json': 'application/json'}.get(f.suffix, 'text/plain')
                self._file(f.read_bytes(), mime)
            else:
                self._json(404, {'error': 'not found'})
        except Exception as e:  # noqa: BLE001
            self._json(500, {'ok': False, 'error': str(e)[:400]})

    def do_POST(self):
        u = urlparse(self.path)
        length = int(self.headers.get('Content-Length', 0))
        body = self.rfile.read(length) if length else b''
        try:
            if u.path == '/api/llm-config':
                cfg = json.loads(body or b'{}')
                for k in ('url', 'key', 'model'):
                    if not str(cfg.get(k, '')).strip():
                        raise RuntimeError(f'缺少字段：{k}')
                LLM_CONF.parent.mkdir(exist_ok=True)
                LLM_CONF.write_text(json.dumps({
                    'url': cfg['url'].strip(), 'key': cfg['key'].strip(),
                    'model': cfg['model'].strip()}, ensure_ascii=False, indent=1),
                    encoding='utf-8')
                self._json(200, {'ok': True})
            elif u.path == '/api/upload':
                self._json(200, {'ok': True, **handle_upload(body)})
            elif u.path == '/api/agent':
                req = json.loads(body or b'{}')
                project = req.get('project', '')
                if not project or not Path(project).is_dir():
                    raise RuntimeError('工程路径无效（必须是 .eprj3 目录）')
                self._json(202, {'ok': True, **start_agent(
                    project, req.get('system') or None,
                    req.get('source_tree') or None)})
            elif u.path in ('/api/panorama', '/api/pinmux', '/api/parse'):
                req = json.loads(body or b'{}')
                project = req.get('project', '')
                if not project or not Path(project).is_dir():
                    raise RuntimeError('工程路径无效（必须是 .eprj3 目录）')
                if u.path == '/api/panorama':
                    out = Path(tempfile.mkdtemp()) / 'panorama.html'
                    _run_script(PANORAMA, [project, '-o', str(out)])
                    self._json(200, {'ok': True,
                                     'html': out.read_text(encoding='utf-8'),
                                     'summary': '板级全景生成完成'})
                elif u.path == '/api/pinmux':
                    out = Path(tempfile.mkdtemp()) / 'pinmux.json'
                    _run_script(PINMUX, [project, '-o', str(out)])
                    data = json.loads(out.read_text(encoding='utf-8'))
                    self._json(200, {'ok': True, 'pinmux': data,
                                     'summary': f"{data['summary']['total']} 个接口实例"})
                else:
                    out = Path(tempfile.mkdtemp()) / 'netlist.json'
                    cmd = [sys.executable, str(PARSER), project, '-o', str(out)]
                    if req.get('page'):
                        cmd += ['--page', req['page']]
                    r = subprocess.run(cmd, capture_output=True, text=True,
                                       timeout=300)
                    if r.returncode != 0:
                        raise RuntimeError(r.stderr.strip()[:300])
                    self._json(200, {'ok': True, 'netlist': json.loads(
                        out.read_text(encoding='utf-8'))})
            else:
                self._json(404, {'error': 'not found'})
        except Exception as e:  # noqa: BLE001
            self._json(500, {'ok': False, 'error': str(e)[:400]})

    def log_message(self, *args):
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=8787)
    args = ap.parse_args()
    srv = ThreadingHTTPServer(('127.0.0.1', args.port), Handler)
    print(f'EDA-Flip agent 服务: http://127.0.0.1:{args.port}')
    srv.serve_forever()


if __name__ == '__main__':
    main()
