#!/usr/bin/env python3
"""Private, slicing-only transport for a pinned LinuxServer Bambu Studio.

The CLI client preserves PrintLab's subprocess interface. The server never
accepts a command name, environment, datadir, printer address or shell text.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import threading
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler

MAX_REQUEST = 128 * 1024
MAX_OUTPUT = 512 * 1024
TOKEN_DEFAULT = '/data/printlab/workspace/Runtime/private/slicer.token'
MODEL_SUFFIXES = {'.stl', '.3mf', '.step', '.stp', '.obj'}


class Rejected(ValueError):
    pass


def sha256(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def token_from_file(path):
    token = Path(path).read_text().strip()
    if not re.fullmatch(r'[A-Za-z0-9_-]{32,256}', token):
        raise Rejected('Slicer token file must contain 32-256 URL-safe characters')
    return token


def checked_path(value, roots, *, output=False, suffixes=None):
    path = Path(value)
    if not path.is_absolute() or '\x00' in value or '..' in path.parts:
        raise Rejected('Slicer paths must be absolute without parent traversal')
    if not any(path.is_relative_to(root) for root in roots):
        raise Rejected('Slicer path is outside the shared project and temporary directories')
    # Reject symlink traversal, including links within an otherwise shared root.
    if any(part.is_symlink() for part in (path, *path.parents)):
        raise Rejected('Slicer paths cannot contain symbolic links')
    if suffixes is not None and path.suffix.lower() not in suffixes:
        raise Rejected('Unsupported slicer file type')
    if output:
        if path.exists() or not path.parent.is_dir():
            raise Rejected('Slicer output must be new and its parent must exist')
    elif not path.is_file():
        raise Rejected('Slicer input is not an existing regular file')
    return str(path)


def validate_args(args, roots):
    if not isinstance(args, list) or not 1 <= len(args) <= 80 or any(
            not isinstance(x, str) or not x or len(x) > 32768 or '\x00' in x for x in args):
        raise Rejected('Expected a bounded nonempty list of CLI arguments')
    if args in (['--help'], ['-h']):
        return ['--help'], None
    result, seen, models, output = [], set(), [], None
    i = 0
    flags = {'--info', '--ensure-on-bed', '--allow-rotations', '--assemble'}
    numeric = {'--arrange', '--slice', '--orient', '--rotate', '--rotate-x', '--rotate-y', '--scale'}
    while i < len(args):
        arg = args[i]
        if not arg.startswith('-'):
            models.append(checked_path(arg, roots, suffixes=MODEL_SUFFIXES))
            result.append(models[-1])
            i += 1
            continue
        if arg in seen:
            raise Rejected('Duplicate slicer option')
        seen.add(arg)
        if arg in flags:
            result.append(arg)
            i += 1
            continue
        if arg not in numeric | {'--load-settings', '--load-filaments', '--export-3mf'}:
            raise Rejected('Slicer option is not allowed: ' + arg)
        if i + 1 >= len(args):
            raise Rejected('Slicer option is missing its value')
        value = args[i + 1]
        if arg in {'--load-settings', '--load-filaments'}:
            paths = value.split(';')
            if not 1 <= len(paths) <= 32:
                raise Rejected('Invalid profile list')
            value = ';'.join(checked_path(x, roots, suffixes={'.json'}) for x in paths)
        elif arg == '--export-3mf':
            output = checked_path(value, roots, output=True, suffixes={'.3mf'})
            value = output
        elif arg in {'--arrange', '--orient'}:
            if value not in {'0', '1'}:
                raise Rejected('Arrangement and orientation must be 0 or 1')
        elif arg == '--slice':
            if not re.fullmatch(r'\d{1,3}', value):
                raise Rejected('Slice index must be between 0 and 999')
        else:
            try:
                number = float(value)
            except ValueError as exc:
                raise Rejected('Invalid numeric slicer option') from exc
            if not math.isfinite(number) or (arg == '--scale' and not 0 < number <= 1000) or (
                    arg != '--scale' and abs(number) > 360):
                raise Rejected('Numeric slicer option is out of range')
        result.extend((arg, value))
        i += 2
    if not models or len(models) > 16:
        raise Rejected('Expected 1-16 shared model files')
    if '--info' in seen:
        if seen != {'--info'}:
            raise Rejected('Information queries cannot be combined with slicing/export')
    elif not output:
        raise Rejected('Only explicit export, slice, info and help operations are allowed')
    elif not {'--load-settings', '--load-filaments'} <= seen:
        raise Rejected('Export requires explicit machine/process and filament profiles')
    return result, output


@dataclass
class Settings:
    roots: tuple[Path, ...]
    token: str
    executable: Path
    engine: Path
    temporary: Path
    timeout: int = 840


class Bridge:
    def __init__(self, settings):
        self.settings = settings
        self.lock = threading.Lock()
        self.identity = {'engine_sha256': sha256(settings.engine),
                         'launcher_sha256': sha256(settings.executable)}
        settings.temporary.mkdir(parents=True, exist_ok=True)

    def run(self, request):
        if not isinstance(request, dict) or set(request) != {'args', 'engine_sha256'}:
            raise Rejected('Expected args and engine_sha256')
        if request['engine_sha256'] != self.identity['engine_sha256']:
            raise Rejected('Bambu Studio engine differs from the pinned client identity')
        args, output = validate_args(request['args'], self.settings.roots)
        if not self.lock.acquire(blocking=False):
            return {'error': 'Slicer is busy; no second task was started'}, 409
        try:
            # Validate again under the lock, before starting any process.
            args, output = validate_args(args, self.settings.roots)
            if sha256(self.settings.engine) != self.identity['engine_sha256'] or sha256(
                    self.settings.executable) != self.identity['launcher_sha256']:
                raise Rejected('Slicer executable changed after bridge startup; restart and revalidate')
            with tempfile.TemporaryDirectory(prefix='job-', dir=self.settings.temporary) as job:
                job = Path(job)
                home = job / 'home'
                home.mkdir()
                env = dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(home / '.config'),
                           XDG_CACHE_HOME=str(home / '.cache'), XDG_DATA_HOME=str(home / '.local/share'))
                # No inherited cloud/bridge credentials in a slicer child process.
                for key in tuple(env):
                    if key.startswith('PRINTLAB_') or key in {'PASSWORD', 'CUSTOM_USER'}:
                        env.pop(key)
                command = [str(self.settings.executable), '--datadir', str(job / 'settings'), *args]
                timeout = min(self.settings.timeout, 30 if args == ['--help'] else (
                    240 if '--slice' not in args else self.settings.timeout))
                with (job / 'stdout').open('w+b') as stdout, (job / 'stderr').open('w+b') as stderr:
                    process = subprocess.Popen(command, stdout=stdout, stderr=stderr, cwd=job,
                                               env=env, start_new_session=True)
                    timed_out = False
                    try:
                        returncode = process.wait(timeout=timeout)
                    except subprocess.TimeoutExpired:
                        timed_out = True
                        os.killpg(process.pid, signal.SIGKILL)
                        process.wait()
                        returncode = 124
                    streams = []
                    for stream in (stdout, stderr):
                        size = stream.tell()
                        stream.seek(max(0, size - MAX_OUTPUT))
                        value = stream.read().decode('utf-8', errors='replace')
                        streams.append(('[earlier slicer output truncated]\n' if size > MAX_OUTPUT else '') + value)
                if timed_out:
                    streams[1] += '\nSlicer timed out; its process group was terminated.\n'
                if returncode == 0 and output and not Path(output).is_file():
                    returncode = 74
                    streams[1] += '\nSlicer exited successfully but did not create the requested artifact.\n'
                return {**self.identity, 'returncode': returncode, 'stdout': streams[0],
                        'stderr': streams[1], 'timed_out': timed_out}, 200
        finally:
            self.lock.release()


def make_handler(bridge):
    class Handler(BaseHTTPRequestHandler):
        server_version = 'PrintLabSlicer/1'

        def setup(self):
            super().setup()
            self.connection.settimeout(30)

        def log_message(self, *_args):
            pass  # No request headers, tokens or project paths in web-server logs.

        def reply(self, code, value):
            data = json.dumps(value).encode()
            self.send_response(code)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass  # A disconnected client does not cause a retry or duplicate slice.

        def authenticated(self):
            return hmac.compare_digest(self.headers.get('Authorization', '').encode(),
                                       ('Bearer ' + bridge.settings.token).encode())

        def do_GET(self):
            if self.path == '/health':
                return self.reply(200, {'ok': True, 'service': 'printlab-slicer'})
            if not self.authenticated():
                return self.reply(401, {'error': 'Authentication required'})
            if self.path == '/identity':
                return self.reply(200, bridge.identity)
            self.reply(404, {'error': 'Unknown endpoint'})

        def do_POST(self):
            if not self.authenticated():
                return self.reply(401, {'error': 'Authentication required'})
            if self.path != '/run':
                return self.reply(404, {'error': 'Unknown endpoint'})
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 < length <= MAX_REQUEST or self.headers.get('Transfer-Encoding'):
                    raise Rejected('Invalid request length')
                request = json.loads(self.rfile.read(length))
                result, status = bridge.run(request)
                self.reply(status, result)
            except (ValueError, UnicodeError) as exc:
                self.reply(400, {'error': str(exc)})
            except OSError:
                self.reply(500, {'error': 'Slicer process or shared filesystem is unavailable'})

    return Handler


def serve():
    if os.geteuid() == 0:
        raise Rejected('Run the slicer bridge as the unprivileged Bambu Studio user')
    workspace = Path(os.environ.get('PRINTLAB_ROOT', '/data/printlab/workspace'))
    shared_tmp = Path(os.environ.get('PRINTLAB_SHARED_TMP', '/data/printlab/cache/tmp'))
    settings = Settings(
        roots=(workspace / 'Project', workspace / 'Library', shared_tmp),
        token=token_from_file(os.environ.get('PRINTLAB_SLICER_TOKEN_FILE', TOKEN_DEFAULT)),
        executable=Path('/opt/bambustudio/AppRun'), engine=Path('/opt/bambustudio/bin/bambu-studio'),
        temporary=Path(os.environ.get('PRINTLAB_SLICER_TMP', '/data/printlab/cache/slicer-run')),
    )
    server = ThreadingHTTPServer((os.environ.get('PRINTLAB_SLICER_HOST', '0.0.0.0'),
                                 int(os.environ.get('PRINTLAB_SLICER_PORT', '8790'))), make_handler(Bridge(settings)))
    server.daemon_threads = True
    server.serve_forever()


def client(args):
    base = os.environ.get('PRINTLAB_SLICER_URL', 'http://bambustudio:8790').rstrip('/')
    parsed = urlsplit(base)
    if parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path not in {'', '/'}:
        raise Rejected('Invalid private slicer URL')
    expected = os.environ.get('PRINTLAB_SLICER_ENGINE_SHA256', '')
    if not re.fullmatch('[0-9a-f]{64}', expected):
        raise Rejected('PRINTLAB_SLICER_ENGINE_SHA256 must pin the actual Bambu Studio binary')
    token = token_from_file(os.environ.get('PRINTLAB_SLICER_TOKEN_FILE', TOKEN_DEFAULT))
    request = Request(base + '/run', data=json.dumps({'args': args, 'engine_sha256': expected}).encode(),
                      headers={'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'})
    # Private service traffic must not follow host HTTP_PROXY settings.
    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, *_args, **_kwargs):
            return None
    opener = build_opener(ProxyHandler({}), NoRedirect())
    try:
        with opener.open(request, timeout=870) as response:
            result = json.loads(response.read(2 * MAX_OUTPUT + 16384))
    except HTTPError as exc:
        try:
            error = json.loads(exc.read(4096)).get('error', 'Bridge request failed')
        except (ValueError, AttributeError):
            error = 'Bridge request failed'
        finally:
            exc.close()
        raise Rejected(str(error)) from exc
    except (URLError, TimeoutError) as exc:
        raise Rejected('Slicer connection failed; inspect existing output before retrying') from exc
    if not isinstance(result, dict) or result.get('engine_sha256') != expected or type(result.get('returncode')) is not int or not all(
            isinstance(result.get(key), str) for key in ('stdout', 'stderr')):
        raise Rejected('Invalid or mismatched slicer response')
    sys.stdout.write(result['stdout'])
    sys.stderr.write(result['stderr'])
    return result['returncode'] if 0 <= result['returncode'] <= 255 else 1


def main():
    try:
        if sys.argv[1:] == ['serve']:
            serve()
            return 0
        return client(sys.argv[1:])
    except (Rejected, OSError, ValueError) as exc:
        print('PrintLab slicer: ' + str(exc), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
