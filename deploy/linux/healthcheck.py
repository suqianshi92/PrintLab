"""Both workbench HTTP and the persistent CAD engine must be available."""
import json
import socket
import urllib.request

with urllib.request.urlopen('http://127.0.0.1:8018/api/health', timeout=5) as response:
    if not json.load(response).get('ok'):
        raise SystemExit(1)
with socket.create_connection(('127.0.0.1', 3245), timeout=3):
    pass
