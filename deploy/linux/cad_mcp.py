"""Keep CAD's stdio transport intact and publish its viewer's reachable origin.

Only outbound JSON strings containing the configured engine's exact loopback
origin are changed. Paths, bearer tokens, RPC ids and inbound messages retain
their original values. The upstream shim continues to own sessions and browser
acknowledgements. This wrapper targets its documented newline-delimited JSON
transport, without modifying the installed third-party package.
"""
from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
from urllib.parse import urlsplit


def public_origin(value: str) -> str:
    if not value:
        return ''
    parts = urlsplit(value)
    if (parts.scheme not in {'http', 'https'} or not parts.hostname
            or parts.username is not None or parts.password is not None
            or parts.path not in {'', '/'} or parts.query or parts.fragment
            or any(char.isspace() for char in value)):
        raise ValueError('PRINTLAB_CAD_PUBLIC_URL must be an HTTP(S) origin without credentials or a path')
    _ = parts.port  # Validate malformed/non-numeric ports too.
    return f'{parts.scheme}://{parts.netloc}'


class PublicLinks:
    def __init__(self, origin: str, port: int = 3245):
        self.origin = public_origin(origin)
        if not 1 <= port <= 65535:
            raise ValueError('CAD_ENGINE_PORT must be between 1 and 65535')
        # Never replace another service, an external URL, or a URL embedded in
        # a different hostname. An absent slash is allowed for CSP origins.
        self.local = re.compile(
            rf'(?<![A-Za-z0-9+.-])http://(?:127\.0\.0\.1|localhost|0\.0\.0\.0|\[::1\]):{port}'
            r'(?=[/?#\s"\x27<>]|$)'
        )

    def rewrite(self, value):
        if not self.origin:
            return value
        if isinstance(value, str):
            return self.local.sub(lambda _match: self.origin, value)
        if isinstance(value, list):
            return [self.rewrite(item) for item in value]
        if isinstance(value, dict):
            return {key: self.rewrite(item) for key, item in value.items()}
        return value


def main():
    try:
        links = PublicLinks(os.environ.get('PRINTLAB_CAD_PUBLIC_URL', ''),
                            int(os.environ.get('CAD_ENGINE_PORT', '3245')))
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 2
    command = ['/opt/cad-venv/bin/cad-mcp', *sys.argv[1:]]
    if not links.origin or sys.argv[1:]:
        os.execv(command[0], command)
    child = subprocess.Popen(command, stdin=sys.stdin.buffer, stdout=subprocess.PIPE)

    def terminate(_signal=None, _frame=None):
        if child.poll() is None:
            child.terminate()

    for name in ('SIGTERM', 'SIGHUP', 'SIGINT'):
        signal.signal(getattr(signal, name), terminate)
    try:
        for line in child.stdout:
            # Parse before editing; malformed protocol output is never forwarded
            # or logged, since it could contain a viewer's bearer credential.
            message = json.loads(line)
            sys.stdout.write(json.dumps(links.rewrite(message), ensure_ascii=False) + '\n')
            sys.stdout.flush()
        return child.wait()
    except BrokenPipeError:
        return 0
    except (ValueError, UnicodeError):
        print('CAD MCP returned an invalid JSON frame.', file=sys.stderr)
        return 1
    finally:
        terminate()
        try:
            child.wait(timeout=10)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()


if __name__ == '__main__':
    raise SystemExit(main())
