"""Supervise the pinned workbench and CAD processes in one tools container."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

SOURCE = Path('/opt/printlab')
CAD = '/opt/cad-venv/bin/cad'
children = []
stopping = False


def stop(_signal=None, _frame=None):
    global stopping
    stopping = True
    for process in reversed(children):
        if process.poll() is None:
            process.terminate()


def initialize():
    root = Path(os.environ['PRINTLAB_ROOT'])
    for name in ('HOME', 'TMPDIR', 'CAD_STATE_DIR', 'CAD_CACHE_DIR', 'CAD_ENGINE_DIR', 'CAD_LAUNCHER_DIR', 'UV_CACHE_DIR', 'UV_PYTHON_INSTALL_DIR'):
        Path(os.environ[name]).mkdir(parents=True, exist_ok=True)
    subprocess.run([sys.executable, str(SOURCE / 'scripts/init_workspace.py')], check=True)
    inspector = root / 'Runtime/third-party/bambu-inspector'
    inspector.parent.mkdir(parents=True, exist_ok=True)
    if not inspector.exists() and not inspector.is_symlink():
        inspector.symlink_to('/opt/bambu-inspector', target_is_directory=True)
    # Store choices as well as setting environment overrides, so tools report them.
    subprocess.run([CAD, 'telemetry', 'off'], check=True, stdout=subprocess.DEVNULL)
    subprocess.run([CAD, 'update', 'auto', 'off'], check=True, stdout=subprocess.DEVNULL)
    return root


def main():
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    root = initialize()
    # The public `cad server` command binds loopback eagerly. The pinned daemon
    # entry point stays in the foreground but leaves HTTP binding to `viewer`.
    daemon = subprocess.Popen(['/opt/cad-venv/bin/python', '-m', 'cad_server._internal.engine_daemon'], cwd=root)
    children.append(daemon)
    try:
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            if daemon.poll() is not None:
                raise RuntimeError('CAD daemon exited before startup')
            status = subprocess.run([CAD, 'status', '--json'], cwd=root, capture_output=True,
                                    text=True, timeout=10)
            if status.returncode == 0 and status.stdout.strip() not in {'', 'null'}:
                break
            time.sleep(0.2)
        else:
            raise RuntimeError('CAD daemon startup timed out')
        # A successful viewer launch contains a bearer URL: never log it.
        ready = subprocess.run([CAD, 'viewer', '--host', '0.0.0.0', '--port', '3245', '--json'],
                               cwd=root, capture_output=True, text=True, timeout=120)
        if ready.returncode:
            print('CAD viewer initialization failed; details saved in Runtime/logs/cad-startup.log', file=sys.stderr)
            log = root / 'Runtime/logs/cad-startup.log'
            log.write_text(ready.stderr, encoding='utf-8')
            log.chmod(0o600)
            return 1
        json.loads(ready.stdout)
        children.append(subprocess.Popen([sys.executable, str(SOURCE / 'Harness/serve.py'),
                                          'studio', '--host', '0.0.0.0', '--port', '8018'], cwd=root))
        print('PrintLab studio :8018 and CAD viewer :3245 started.', flush=True)
        while not stopping:
            for process in children:
                code = process.poll()
                if code is not None:
                    print(f'Service process exited ({code}); restarting the container is required.', file=sys.stderr)
                    return code or 1
            time.sleep(0.5)
        return 0
    finally:
        stop()
        deadline = time.monotonic() + 25
        for process in children:
            try:
                process.wait(timeout=max(0.1, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


if __name__ == '__main__':
    raise SystemExit(main())
