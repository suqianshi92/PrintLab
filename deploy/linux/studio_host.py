"""One-shot SSH CLI bridge. Neither container receives a Docker socket or a new port."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = '/data/printlab/workspace'
PREFIX = '@printlab-studio '


def run(args):
    helper = Path(__file__).with_name('studio_dialog.py').read_text()
    with tempfile.TemporaryDirectory(dir='/data/printlab/cache/tmp') as temp:
        cmd = ['docker', 'exec', '-i', '-w', ROOT, '-e', 'PRINTLAB_STUDIO_SESSION='+temp,
               'printlab', '/opt/printlab-venv/bin/printlab', *args]
        with subprocess.Popen(cmd, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
            used = False
            for line in proc.stdout:
                if not line.startswith(PREFIX):
                    print(line, end='', flush=True)
                    continue
                request = json.loads(line[len(PREFIX):])
                action = request.get('action')
                if used or action not in ('snapshot', 'check', 'click'):
                    raise ValueError('Invalid Studio request')
                if action == 'click':
                    submit = args[0] == 'submit' and [v for v in args[1:] if v != '--execute'] == [request['pid'], request['jid']]
                    alias = (args[:2] == ['studio-bridge', 'send'] and '--project' in args and '--job' in args
                             and args[args.index('--project')+1] == request['pid']
                             and args[args.index('--job')+1] == request['jid'])
                    if '--execute' not in args or not (submit or alias):
                        raise ValueError('Unexpected dispatch request')
                    used = True
                request['temp'] = temp
                try:
                    result = subprocess.run(
                        ['docker', 'exec', '-i', '-u', 'abc', '-e', 'DISPLAY=:1', 'bambustudio',
                         '/usr/bin/python3', '-c', helper], text=True, input=json.dumps(request),
                        capture_output=True, timeout=25, check=True)
                    reply = json.loads(result.stdout)
                except (subprocess.SubprocessError, ValueError, OSError):
                    reply = {'error': 'Studio 窗口助手无响应，请核对发送记录和设备，勿重复发送。'}
                print(json.dumps(reply), file=proc.stdin, flush=True)
            return proc.wait()


if __name__ == '__main__':
    sys.exit(run(sys.argv[1:]))
