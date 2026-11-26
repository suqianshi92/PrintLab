#!/usr/bin/env python3
"""One service process; private desktop defaults or an explicit server bind."""
import argparse
import ipaddress
import json
import os
import socket
import subprocess
import sys
from pathlib import Path
import uvicorn

SOURCE_ROOT = Path(__file__).resolve().parent.parent
ROOT = Path(os.environ.get('PRINTLAB_ROOT', SOURCE_ROOT)).expanduser().resolve()


def listening_socket(host, port):
    family = socket.AF_INET6 if ':' in host else socket.AF_INET
    sock = socket.socket(family, socket.SOCK_STREAM)
    try:
        # Windows REUSEADDR permits concurrent listeners and ambiguous routing.
        option = socket.SO_EXCLUSIVEADDRUSE if sys.platform == 'win32' else socket.SO_REUSEADDR
        sock.setsockopt(socket.SOL_SOCKET, option, 1)
        sock.bind((host, port))
        sock.listen(2048)
        return sock
    except OSError:
        sock.close()
        raise


def main():
    p = argparse.ArgumentParser()
    p.add_argument('service', choices=['studio', 'bambuddy'])
    p.add_argument('--port', type=int, help='Override the default service port')
    p.add_argument('--host', default=os.environ.get('PRINTLAB_HOST'),
                   help='Explicit listen IP (e.g. 0.0.0.0 inside Docker); default is loopback plus configured Tailscale IP')
    args = p.parse_args()
    port = args.port if args.port is not None else (8018 if args.service == 'studio' else 8017)
    if not 1 <= port <= 65535:
        p.error('port must be between 1 and 65535')
    if args.host:
        try:
            ipaddress.ip_address(args.host)
        except ValueError:
            p.error('--host must be an IPv4 or IPv6 address')
    if args.service == 'studio':
        os.environ['PRINTLAB_STUDIO_PORT'] = str(port)
    module = 'printlab.api:app' if args.service == 'studio' else 'backend.app.main:app'
    sys.path.insert(0, str(SOURCE_ROOT / 'Harness' if args.service == 'studio' else ROOT / 'Runtime/vendor/bambuddy'))
    hosts = [args.host] if args.host else ['127.0.0.1']
    try:
        # macOS app CLI can be unavailable to launchd even while Tailscale is online.
        # The installer records the observed address; it is not a public bind.
        cfg = json.loads((ROOT/'Runtime/config.json').read_text(encoding="utf-8"))
        ip = cfg.get('tailscale_ip')
        if not ip:
            raise ValueError('No remote listener configured')
        if not args.host and ipaddress.ip_address(ip) in ipaddress.ip_network('100.64.0.0/10'):
            hosts.append(ip)
    except (OSError, ValueError, subprocess.SubprocessError):
        if not args.host:
            print('Listening on localhost only.',flush=True)
    sockets=[]
    try:
        for host in hosts:
            try:
                sockets.append(listening_socket(host, port))
            except OSError as error:
                if host == hosts[0]:
                    p.exit(1, f'Cannot listen on {host}:{port}: {error}. '
                           'Check the existing service before starting another workbench; '
                           'use --port for a separate workspace.\n')
                print('Private Tailscale address not available; restart when network returns.',flush=True)
        # Origin validation uses the configured public URL rather than trusting
        # arbitrary forwarded headers from callers on the container network.
        config=uvicorn.Config(module,loop='asyncio',host=hosts[0],port=port,proxy_headers=False)
        uvicorn.Server(config).run(sockets=sockets)
    finally:
        for sock in sockets:sock.close()


if __name__=='__main__':
    main()
